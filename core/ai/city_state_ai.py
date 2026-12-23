"""IA des cités-états : tenir son unique ville, sans jamais s'étendre."""

from typing import List, Set

from core.ai.basic_ai import BasicAI
from core.ai.diplomat import CityStateDiplomat
from core.ai.strategy import Phase, choose_technology
from core.placement import hop_distances

DEFENSE_RADIUS = 2  # distance au territoire à laquelle une unité étrangère est attaquée
ARMY_SIZE = 3  # taille de l'armée, garnison comprise


class CityStateAI(BasicAI):
    """Ne s'en prend qu'à ce qui approche de son territoire, et n'en sort pas au-delà."""

    def play_turn(self, state, engine) -> None:
        territory = [t for city in self.get_own_cities(state) for t in city.tile_ids]
        self._defended: Set[int] = set(hop_distances(state.map, territory, limit=DEFENSE_RADIUS))
        self._research(state, engine)
        super().play_turn(state, engine)

    def _research(self, state, engine) -> None:
        """Développe d'abord l'économie : une cité-état reste toute la partie en milieu de jeu."""
        kingdom = state.get_kingdom(self.kingdom_id)
        if kingdom.current_research is None:
            tech_id = choose_technology(kingdom, Phase.MID, self.params)
            if tech_id is not None:
                engine.start_research(self.kingdom_id, tech_id)

    def make_diplomat(self) -> CityStateDiplomat:
        return CityStateDiplomat(self.kingdom_id)

    # Pas d'expansion
    def city_target(self) -> int:
        return 1

    def tile_option(self) -> None:
        return None

    # Armée réduite, qui reste près de la ville
    def army_target(self) -> int:
        return ARMY_SIZE

    def visit_ruin(self, unit) -> bool:
        return False  # les ruines sont aux grands royaumes

    def explorer_count(self, free_units: int) -> int:
        return 0

    def is_target(self, enemy) -> bool:
        return enemy.tile_id in self._defended

    def enemy_city_centers(self) -> List[int]:
        return []

    def reachable(self, unit) -> Set[int]:
        return super().reachable(unit) & self._defended
