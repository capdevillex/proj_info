"""
Routes, trajets et ravitaillement d'AdvancedAI.

Une unité ne s'éloigne que si elle peut rentrer avant la fin du délai de grâce. Les routes
étendent le ravitaillement : ce sont elles qui permettent de tenir un siège lointain.
"""

import math
from typing import Dict, Iterable, List, Set

from core.ai.paths import tiles_within, travel_costs, turns_to_reach
from core.relations import friends_of
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from world.biome import Biome
from world.technology import kingdom_effect
from world.unit import UnitType

ROADS_PER_TURN = 4
ROAD_STOCK_RESERVE = 10  # bois et pierre laissés aux bâtiments


class MarchMixin:
    """Déplacements d'AdvancedAI, à combiner avec BasicAI."""

    # ---------- Routes ----------

    def manage_roads(self) -> None:
        """Prolonge les routes vers le front (manage_trade relie les villes entre elles)."""
        if self.objective is not None:
            self._extend_road(self._path_to_front())

    def _extend_road(self, path: List[int]) -> None:
        """Bâtit les premiers tronçons manquants d'un trajet."""
        built = 0
        for tile_id in path:
            stock = min(self._stock("wood"), self._stock("stone"))
            if built >= ROADS_PER_TURN or stock <= ROAD_STOCK_RESERVE:
                break
            tile = self.state.map.tiles[tile_id]
            if Movement.has_road(tile) or tile.is_water():
                continue
            if not self.engine.build_construction(tile, "Route", self.kingdom_id):
                break  # territoire étranger
            built += 1
        if built:
            self.forget_roads()

    def forget_roads(self) -> None:
        """Portée de ravitaillement et coûts de trajet ont changé."""
        super().forget_roads()
        self.supplied = Logistics.get_supplied_tiles(self.state, self.kingdom_id)
        self._costs.clear()
        self._returns.clear()

    def _path_to_front(self) -> List[int]:
        """Trajet de la ville la plus proche de l'objectif jusqu'à ses abords."""
        field = self._field(self._approach, UnitType.SOLDIER)
        starts = [c.center_tile_id for c in self.get_own_cities(self.state) if c.center_tile_id in field]
        if not starts:
            return []
        return self._descend(field, min(starts, key=lambda t: (field[t], t)))

    def _descend(self, field: Dict[int, float], start: int) -> List[int]:
        """Trajet qui suit un champ de coûts jusqu'à sa source."""
        path = [start]
        costs = self._entry_costs(UnitType.SOLDIER)
        while field[path[-1]] > 0:
            steps = [n for n in self.state.map.tiles[path[-1]].neighbors if n in field]
            path.append(min(steps, key=lambda n: (field[n] + costs.get(n, 1.0), n)))
        return path

    # ---------- Déplacements et ravitaillement ----------

    def _entry_costs(self, unit_type: UnitType) -> Dict[int, float]:
        """Coût d'entrée, routes comprises, des tuiles praticables par un type d'unité."""
        if unit_type not in self._costs:
            tiles = self.state.map.tiles
            terrain = {biome: Movement.get_movement_cost(biome, unit_type) for biome in Biome}
            costs, stale = {}, self.control_zone().stale
            for tile_id in self.known:
                tile = stale.get(tile_id) or tiles[tile_id]
                if self._can_enter(unit_type, tile):
                    # Seule une construction (route) fait varier le coût d'un même terrain
                    built = tile.constructions
                    costs[tile_id] = (
                        Movement.get_tile_cost(tile, unit_type) if built else terrain[tile.biome]
                    )
            self._costs[unit_type] = costs
        return self._costs[unit_type]

    def _field(
        self, targets: Iterable[int], unit_type: UnitType, limit: float = math.inf
    ) -> Dict[int, float]:
        key = (frozenset(targets), unit_type, limit)
        if key not in self._fields:
            self._fields[key] = travel_costs(
                self.state.map.tiles, key[0], self._entry_costs(unit_type), limit,
                self.fort_rings(unit_type),
            )
        return self._fields[key]

    def _return_turns(self, unit) -> Dict[int, int]:
        """Tours nécessaires à ce type d'unité pour trouver une place libre et ravitaillée."""
        if unit.unit_type not in self._returns:
            bonus = kingdom_effect(self.state, self.kingdom_id, "movement_bonus")
            costs = self._entry_costs(unit.unit_type)
            occupied = self._until_observation("occupied", self._occupied_tiles)
            self._returns[unit.unit_type] = turns_to_reach(
                self.state.map.tiles,
                [t for t in self.supplied if t in costs and t not in occupied],
                costs,
                unit.MAX_DISTANCE + bonus,
                Logistics.GRACE_TURNS,
                self.fort_rings(unit.unit_type),
            )
        return self._returns[unit.unit_type]

    def _sustainable(self, unit, tile_ids: Iterable[int]) -> Set[int]:
        """Tuiles où l'unité peut finir son tour et d'où elle rentrera avant l'attrition."""
        if unit.FLY or unit.SELF_SUPPLIED or not self.get_own_cities(self.state):
            return set(tile_ids)
        margin = max(0, Logistics.GRACE_TURNS - unit.turns_without_supply)
        turns = self._return_turns(unit)
        return {t for t in tile_ids if t in self.supplied or turns.get(t, math.inf) <= margin}

    def reachable(self, unit) -> Set[int]:
        """Tuiles accessibles d'où l'unité pourra encore se ravitailler à temps."""
        return self._until_observation(("sustainable", unit.id), lambda: self._safe_reach(unit))

    def _reach(self, unit) -> Set[int]:
        """Tuiles accessibles, sans égard au ravitaillement."""
        return self._until_observation(("reach", unit.id), lambda: self._find_reach(unit))

    def _find_reach(self, unit) -> Set[int]:
        """Mêmes règles que Movement.get_reachable_tiles, sur les coûts déjà calculés du tour."""
        if unit.FLY:
            return super().reachable(unit)
        if not unit.can_move():
            return set()
        occupied = self._until_observation("occupied", self._occupied_tiles)
        zone = self.control_zone()
        stops = self._until_observation("stops", self._stopping_tiles)
        passable = {self.kingdom_id, *friends_of(self.state, self.kingdom_id)}
        blocked = {t for t, owner in occupied.items() if owner not in passable}
        bonus = kingdom_effect(self.state, self.kingdom_id, "movement_bonus")
        costs = self._entry_costs(unit.unit_type)
        tiles = self.state.map.tiles
        barred = Movement.barred_steps(self.state.map, unit.tile_id, unit.unit_type, zone)
        reach = tiles_within(
            tiles, unit.tile_id, costs, unit.max_distance + bonus, blocked, stops, barred
        )
        return {t for t in reach if t not in occupied and t not in zone.closed}

    def _occupied_tiles(self) -> Dict[int, int]:
        """Occupant de chaque tuile, pour autant que le royaume le sache."""
        me = self.kingdom_id
        return {
            u.tile_id: u.owner for u in self.state.units if u.owner == me or self._sees(u.tile_id)
        }

    def _stopping_tiles(self) -> Set[int]:
        """Tuiles où une zone de contrôle ennemie arrête les unités du royaume."""
        zone = self.control_zone()
        return zone.tiles_held_by_units() | zone.tiles_held_by_forts()

    def _safe_reach(self, unit) -> Set[int]:
        tiles = self._reach(unit)
        if self._is_cut_off(unit):
            return tiles
        return self._sustainable(unit, tiles)

    def _is_cut_off(self, unit) -> bool:
        """Unité qui n'a plus aucun moyen de revenir à temps : autant se battre."""
        turns = self._return_turns(unit)
        return unit.tile_id not in turns and turns.keys().isdisjoint(self._reach(unit))

    def resupply(self, unit) -> bool:
        """Ramène au ravitaillement une unité qui ne peut plus attendre."""
        if self._sustainable(unit, [unit.tile_id]) or not unit.can_move():
            return False
        turns = self._return_turns(unit)
        options = [(turns[t], t) for t in self._reach(unit) if t in turns]
        if not options or not self.engine.move_unit(unit, min(options)[1], self.control_zone()):
            return False
        self.observe()
        return True
