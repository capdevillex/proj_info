"""
Routes, trajets et ravitaillement d'AdvancedAI.

Une unité ne s'éloigne que si elle peut rentrer avant la fin du délai de grâce. Les routes
étendent le ravitaillement : ce sont elles qui permettent de tenir un siège lointain.
"""

import math
from typing import Dict, Iterable, List, Set

from core.ai.paths import tiles_within, travel_costs, turns_to_reach
from core.placement import hop_distances
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from world.biome import Biome
from world.technology import kingdom_effect
from world.unit import UnitType

ROADS_PER_TURN = 4
ROAD_STOCK_RESERVE = 10  # bois et pierre laissés aux bâtiments
ROAD_LINK_MAX_COST = 25  # trajet au-delà duquel relier deux villes n'en vaut pas la peine


class MarchMixin:
    """Déplacements d'AdvancedAI, à combiner avec BasicAI."""

    # ---------- Routes ----------

    def manage_roads(self) -> None:
        """Prolonge les routes vers le front, puis relie les villes entre elles."""
        budget = ROADS_PER_TURN
        if self.objective is not None:
            budget -= self._extend_road(self._path_to_front(), budget)
        for center in self._unlinked_cities():
            if budget <= 0:
                return
            budget -= self._extend_road(self._path_from_capital(center), budget)

    def _extend_road(self, path: List[int], budget: int) -> int:
        """Bâtit les premiers tronçons manquants d'un trajet ; retourne leur nombre."""
        built = 0
        for tile_id in path:
            stock = min(self._stock("wood"), self._stock("stone"))
            if built >= budget or stock <= ROAD_STOCK_RESERVE:
                break
            tile = self.state.map.tiles[tile_id]
            if Movement.has_road(tile) or tile.is_water():
                continue
            if not self.engine.build_construction(tile, "Route", self.kingdom_id):
                break  # territoire étranger
            built += 1
        if built:  # portée de ravitaillement et coûts de trajet ont changé
            self.supplied = Logistics.get_supplied_tiles(self.state, self.kingdom_id)
            self._costs.clear()
            self._returns.clear()
            self._fields.clear()
        return built

    def _path_to_front(self) -> List[int]:
        """Trajet de la ville la plus proche de l'objectif jusqu'à ses abords."""
        field = self._field(self._approach, UnitType.SOLDIER)
        starts = [c.center_tile_id for c in self.get_own_cities(self.state) if c.center_tile_id in field]
        if not starts:
            return []
        return self._descend(field, min(starts, key=lambda t: (field[t], t)))

    def _path_from_capital(self, center: int) -> List[int]:
        """Trajet de la première ville du royaume vers une autre, s'il est assez court."""
        capital = self.get_own_cities(self.state)[0].center_tile_id
        field = self._field([center], UnitType.SOLDIER)
        return self._descend(field, capital) if field.get(capital, math.inf) <= ROAD_LINK_MAX_COST else []

    def _descend(self, field: Dict[int, float], start: int) -> List[int]:
        """Trajet qui suit un champ de coûts jusqu'à sa source."""
        path = [start]
        costs = self._entry_costs(UnitType.SOLDIER)
        while field[path[-1]] > 0:
            steps = [n for n in self.state.map.tiles[path[-1]].neighbors if n in field]
            path.append(min(steps, key=lambda n: (field[n] + costs.get(n, 1.0), n)))
        return path

    def _unlinked_cities(self) -> List[int]:
        """Centres des villes que ni route ni territoire continu ne relient à la première."""
        cities = self.get_own_cities(self.state)
        if len(cities) < 2:
            return []
        tiles = self.state.map.tiles
        linked = hop_distances(
            self.state.map, [cities[0].center_tile_id], passable=lambda t: Movement.has_road(tiles[t])
        )
        return [c.center_tile_id for c in cities[1:] if c.center_tile_id not in linked]

    # ---------- Déplacements et ravitaillement ----------

    def _entry_costs(self, unit_type: UnitType) -> Dict[int, float]:
        """Coût d'entrée, routes comprises, des tuiles praticables par un type d'unité."""
        if unit_type not in self._costs:
            tiles = self.state.map.tiles
            terrain = {biome: Movement.get_movement_cost(biome, unit_type) for biome in Biome}
            costs = {}
            for tile_id in self.known:
                tile = tiles[tile_id]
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
                self.state.map.tiles, key[0], self._entry_costs(unit_type), limit
            )
        return self._fields[key]

    def _return_turns(self, unit) -> Dict[int, int]:
        """Tours nécessaires à ce type d'unité pour retrouver le ravitaillement."""
        if unit.unit_type not in self._returns:
            bonus = kingdom_effect(self.state, self.kingdom_id, "movement_bonus")
            costs = self._entry_costs(unit.unit_type)
            self._returns[unit.unit_type] = turns_to_reach(
                self.state.map.tiles,
                [t for t in self.supplied if t in costs],
                costs,
                unit.MAX_DISTANCE + bonus,
                Logistics.GRACE_TURNS,
            )
        return self._returns[unit.unit_type]

    def _sustainable(self, unit, tile_ids: Iterable[int]) -> Set[int]:
        """Tuiles où l'unité peut finir son tour et d'où elle rentrera avant l'attrition."""
        if unit.FLY or unit.unit_type == UnitType.COLON or not self.get_own_cities(self.state):
            return set(tile_ids)
        margin = max(0, Logistics.GRACE_TURNS - unit.turns_without_supply)
        turns = self._return_turns(unit)
        return {t for t in tile_ids if turns.get(t, math.inf) <= margin}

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
        blocked = {t for t, owner in occupied.items() if owner != self.kingdom_id}
        bonus = kingdom_effect(self.state, self.kingdom_id, "movement_bonus")
        costs = self._entry_costs(unit.unit_type)
        reach = tiles_within(
            self.state.map.tiles, unit.tile_id, costs, unit.max_distance + bonus, blocked
        )
        return {t for t in reach if t not in occupied}

    def _occupied_tiles(self) -> Dict[int, int]:
        """Occupant de chaque tuile, comme le moteur l'opposera au déplacement."""
        return {unit.tile_id: unit.owner for unit in self.state.units}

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
        if not options or not self.engine.move_unit(unit, min(options)[1]):
            return False
        self.observe()
        return True
