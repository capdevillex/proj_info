"""
Ce que le royaume sait du monde, et ses déplacements.

Tout ce que l'IA lit passe par cette vue : elle ne contient que des tuiles découvertes,
des unités visibles et le souvenir des villes aperçues. Les masques de vision sont mis en
cache, car ils sont recalculés après chaque action.
"""

import heapq
import math
from typing import Callable, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple

from core.placement import hop_distances
from core.relations import can_capture, friends_of, partners_of
from core.systems.control_zone import ControlZone
from core.systems.movement import Movement
from world.biome import Biome
from world.technology import kingdom_effect
from world.unit import UNIT_CLASS_MAP, UnitType


class CityMemory(NamedTuple):
    """Dernière observation d'une ville étrangère."""

    owner: int
    defended: bool  # une unité tenait le centre, ou le centre n'a jamais été vu


def is_armed(unit) -> bool:
    return unit.BASE_ATTACK > 0


class WorldView:
    """Connaissances d'un royaume, conservées et enrichies de tour en tour."""

    def __init__(self, kingdom_id: int):
        self.kingdom_id = kingdom_id
        self.state = None
        self.engine = None
        self.tiles: dict = {}

        self.known: Set[int] = set()  # tuiles découvertes
        self.foreign_cities: Dict[int, CityMemory] = {}  # centre -> souvenir
        self.foreign_land: Set[int] = set()  # tuiles vues sur le territoire d'un autre
        self.visible = 0  # masque des tuiles vues en ce moment
        self.foreigners: Dict[int, object] = {}  # tuile -> unité étrangère visible
        self.enemies: Dict[int, object] = {}  # tuile -> unité visible d'un royaume en guerre
        self.units: list = []
        self.cities: list = []

        self._known_mask = 0
        self._near: Dict[Tuple[int, int], FrozenSet[int]] = {}  # (tuile, rayon) -> voisinage
        self._balls: Dict[Tuple[int, int], int] = {}  # le même, en masque
        self._territories: Dict[Tuple[int, int], Tuple[int, int]] = {}
        self._fields: Dict[Tuple[FrozenSet[int], UnitType], Dict[int, float]] = {}
        self._rings: Optional[Dict[int, FrozenSet[int]]] = None  # voir fort_rings
        self._reach: Dict[int, Set[int]] = {}  # id d'unité -> tuiles accessibles, jusqu'à la prochaine action
        self._costs: Dict[UnitType, Dict[int, float]] = {}  # coût d'entrée des tuiles, hors routes

    # ---------- Observation ----------

    def begin_turn(self, state, engine) -> None:
        self.state, self.engine, self.tiles = state, engine, state.map.tiles
        discovered = engine.refresh_discovery(self.kingdom_id)
        # Les villes d'une carte achetée se lisent dessus, comme pour un joueur
        for city in state.cities:
            center = city.center_tile_id
            if city.owner != self.kingdom_id and (discovered & ~self._known_mask) >> center & 1:
                self.foreign_cities.setdefault(center, CityMemory(city.owner, True))
        self._learn(discovered)
        self._fields.clear()
        self._costs.clear()  # un incendie change le coût d'une tuile
        self._rings = None
        self.vision_bonus = int(self.effect("vision_bonus"))
        self.movement_bonus = self.effect("movement_bonus")
        self.refresh()

    def forget_relations(self) -> None:
        """Une paix ou une guerre change les ennemis, leurs zones de contrôle et les trajets."""
        self._fields.clear()
        self._rings = None
        self.refresh()

    def effect(self, key: str, default: float = 0.0) -> float:
        """Bonus technologique du royaume."""
        return kingdom_effect(self.state, self.kingdom_id, key, default)

    def refresh(self) -> None:
        """Relit unités, villes et vision ; à appeler après toute action."""
        state, me = self.state, self.kingdom_id
        self._reach.clear()
        self.units = [u for u in state.units if u.owner == me]
        self.cities = [c for c in state.cities if c.owner == me]

        visible = 0
        for unit in self.units:
            visible |= self._ball(unit.tile_id, (2 if unit.SCOUT else 1) + self.vision_bonus)
        for city in self.cities:
            visible |= self._city_masks(city)[1]
        if self.effect("partner_vision"):
            partners = partners_of(state, me)
            for city in state.cities:
                if city.owner in partners:
                    visible |= self._city_masks(city)[1]
        for seller in state.diplomacy.sellers(me, state.turn):
            visible |= state.own_visibility(seller)
        self.visible = visible
        if self.engine is not None:
            self.engine.remember(me, visible)
        self.zone = ControlZone(state, me, visible)  # zones de contrôle ennemies
        self._learn(self._known_mask | visible)

        self.foreigners = {
            u.tile_id: u for u in state.units if u.owner != me and visible >> u.tile_id & 1
        }
        friends = friends_of(state, me)
        self.enemies = {t: u for t, u in self.foreigners.items() if u.owner not in friends}
        for city in state.cities:
            center = city.center_tile_id
            if city.owner == me:
                self.foreign_cities.pop(center, None)
                self.foreign_land -= city.tile_ids
                continue
            seen = visible & self._city_masks(city)[0]
            if not seen:
                continue
            self.foreign_land.update(t for t in city.tile_ids if seen >> t & 1)
            if seen >> center & 1:
                self.foreign_cities[center] = CityMemory(city.owner, center in self.foreigners)
            elif center not in self.foreign_cities:
                self.foreign_cities[center] = CityMemory(city.owner, True)
        self._recall(state.memories.get(me))

    def _recall(self, memory) -> None:
        """Terres des autres d'après leur dernier état vu ; et leurs villes, après un chargement."""
        if memory is None:
            return
        me = self.kingdom_id
        self.foreign_land = {t for t, s in memory.tiles.items() if s.owner not in (None, me)}
        for city in memory.cities.values():
            if city.center_seen and city.owner != me:
                self.foreign_cities.setdefault(city.center_tile_id, CityMemory(city.owner, True))

    def _learn(self, mask: int) -> None:
        new = mask & ~self._known_mask
        self._known_mask |= mask
        while new:
            lowest = new & -new
            self.known.add(lowest.bit_length() - 1)
            new ^= lowest

    def _ball(self, tile_id: int, radius: int) -> int:
        """Masque des tuiles à radius sauts au plus : la vision d'une unité."""
        key = (tile_id, radius)
        if key not in self._balls:
            self._balls[key] = sum(1 << t for t in self.near(tile_id, radius))
        return self._balls[key]

    def _city_masks(self, city) -> Tuple[int, int]:
        """Masques du territoire d'une ville et de ce qu'elle voit."""
        key = (city.id, len(city.tile_ids))
        if key not in self._territories:
            own = sum(1 << t for t in city.tile_ids)
            self._territories[key] = (own, sum(1 << t for t in self.hops(city.tile_ids, 1)))
        return self._territories[key]

    def targets(self) -> Dict[int, CityMemory]:
        """Villes étrangères connues que le royaume peut prendre ce tour-ci."""
        return {
            center: memory for center, memory in self.foreign_cities.items()
            if can_capture(self.state, self.kingdom_id, memory.owner)
        }

    def sees(self, tile_id: int) -> bool:
        return bool(self.visible >> tile_id & 1)

    def armed_enemies(self) -> list:
        return [u for u in self.enemies.values() if is_armed(u)]

    def army(self) -> list:
        """Armée de terre et de l'air ; la marine a ses propres tâches (voir core/ai/navy.py)."""
        return [u for u in self.units if is_armed(u) and not u.is_boat]

    def colons(self) -> list:
        return [u for u in self.units if u.unit_type == UnitType.COLON]

    def is_city_state(self, kingdom_id: int) -> bool:
        kingdom = self.state.get_kingdom(kingdom_id)
        return kingdom is not None and kingdom.is_city_state

    def is_free(self, tile_id: int) -> bool:
        """Tuile sans unité, pour autant que le royaume le sache."""
        return not self.sees(tile_id) or not self.tiles[tile_id].units

    def free_territory(self) -> List[int]:
        """Tuiles terrestres du royaume sans unité, où recruter."""
        return [
            t for c in self.cities for t in sorted(c.tile_ids)
            if not self.tiles[t].units and not self.tiles[t].is_water()
        ]

    # ---------- Distances ----------

    def near(self, tile_id: int, radius: int) -> FrozenSet[int]:
        """Tuiles à radius sauts au plus, gardées en mémoire car la carte ne change pas de forme."""
        key = (tile_id, radius)
        if key not in self._near:
            self._near[key] = frozenset(self.hops([tile_id], radius))
        return self._near[key]

    def hops(self, sources: Iterable[int], limit: Optional[int] = None,
             passable: Optional[Callable[[int], bool]] = None) -> Dict[int, int]:
        """Distances en nombre de tuiles."""
        return hop_distances(self.state.map, sources, limit, passable)

    def fort_rings(self, unit_type: UnitType) -> Dict[int, FrozenSet[int]]:
        """Tuiles entre lesquelles les forts ennemis connus interdisent à ce type de passer."""
        if UNIT_CLASS_MAP[unit_type].BASE_ATTACK <= 0:
            return {}
        if self._rings is None:
            self._rings = self.zone.fort_rings()
        return self._rings

    def field(self, sources: Iterable[int], unit_type: UnitType = UnitType.SOLDIER) -> Dict[int, float]:
        """Coût de trajet de chaque tuile découverte vers la plus proche des sources.

        Partagé entre les unités pendant tout le tour : les tuiles découvertes entre-temps
        attendront le suivant.
        """
        key = (frozenset(sources), unit_type)
        if key in self._fields:
            return self._fields[key]
        if unit_type not in self._costs:
            by_biome = {b: Movement.get_movement_cost(b, unit_type) for b in Biome}
            self._costs[unit_type] = {t: by_biome[tile.biome] for t, tile in self.tiles.items()}
        costs, tiles, known = self._costs[unit_type], self.tiles, self.known
        rings, no_fort = self.fort_rings(unit_type), frozenset()

        distances = {t: 0.0 for t in key[0]}
        heap = [(0.0, t) for t in sorted(key[0])]
        while heap:
            distance, current = heapq.heappop(heap)
            if distance > distances[current]:
                continue
            tile = tiles[current]
            # Le champ se lit à rebours : venir d'un voisin coûte l'entrée sur current
            cost = costs[current]
            if cost == math.inf:
                cost = 1.0  # source inaccessible en soi (bateau en mer) : on s'en approche
            elif tile.constructions and Movement.has_road(self.zone.stale.get(current, tile)):
                cost /= Movement.ROAD_COST_DIVISOR
            distance += cost
            forts = rings.get(current, no_fort)
            for neighbor in tile.neighbors:
                if forts and forts & rings.get(neighbor, no_fort):
                    continue
                if distance < distances.get(neighbor, math.inf) and neighbor in known:
                    if costs[neighbor] < math.inf:
                        distances[neighbor] = distance
                        heapq.heappush(heap, (distance, neighbor))
        self._fields[key] = distances
        return distances

    def forget_roads(self) -> None:
        """À appeler après des travaux : les champs de distance ont changé."""
        self._fields.clear()

    def turns(self, distance: float, unit_type: UnitType = UnitType.SOLDIER) -> int:
        """Nombre de tours pour parcourir cette distance."""
        return math.ceil(distance / (UNIT_CLASS_MAP[unit_type].MAX_DISTANCE + self.movement_bonus))

    # ---------- Actions ----------

    def reach(self, unit) -> Set[int]:
        """Tuiles découvertes où l'unité peut aller ce tour-ci."""
        if unit.id not in self._reach:
            self._reach[unit.id] = (
                Movement.get_reachable_tiles(self.state, unit, self.zone) & self.known
            )
        return self._reach[unit.id]

    def move(self, unit, tile_id: int) -> bool:
        if not self.engine.move_unit(unit, tile_id, self.zone):
            return False
        self.refresh()
        return True

    def step(self, unit, field: Dict[int, float]) -> bool:
        """Avance l'unité vers la source d'un champ, si cela l'en rapproche."""
        here = field.get(unit.tile_id, math.inf)
        if here == 0 or not unit.can_move():
            return False
        options = [(field[t], t) for t in self.reach(unit) if t in field]
        if not options or min(options)[0] >= here:
            return False
        return self.move(unit, min(options)[1])
