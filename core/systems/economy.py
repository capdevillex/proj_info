from core.game_state import GameState
from core.systems.networks import all_networks
from core.systems.events import apply_to_production
from core.treasury import withdraw_shared

# Part des PV maximums que perd une unité armée quand rien de l'entretien n'est payé
UNPAID_DAMAGE_RATIO = 0.10
UNPAID_MIN_HP = 1  # une solde impayée affaiblit, elle ne tue pas


# L'artisanat local garantit une unité de chaque matériau par ville et par tour
CRAFTED_MATERIALS = ("wood", "stone", "iron")


class Economy:
    def __init__(self):
        self.unpaid = set()  # royaumes qui n'ont pas payé tout leur entretien au dernier tour
        self.starved = []  # villes qui ont perdu un habitant de faim au dernier tour

    def update(self, game_state: GameState):
        """
        Met à jour les inventaires communs en fonction des unités et des villes.
        Author : Victor
        """

        # Calculer les ressources générées par les villes
        self.process_city_production(game_state)

        # Nourrir les habitants, puis faire évoluer la population
        self.process_population(game_state)

        # Prélever l'entretien de tous les royaumes
        self.process_upkeep(game_state)

        # Transformer les surplus en or
        for network in all_networks(game_state):
            network.convert_surplus()

        # Ce qui ne tient pas dans les inventaires est perdu, le reste est réparti
        self.process_storage(game_state)

    def process_population(self, game_state: GameState):
        """
        Nourrit chaque réseau de villes avec son inventaire et fait évoluer leur population.

        Il y a famine dans un réseau quand ses productions et son stock ne suffisent plus ;
        le stock est alors vidé (jamais négatif). Les autres réseaux n'y peuvent rien.
        """
        self.starved = []
        for network in all_networks(game_state):
            consumption = sum(city.food_consumption for city in network.cities)
            famine = withdraw_shared(network.cities, "food", consumption) > 0
            for city in network.cities:
                if city.update_population(famine) < 0:
                    self.starved.append(city)
                    print(f"Famine : la ville '{city.name}' perd un habitant ({city.population})")

    def process_storage(self, game_state: GameState):
        """Ramène chaque inventaire commun à sa capacité, puis le répartit entre ses villes."""
        for network in all_networks(game_state):
            network.discard_overflow()
            network.balance()

    @staticmethod
    def upkeep_by_kingdom(game_state: GameState) -> dict:
        """Entretien (or par tour) des unités et des bâtiments : {royaume: total}."""
        upkeep = {}
        for unit in game_state.units:
            upkeep[unit.owner] = upkeep.get(unit.owner, 0) + unit.upkeep_cost
        for city in game_state.cities:
            amount = city.get_constructions_upkeep(game_state.map)
            upkeep[city.owner] = upkeep.get(city.owner, 0) + amount
        return upkeep

    def process_upkeep(self, game_state: GameState):
        """
        Prélève l'entretien (en or) des unités et bâtiments de chaque royaume, joueur comme IA.

        L'or étant commun à tout le royaume, chaque ville y contribue à proportion du sien.

        Règle de faillite : l'or ne descend jamais sous 0. Un royaume incapable de
        payer vide son trésor, sans dette reportée sur les tours suivants, mais ses
        unités armées s'affaiblissent à proportion de ce qui manque (UNPAID_DAMAGE_RATIO).
        Les colons sont épargnés, ainsi que les royaumes sans ville, qui n'ont pas de
        revenus (même exemption que pour l'attrition).
        """
        self.unpaid = set()
        upkeep = self.upkeep_by_kingdom(game_state)
        cities_by_owner = {}
        for city in game_state.cities:
            cities_by_owner.setdefault(city.owner, []).append(city)
        for owner, amount in upkeep.items():
            cities = cities_by_owner.get(owner)
            if cities:
                missing = withdraw_shared(cities, "gold", amount)
                if missing > 0:
                    self.unpaid.add(owner)
                    self._weaken_unpaid_units(game_state, owner, missing / amount)
            elif owner in game_state.player_resources:
                resources = game_state.player_resources[owner]
                resources["gold"] = max(0, resources["gold"] - amount)

    @staticmethod
    def _weaken_unpaid_units(game_state: GameState, owner: int, unpaid_share: float) -> None:
        """Retire des PV aux unités armées d'un royaume, selon la part impayée (0 à 1)."""
        for unit in game_state.units:
            if unit.owner == owner and unit.BASE_ATTACK > 0:
                damage = unit.BASE_HP * UNPAID_DAMAGE_RATIO * unpaid_share
                unit.hp = max(min(unit.hp, UNPAID_MIN_HP), unit.hp - damage)

    def process_city_production(self, game_state: GameState):
        """
        Traite la production de toutes les villes pour le tour actuel.

        Calcule la production de chaque ville et l'ajoute à l'inventaire commun, par sa part.

        Author : Victor
        """
        for city in game_state.cities:
            city.calculate_production(game_state.map)
            apply_to_production(game_state, city)
            for resource in CRAFTED_MATERIALS:
                city.production[resource] = max(1, city.production[resource])
            for resource, amount in city.production.items():
                city.stock[resource] += amount
