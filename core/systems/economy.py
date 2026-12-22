from collections import Counter

from core.game_state import GameState
from core.systems.events import apply_to_production

# Part des PV maximums que perd une unité armée quand rien de l'entretien n'est payé
UNPAID_DAMAGE_RATIO = 0.10
UNPAID_MIN_HP = 1  # une solde impayée affaiblit, elle ne tue pas


MATERIAL_STORAGE = {"wood": 60, "stone": 60, "iron": 30}


def material_capacity(resource: str, city_count: int) -> int:
    """Capacité des entrepôts du royaume pour un matériau."""
    return MATERIAL_STORAGE[resource] + 5 * max(0, city_count - 1)


class Economy:
    def update(self, game_state: GameState):
        """
        Met à jour les ressources de chaque royaume en fonction des unités et des villes.
        Author : Victor
        """

        # Calculer les ressources générées par les villes
        self.process_city_production(game_state)

        # Nourrir les habitants, puis faire évoluer la population
        self.process_population(game_state)

        # Prélever l'entretien de tous les royaumes
        self.process_upkeep(game_state)

    def process_population(self, game_state: GameState):
        """
        Prélève la nourriture consommée par les villes et met à jour leur population.

        Le stock est commun au royaume : une ville déficitaire est nourrie par les
        autres. Il y a famine quand la production et le stock n'y suffisent plus ;
        le stock est alors vidé (jamais négatif).
        """
        cities_by_owner = {}
        for city in game_state.cities:
            cities_by_owner.setdefault(city.owner, []).append(city)

        for owner, cities in cities_by_owner.items():
            resources = game_state.player_resources[owner]
            food = resources["food"] - sum(city.food_consumption for city in cities)
            resources["food"] = max(0, food)
            for city in cities:
                if city.update_population(famine=food < 0) < 0:
                    print(f"Famine : la ville '{city.name}' perd un habitant ({city.population})")

    def process_upkeep(self, game_state: GameState):
        """
        Prélève l'entretien (en or) des unités et bâtiments de chaque royaume, joueur comme IA.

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

        settled = {city.owner for city in game_state.cities}
        for owner, amount in upkeep.items():
            resources = game_state.player_resources.get(owner)
            if resources is None:
                continue
            missing = amount - resources["gold"]
            resources["gold"] = max(0, -missing)
            if missing > 0 and owner in settled:
                self._weaken_unpaid_units(game_state, owner, missing / amount)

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

        Calcule la production de chaque ville et l'ajoute aux ressources du joueur.

        Author : Victor
        """
        city_counts = Counter(city.owner for city in game_state.cities)
        production = {owner: Counter() for owner in city_counts}
        for city in game_state.cities:
            city.calculate_production(game_state.map)
            apply_to_production(game_state, city)
            production[city.owner].update(city.production)

        for owner, amounts in production.items():
            stock = game_state.player_resources.setdefault(
                owner, dict.fromkeys(("food", "gold", *MATERIAL_STORAGE), 0)
            )
            for resource in MATERIAL_STORAGE:
                # L'artisanat local garantit une unité par royaume même sans gisement.
                # Une ville perdue ne détruit pas les réserves déjà constituées.
                space = max(0, material_capacity(resource, city_counts[owner]) - stock[resource])
                amounts[resource] = min(space, max(1, amounts[resource]))
            for resource, amount in amounts.items():
                stock[resource] += amount
