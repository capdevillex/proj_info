from core.game_state import GameState
from core.systems.events import apply_to_production

# Part des PV maximums que perd une unité armée quand rien de l'entretien n'est payé
UNPAID_DAMAGE_RATIO = 0.10
UNPAID_MIN_HP = 1  # une solde impayée affaiblit, elle ne tue pas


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
        for city in game_state.cities:
            # Calculer la production de la ville
            city.calculate_production(game_state.map)
            apply_to_production(game_state, city)

            # Ajouter la production aux ressources du joueur
            if city.owner not in game_state.player_resources:
                game_state.player_resources[city.owner] = {
                    "food": 0,
                    "wood": 0,
                    "stone": 0,
                    "iron": 0,
                    "gold": 0,
                }

            for resource_type, amount in city.production.items():
                game_state.player_resources[city.owner][resource_type] += amount
