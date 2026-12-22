from core.game_state import GameState
from core.systems.events import apply_to_production
from core.treasury import withdraw_shared

# Part des PV maximums que perd une unité armée quand rien de l'entretien n'est payé
UNPAID_DAMAGE_RATIO = 0.10
UNPAID_MIN_HP = 1  # une solde impayée affaiblit, elle ne tue pas


# L'artisanat local garantit une unité de chaque matériau par ville et par tour
CRAFTED_MATERIALS = ("wood", "stone", "iron")


class Economy:
    def update(self, game_state: GameState):
        """
        Met à jour l'inventaire de chaque ville en fonction des unités et des villes.
        Author : Victor
        """

        # Calculer les ressources générées par les villes
        self.process_city_production(game_state)

        # Nourrir les habitants, puis faire évoluer la population
        self.process_population(game_state)

        # Prélever l'entretien de tous les royaumes
        self.process_upkeep(game_state)

        # Transformer les surplus en or
        for city in game_state.cities:
            city.convert_surplus()

        # Ce qui ne tient pas dans les inventaires est perdu
        self.process_storage(game_state)

    def process_population(self, game_state: GameState):
        """
        Nourrit chaque ville avec son propre inventaire et fait évoluer sa population.

        Il y a famine dans une ville quand sa production et son stock ne suffisent plus ;
        le stock est alors vidé (jamais négatif). Les autres villes n'y peuvent rien,
        sauf à lui envoyer un marchand.
        """
        for city in game_state.cities:
            food = city.stock["food"] - city.food_consumption
            city.stock["food"] = max(0, food)
            if city.update_population(famine=food < 0) < 0:
                print(f"Famine : la ville '{city.name}' perd un habitant ({city.population})")

    def process_storage(self, game_state: GameState):
        """Ramène l'inventaire de chaque ville à sa capacité."""
        for city in game_state.cities:
            for resource, amount in city.stock.items():
                city.stock[resource] = min(amount, city.capacity(resource))

    def process_upkeep(self, game_state: GameState):
        """
        Prélève l'entretien (en or) des unités et bâtiments de chaque royaume, joueur comme IA.

        L'entretien est partagé entre les villes, à proportion de l'or de chacune.

        Règle de faillite : l'or ne descend jamais sous 0. Un royaume incapable de
        payer vide son trésor, sans dette reportée sur les tours suivants, mais ses
        unités armées s'affaiblissent à proportion de ce qui manque (UNPAID_DAMAGE_RATIO).
        Les colons sont épargnés, ainsi que les royaumes sans ville, qui n'ont pas de
        revenus (même exemption que pour l'attrition).
        """
        upkeep = {}
        for unit in game_state.units:
            upkeep[unit.owner] = upkeep.get(unit.owner, 0) + unit.upkeep_cost

        for city in game_state.cities:
            amount = city.get_constructions_upkeep(game_state.map)
            upkeep[city.owner] = upkeep.get(city.owner, 0) + amount

        cities_by_owner = {}
        for city in game_state.cities:
            cities_by_owner.setdefault(city.owner, []).append(city)
        for owner, amount in upkeep.items():
            cities = cities_by_owner.get(owner)
            if cities:
                missing = withdraw_shared(cities, "gold", amount)
                if missing > 0:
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

        Calcule la production de chaque ville et l'ajoute à son inventaire.

        Author : Victor
        """
        for city in game_state.cities:
            city.calculate_production(game_state.map)
            apply_to_production(game_state, city)
            for resource in CRAFTED_MATERIALS:
                city.production[resource] = max(1, city.production[resource])
            for resource, amount in city.production.items():
                city.stock[resource] += amount
