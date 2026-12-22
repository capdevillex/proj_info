"""
IA complète d'un royaume, bâtie sur BasicAI.

Les routes et le ravitaillement sont dans march_planning.py ; ce module tient le déroulé
du tour et la connaissance du monde.

Comme BasicAI, elle n'agit que par le moteur et ne raisonne que sur ce que son royaume voit
ou a découvert. Sa mémoire peut être perdue au chargement d'une
partie : elle se reconstitue en jouant.
"""

import random
from typing import Dict, List, Optional, Set

from core.ai.basic_ai import THREAT_RADIUS, BasicAI, is_military
from core.ai.march_planning import MarchMixin
from core.ai.tactics import Tactics
from core.placement import hop_distances
from core.systems.logistics import Logistics
from world.technology import kingdom_effect
from world.unit import UnitType

NEAR_RADIUS = 6  # rayon des voisinages gardés en mémoire (déplacement et portée d'une unité)


class AdvancedAI(MarchMixin, BasicAI):
    """IA de royaume qui ménage son ravitaillement."""

    def __init__(self, kingdom_id: int, params: dict, rng: Optional[random.Random] = None):
        super().__init__(kingdom_id, params, rng)
        self.objective: Optional[int] = None  # centre de la ville visée
        self._approach: List[int] = []  # où marcher pour l'atteindre

        self._zones: Dict[tuple, Dict[int, int]] = {}  # abords surveillés de chaque ville
        self._near_cache: Dict[int, Dict[int, int]] = {}  # voisinages, fixes toute la partie

        # Contexte du tour
        self.tactics: Optional[Tactics] = None
        self.supplied: Set[int] = set()
        self._turn_open = False
        self._observed: Dict[object, object] = {}  # valable jusqu'à la prochaine observation
        self._viewed_units: Dict[int, int] = {}
        self._viewed_cities: Dict[int, int] = {}
        self._costs: Dict[UnitType, Dict[int, float]] = {}
        self._returns: Dict[UnitType, Dict[int, int]] = {}

    # ---------- Déroulé du tour ----------

    def play_turn(self, state, engine) -> None:
        self.state, self.engine = state, engine
        self._begin_turn()
        self.observe()
        self.manage_roads()
        self.manage_constructions()
        self.manage_purchases()
        self.manage_units()

    def _begin_turn(self) -> None:
        """Oublie les calculs du tour précédent."""
        for cache in (self._fields, self._wealth, self._costs, self._returns):
            cache.clear()
        self._turn_open = False
        self.tactics = Tactics(self.state, self._near)
        self.supplied = Logistics.get_supplied_tiles(self.state, self.kingdom_id)

    # ---------- Connaissance du monde ----------

    def observe(self) -> None:
        """Met à jour ce que le royaume voit.

        La vue complète n'est calculée qu'une fois par tour ; ensuite, seul s'ajoute ce que
        révèlent les unités déplacées et les tuiles gagnées. Ce qui a été vu pendant le tour
        reste exact, puisque aucun autre royaume ne joue entre-temps.
        """
        if self._turn_open:
            seen = self._newly_seen()
        else:
            self._recall_cities()
            self._learn(self.engine.refresh_discovery(self.kingdom_id))
            self.visible = 0
            self._viewed_units.clear()
            self._viewed_cities.clear()
            seen = self._newly_seen()
            self._turn_open = True
        self.visible |= seen
        self._learn(seen)
        self._observed.clear()
        self.tactics.watch(u for u in self.visible_enemies() if is_military(u))
        for city in self.state.cities:
            if city.owner == self.kingdom_id or any(self._sees(t) for t in city.tile_ids):
                self.known_cities[city.center_tile_id] = city.owner

    def _newly_seen(self) -> int:
        """Bitmask vu par les unités et les villes qui ont changé depuis le dernier appel."""
        seen = 0
        for unit in self.get_own_units(self.state):
            if self._viewed_units.get(unit.id) != unit.tile_id:
                self._viewed_units[unit.id] = unit.tile_id
                seen |= self._vision(unit)
        for city in self.get_own_cities(self.state):
            if self._viewed_cities.get(city.id) != len(city.tile_ids):
                self._viewed_cities[city.id] = len(city.tile_ids)
                seen |= city.get_visibility_mask(self.state.map)
        return seen

    def _vision(self, unit) -> int:
        """Bitmask vu par une unité, comme GameState mais sans parcourir toute la carte."""
        mask = unit.get_visibility_mask(self.state.map)
        tiles = self.state.map.tiles
        for _ in range(int(kingdom_effect(self.state, self.kingdom_id, "vision_bonus"))):
            for tile_id in [t for t in self._near(unit.tile_id) if mask >> t & 1]:
                for neighbor in tiles[tile_id].neighbors:
                    mask |= 1 << neighbor
        return mask

    def _learn(self, mask: int) -> None:
        """Ajoute des tuiles à celles que le royaume a découvertes."""
        new_tiles = mask & ~self._known_mask
        self._known_mask |= mask
        while new_tiles:
            lowest = new_tiles & -new_tiles
            self.known.add(lowest.bit_length() - 1)
            new_tiles ^= lowest

    def _recall_cities(self) -> None:
        """Corrige la mémoire des villes : pertes subies, ou oubli dû au chargement d'une partie."""
        discovered = self.state.kingdom_discovered.get(self.kingdom_id, 0)
        amnesia = not self.known_cities
        for city in self.state.cities:
            center = city.center_tile_id
            if self.known_cities.get(center) == self.kingdom_id or (amnesia and discovered >> center & 1):
                self.known_cities[center] = city.owner

    def visible_enemies(self) -> list:
        return self._until_observation("enemies", super().visible_enemies)

    def _until_observation(self, key, compute):
        """Garde un résultat jusqu'à la prochaine observation, donc jusqu'à la prochaine action."""
        if key not in self._observed:
            self._observed[key] = compute()
        return self._observed[key]

    def _near(self, tile_id: int) -> Dict[int, int]:
        """Distances en tuiles autour d'une tuile, jusqu'à NEAR_RADIUS (la carte ne change pas)."""
        if tile_id not in self._near_cache:
            self._near_cache[tile_id] = hop_distances(self.state.map, [tile_id], NEAR_RADIUS)
        return self._near_cache[tile_id]

    def threats_to(self, city) -> list:
        return self._until_observation(("threats", city.id), lambda: self._find_threats(city))

    def _find_threats(self, city) -> list:
        """Ennemis armés visibles à THREAT_RADIUS tuiles au plus du territoire."""
        key = (city.id, len(city.tile_ids))
        if key not in self._zones:
            self._zones[key] = hop_distances(self.state.map, city.tile_ids, THREAT_RADIUS)
        zone = self._zones[key]
        return [u for u in self.visible_enemies() if u.tile_id in zone and is_military(u)]

    def _is_land(self, tile_id: int) -> bool:
        return not self.state.map.tiles[tile_id].is_water()

    def _stock(self, resource: str) -> float:
        return self.state.player_resources[self.kingdom_id][resource]
