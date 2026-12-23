"""
Itinéraires de plusieurs tours : le chemin qui demande le moins de TOURS, pas le moins de points.

Un tour est un seul déplacement, d'une tuile où l'on s'arrête à une autre ; les points restants sont
perdus. Le nombre de tours ne se déduit donc pas du coût total : une tuile trop chère fait attendre,
une zone de contrôle arrête, une unité amie se traverse sans offrir de halte. La recherche avance
tour par tour (Field) : chaque tour part de toutes les tuiles où le précédent a pu s'achever.

À nombre de tours égal, on préfère dans l'ordre : les haltes à terre, les haltes ravitaillées, le
moindre coût, puis un choix fixe. Une tuile atteinte pour la première fois au tour n vient toujours
d'une tuile atteinte pour la première fois au tour n - 1 ; il suffit donc de partir une fois de
chacune, et le résultat reste exact.

Rien n'est lu que le royaume ne sache (voir ControlZone), et aucun trajet ne passe par la terra
incognita. Les règles de déplacement restent celles de Movement, qui valide chaque pas.
"""

import heapq
import math
from typing import Callable, Collection, Dict, List, NamedTuple, Optional, Set, Tuple
from weakref import WeakKeyDictionary

import numpy as np

from core.systems.control_zone import EVERYTHING, ControlZone
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from world.technology import kingdom_effect

_AT_SEA, _HUNGRY = 1000, 1  # poids d'une halte sur l'eau et d'une halte sans ravitaillement
_LINE_STEP = 0.5  # cellules entre deux points d'un vol où l'on vérifie que la terre est connue


class Route(NamedTuple):
    """Trajet vers une tuile."""

    legs: Tuple[Tuple[int, ...], ...]  # un tour chacune : tuiles, du départ à la halte
    cost: float = 0.0
    risk: int = 0  # haltes intermédiaires exposées, voir Pathfinder.stop_risks

    @property
    def turns(self) -> int:
        return len(self.legs)

    @property
    def tiles(self) -> List[int]:
        """Toutes les tuiles, départ compris, sans répéter les haltes."""
        return [self.legs[0][0]] + [t for leg in self.legs for t in leg[1:]] if self.legs else []


class Pathfinder:
    """Ce que sait un royaume de la carte, à un instant donné, pour y tracer des trajets.

    À refaire quand la partie change. refresh() suffit après un déplacement.
    """

    def __init__(self, state, owner: int):
        self.state, self.owner, self.tiles = state, owner, state.map.tiles
        self._costs: Dict = {}  # type d'unité -> {tuile: coût d'entrée}
        self._steps: Dict = {}  # type d'unité -> {tuile: [(voisine, coût)]}
        self._regions: Dict = {}  # type d'unité -> {tuile: numéro de la région reliée}
        self._origins: Dict = {}  # (type d'unité, points, tuile) -> voir origins()
        self._supplied: Optional[Set[int]] = None
        self.known: Set[int] = set()
        self._obstacles = (frozenset(),) * 4
        self.refresh()

    def refresh(self) -> Set[int]:
        """Relit unités, villes et brouillard. Rend les tuiles où un obstacle a changé.

        Les unités amies n'en sont pas : elles se traversent, et finissent par s'écarter.
        """
        state = self.state
        self._fields: Dict = {}
        self._outlook: Optional[int] = None
        self.bonus = kingdom_effect(state, self.owner, "movement_bonus")
        self.zone = zone = ControlZone(state, self.owner)
        before, known_before = self._obstacles, self.known
        known = zone.known
        # Hors de vue, une route qu'on n'y a jamais vue n'existe pas
        self.tiles = state.map.tiles
        if zone.memory is not None:
            self.tiles = {**state.map.tiles, **zone.stale.every()}
        self.all_known = known == EVERYTHING
        self.known = (
            set(self.tiles) if self.all_known else {t for t in self.tiles if known >> t & 1}
        )
        self.occupied: Dict[int, list] = {}  # unités connues, par tuile
        for unit in state.units:
            if unit.owner == self.owner or zone.visible >> unit.tile_id & 1:
                self.occupied.setdefault(unit.tile_id, []).append(unit)
        self.blocked = {t for t in self.occupied if zone.occupies(self.tiles[t])}
        self.by_forts = zone.tiles_held_by_forts()
        self.controlled = zone.tiles_held_by_units() | self.by_forts
        # Un centre étranger ne se traverse qu'en passant : s'y arrêter le prendrait
        self.foreign = zone.city_centers(lambda owner: owner != self.owner) & self.known
        self._obstacles = self.blocked, self.controlled, self.by_forts, zone.closed
        changed = {t for old, new in zip(before, self._obstacles) for t in old ^ new}
        if changed or self.known != known_before:
            self._regions.clear()
            self._origins.clear()
        return changed

    def field(self, unit, passing: Collection = ()):
        """Recherche partant d'une unité, gardée jusqu'au prochain refresh().

        Args:
            passing: unités qui auront libéré leur tuile
        """
        key = unit, frozenset(passing) - {unit}
        if key not in self._fields:
            self._fields[key] = (FlightField if unit.FLY else Field)(self, unit, passing)
        return self._fields[key]

    def outlook(self, unit) -> int:
        """Résumé de ce qui peut raccourcir un trajet : terres connues, routes, points de l'unité."""
        if self._outlook is None:
            roads = sum(1 << t for t in self.known if Movement.has_road(self.tiles[t]))
            self._outlook = hash((self.zone.known, roads, self.bonus))
        return hash((self._outlook, unit.max_distance))

    # ---------- Règles ----------

    def entry_cost(self, unit_type, tile_id: int) -> float:
        """Movement.get_tile_cost, retenu : on le demande des dizaines de milliers de fois."""
        costs = self._costs.setdefault(unit_type, {})
        cost = costs.get(tile_id)
        if cost is None:
            cost = costs[tile_id] = Movement.get_tile_cost(self.tiles[tile_id], unit_type)
        return cost

    def steps(self, unit_type, tile_id: int) -> list:
        """Voisines où ce type d'unité peut entrer, avec leur coût."""
        steps = self._steps.setdefault(unit_type, {})
        if tile_id not in steps:
            costs = ((n, self.entry_cost(unit_type, n)) for n in sorted(self.tiles[tile_id].neighbors))
            steps[tile_id] = [(n, cost) for n, cost in costs if cost != math.inf]
        return steps[tile_id]

    def origins(self, unit_type, budget: float, tile_id: int) -> Dict[int, Tuple[float, int]]:
        """Tuiles d'où l'on arrive ici en un tour : {tuile: (coût, tuile suivante du trajet)}."""
        key = unit_type, budget, tile_id
        if key in self._origins:
            return self._origins[key]
        tiles, found, done = self.tiles, {tile_id: (0.0, tile_id)}, set()
        heap = [(0.0, tile_id)]
        while heap:
            cost, current = heapq.heappop(heap)
            if current in done:
                continue
            done.add(current)
            if current != tile_id and current in self.controlled:
                continue  # on en part, on ne la traverse pas
            total = cost + self.entry_cost(unit_type, current)
            if total > budget or current in self.blocked:
                continue
            for n in tiles[current].neighbors:
                if (n in self.known and total < found.get(n, (math.inf,))[0]
                        and not (n in self.by_forts and current in Movement.barred_steps(
                            self.state.map, n, unit_type, self.zone))):
                    found[n] = total, current
                    heapq.heappush(heap, (total, n))
        self._origins[key] = found
        return found

    def taken(self, unit, passing: Collection = ()) -> Set[int]:
        """Tuiles où l'unité ne peut pas s'arrêter : occupées, ou centres de villes fermées."""
        return self.zone.closed | {
            t for t, units in self.occupied.items()
            if any(other is not unit and other not in passing for other in units)
        }

    def suits(self, unit, tile_id: int) -> bool:
        """L'unité peut s'arrêter sur ce milieu, terre ou eau."""
        if not self.tiles[tile_id].is_water():
            return unit.land_affinity
        return unit.water_affinity

    def supplied(self, unit) -> Collection[int]:
        """Tuiles où l'unité ne manquerait de rien : toutes si elle se passe de ravitaillement."""
        if Logistics.is_exempt(self.state, unit):
            return self.tiles
        if self._supplied is None:
            self._supplied = Logistics.get_supplied_tiles(self.state, self.owner)
        return self._supplied

    def stop_risks(self, unit) -> Callable[[int], int]:
        """Ce que coûte une halte avant l'arrivée : une troupe se bat mal sur l'eau, puis la faim."""
        tiles, supplied = self.tiles, self.supplied(unit)
        if unit.FLY or not unit.land_affinity:
            return lambda t: _HUNGRY * (t not in supplied)
        return lambda t: _AT_SEA * tiles[t].is_water() + _HUNGRY * (t not in supplied)

    def connected(self, unit, tile_id: int) -> bool:
        """Faux si aucun chemin connu ne peut exister : évite de fouiller toute la carte."""
        if tile_id not in self.known:
            return False
        if unit.FLY:
            return True
        regions = self._regions.setdefault(unit.unit_type, {})
        if unit.tile_id not in regions:
            region = len(regions)  # la taille ne fait que croître : numéro unique
            regions[unit.tile_id], queue = region, [unit.tile_id]
            while queue:
                for n, _ in self.steps(unit.unit_type, queue.pop()):
                    if n not in regions and n in self.known and n not in self.blocked:
                        regions[n] = region
                        queue.append(n)
        return regions.get(tile_id) == regions[unit.tile_id]


class Field:
    """Tuiles qu'une unité peut atteindre, avec le nombre de tours ; calculé à la demande."""

    def __init__(self, finder: Pathfinder, unit, passing: Collection = ()):
        self.finder, self.unit = finder, unit
        self.budget = self._points(unit) + finder.bonus
        self.taken = finder.taken(unit, passing)
        self._risk_of = finder.stop_risks(unit)
        self.turns = 0
        self._frontier = [unit.tile_id]
        # Étapes explorées : (tuile, étape précédente, vrai si un nouveau tour commence ici)
        self._marks: List[tuple] = [(unit.tile_id, None, True)]
        self.reached = {unit.tile_id: (0, 0, 0.0, 0)}  # tuile -> (tours, risque, coût, étape)
        self._before: Dict[int, List[int]] = {}

    @staticmethod
    def _points(unit) -> float:
        return unit.max_distance

    def can_stop(self, tile_id: int) -> bool:
        return tile_id not in self.taken and self.finder.suits(self.unit, tile_id)

    @property
    def exhausted(self) -> bool:
        return not self._frontier

    def search(self, wanted: Collection[int]) -> None:
        """Explore jusqu'à atteindre toutes ces tuiles, ou jusqu'à ne plus pouvoir avancer."""
        for _ in self.searching(wanted):
            pass

    def searching(self, wanted: Collection[int]):
        """Comme search(), mais rend la main après chaque tour exploré."""
        missing = [
            t for t in wanted if t not in self.reached and self.can_stop(t)
            and self.finder.connected(self.unit, t)
        ]
        while self._frontier and any(t not in self.reached for t in missing):
            self._explore()
            yield

    def route(self, tile_id: int) -> Optional[Route]:
        """Meilleur trajet vers une tuile, None s'il n'y en a pas."""
        self.search((tile_id,))
        if tile_id not in self.reached:
            return None
        _, risk, cost, mark = self.reached[tile_id]
        legs, leg = [], []
        while mark is not None:
            tile, previous, starts = self._marks[mark]
            leg.append(tile)
            if starts and len(leg) > 1:
                legs.append(tuple(reversed(leg)))
            if starts:
                leg = []
            mark = previous
        return Route(tuple(reversed(legs)), cost, risk)

    def before(self, tile_id: int) -> List[int]:
        """Tuiles atteintes d'où l'unité peut venir ici en un tour, la meilleure d'abord.

        Celle-ci en fait partie : on peut y attendre. À égalité, celle qui a le plus avancé.
        """
        if tile_id not in self._before:
            reached, start, foreign = self.reached, self.unit.tile_id, self.finder.foreign
            origins = self._origins(tile_id)
            self._before[tile_id] = sorted(
                (t for t in origins if t in reached and (t == start or t not in foreign)),
                key=lambda t: (reached[t][1] + (t != start and self._risk_of(t)),
                               round(reached[t][2] + origins[t][0], 6), -reached[t][2], t),
            )
        return self._before[tile_id]

    def _origins(self, tile_id: int) -> Dict[int, Tuple[float, int]]:
        return self.finder.origins(self.unit.unit_type, self.budget, tile_id)

    def leg(self, start: int, end: int) -> Tuple[int, ...]:
        """Trajet d'un tour d'une tuile à une autre, une seule tuile pour une attente."""
        origins, leg = self._origins(end), [start]
        while leg[-1] != end:
            leg.append(origins[leg[-1]][1])
        return tuple(leg)

    def _sources(self) -> list:
        """Départs du tour suivant : (risque, coût, tuile, étape)."""
        sources = []
        for tile_id in self._frontier:
            turns, risk, cost, mark = self.reached[tile_id]
            if turns:
                risk += self._risk_of(tile_id)
                self._marks.append((tile_id, mark, True))
                mark = len(self._marks) - 1
            sources.append((risk, cost, tile_id, mark))
        return sources

    def _explore(self) -> None:
        """Joue un tour de plus depuis toutes les tuiles où le précédent a pu finir."""
        finder, marks, reached = self.finder, self._marks, self.reached
        unit_type, budget = self.unit.unit_type, self.budget
        known, blocked, controlled = finder.known, finder.blocked, finder.controlled
        steps = finder._steps.setdefault(unit_type, {})
        # Du moins risqué et moins cher au plus ; un second passage n'apporte quelque chose que s'il
        # laisse plus de points à dépenser ce tour-ci
        heap = [(risk, cost, 0, tile, mark) for risk, cost, tile, mark in self._sources()]
        heapq.heapify(heap)
        starts = {mark for *_, mark in heap}
        spent_at: Dict[int, float] = {}
        previous_turn, self.turns, self._frontier = self.turns, self.turns + 1, []
        while heap:
            risk, cost, spent, tile, mark = heapq.heappop(heap)
            if spent >= spent_at.get(tile, math.inf):
                continue
            spent_at[tile] = spent
            barred = ()
            if mark in starts:
                if tile in finder.by_forts:
                    barred = Movement.barred_steps(finder.state.map, tile, unit_type, finder.zone)
            else:
                if tile not in reached:
                    if self.can_stop(tile):
                        reached[tile] = (self.turns, risk, cost, mark)
                        if tile not in finder.foreign:
                            self._frontier.append(tile)
                elif (reached[tile][0] < previous_turn and tile not in finder.by_forts
                      and tile not in finder.foreign):
                    continue  # un tour précédent est déjà parti d'ici, avec tous ses points
                if tile in controlled:
                    continue  # on peut y entrer, pas la traverser
            for neighbor, step in steps.get(tile) or finder.steps(unit_type, tile):
                total = spent + step
                if (total > budget or total >= spent_at.get(neighbor, math.inf)
                        or neighbor not in known or neighbor in blocked or neighbor in barred):
                    continue
                marks.append((neighbor, mark, False))
                heapq.heappush(heap, (risk, cost + step, total, neighbor, len(marks) - 1))


class FlightField(Field):
    """Tuiles qu'atteint un avion : en ligne droite, sans survoler de terre inconnue."""

    @staticmethod
    def _points(unit) -> float:
        return unit.MAX_DISTANCE

    def _explore(self) -> None:
        tiles, sources = self.finder.tiles, self._sources()
        self.turns, self._frontier = self.turns + 1, []
        goals = [t for t in sorted(self.finder.known) if t not in self.reached and self.can_stop(t)]
        if not goals or not sources:
            return
        starts = np.array([tiles[tile].center for _, _, tile, _ in sources])
        ends = np.array([tiles[t].center for t in goals])
        # Même mesure que Movement.get_reachable_tiles_fly
        lengths = (np.abs(ends[None, :, 0] - starts[:, None, 0])
                   + np.abs(ends[None, :, 1] - starts[:, None, 1])) / 6
        costs = np.array([[1e6 * risk + cost] for risk, cost, _, _ in sources]) + lengths
        costs[lengths > self.budget] = np.inf
        for column, goal in enumerate(goals):
            while True:
                row = int(costs[:, column].argmin())
                if costs[row, column] == np.inf:
                    break
                risk, cost, tile, mark = sources[row]
                if not self._sees_the_way(starts[row], ends[column]):
                    costs[row, column] = np.inf
                    continue
                self._marks.append((goal, mark, False))
                self.reached[goal] = (
                    self.turns, risk, cost + float(lengths[row, column]), len(self._marks) - 1
                )
                if goal not in self.finder.foreign:
                    self._frontier.append(goal)
                break

    def _origins(self, tile_id: int) -> Dict[int, Tuple[float, int]]:
        tiles = self.finder.tiles
        end, found = np.array(tiles[tile_id].center), {}
        for origin in self.reached:
            start = np.array(tiles[origin].center)
            length = float(np.abs(end - start).sum()) / 6
            if length <= self.budget and self._sees_the_way(start, end):
                found[origin] = length, tile_id
        return found

    def _sees_the_way(self, start, end) -> bool:
        """Aucune terre inconnue sous une ligne droite."""
        grid = None if self.finder.all_known else _grid_of(self.finder.state.map)
        if grid is None:
            return True
        count = int(math.hypot(*(end - start)) / _LINE_STEP) + 2
        xs, ys = (np.linspace(a, b, count).astype(int) for a, b in zip(start, end))
        return self.finder.known.issuperset(grid[ys, xs].tolist())


_GRIDS: WeakKeyDictionary = WeakKeyDictionary()  # carte -> tuile de chaque cellule


def _grid_of(map_):
    """Tuile de chaque cellule, None pour une carte de test sans cellules."""
    if getattr(map_, "grid", None) is None:
        return None
    if map_ not in _GRIDS:
        _GRIDS[map_] = np.array(map_.grid)
    return _GRIDS[map_]
