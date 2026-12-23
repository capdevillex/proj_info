"""
Répartition d'un groupe d'unités autour d'une tuile : une place par unité.

Ce qui compte, dans l'ordre : placer le plus d'unités possible, éviter les tuiles sans
ravitaillement (la tuile visée exceptée), rester près d'elle, arriver en peu de tours, marcher peu.
Les durées comptent au carré : les premières unités vont au fond et laissent l'entrée aux suivantes.
L'ensemble est optimal à la fois pour toutes les unités, donc sans croisements inutiles, et ne dépend
pas de l'ordre où elles ont été choisies.

Autour d'une tuile de terre, toutes les places sont à terre : personne ne reste sur l'eau, qu'il est
permis de traverser. Une autre rive ne sert que si l'île visée est pleine, et une unité qui ne
peut pas rejoindre la destination reste où elle est. Autour d'une tuile d'eau, chacun va au plus
près selon ce qu'il peut faire.
"""

from collections import Counter
from typing import Collection, Dict, List, Sequence, Tuple

from config import GameConfig as gc
from core.placement import hop_distances
from core.systems.routes import Pathfinder

# Unités de la somme à minimiser ; Python calcule sur des entiers exacts, sans débordement
_TENTH, _TURN, _HOP, _HUNGRY, _LEFT_OUT = 1, 10**7, 10**14, 10**19, 10**23


def finish(work):
    """Mène d'une traite un calcul qui rend la main de temps en temps, et rend son résultat."""
    while True:
        try:
            next(work)
        except StopIteration as end:
            return end.value


def assign(costs: Sequence[Sequence[int]]) -> List[int]:
    """Colonne donnée à chaque ligne pour un coût total minimal (méthode hongroise).

    Il faut au moins autant de colonnes que de lignes.
    """
    return finish(_assigning(costs))


def _assigning(costs):
    """Comme assign(), en rendant la main après chaque ligne."""
    rows, columns = len(costs), len(costs[0]) if costs else 0
    row_price, column_price = [0] * (rows + 1), [0] * (columns + 1)
    owner, back = [0] * (columns + 1), [0] * (columns + 1)  # lignes et colonnes comptées à partir de 1
    for row in range(1, rows + 1):
        owner[0], column = row, 0
        slack, done = [None] * (columns + 1), [False] * (columns + 1)
        while owner[column]:
            done[column] = True
            line, price = costs[owner[column] - 1], row_price[owner[column]]
            best, nearest = None, 0
            for j in range(1, columns + 1):
                if done[j]:
                    continue
                reduced = line[j - 1] - price - column_price[j]
                if slack[j] is None or reduced < slack[j]:
                    slack[j], back[j] = reduced, column
                if best is None or slack[j] < best:
                    best, nearest = slack[j], j
            for j in range(columns + 1):
                if done[j]:
                    row_price[owner[j]] += best
                    column_price[j] -= best
                elif slack[j] is not None:
                    slack[j] -= best
            column = nearest
        while column:
            owner[column] = owner[back[column]]
            column = back[column]
        yield
    result = [0] * rows
    for j in range(1, columns + 1):
        if owner[j]:
            result[owner[j] - 1] = j - 1
    return result


def _rings(finder: Pathfinder, goal: int, passing, reserved) -> Dict[int, int]:
    """Places possibles autour de la tuile visée : {tuile: distance}, de proche en proche."""
    tiles, map_, radius = finder.tiles, finder.state.map, gc.ORDER_SPREAD_RADIUS
    hops = hop_distances(map_, (goal,), radius, finder.known.__contains__)
    if not tiles[goal].is_water():
        shore = hop_distances(
            map_, (goal,), radius, lambda t: t in finder.known and not tiles[t].is_water()
        )
        hops = {
            t: shore.get(t, radius + hop) for t, hop in hops.items() if not tiles[t].is_water()
        }
    taken = finder.taken(None, passing) | finder.blocked | finder.foreign - {goal} | set(reserved)
    return {t: hop for t, hop in hops.items() if t not in taken}


def _first_radius(finder: Pathfinder, units, rings: Dict[int, int]) -> int:
    """Rayon où chaque sorte d'unité a assez de places, plus un détour si la faim y menace."""
    kinds = Counter((u.land_affinity, u.water_affinity) for u in units)
    samples = {(u.land_affinity, u.water_affinity): u for u in units}
    radius = 0
    for kind, count in [*kinds.items(), (None, len(units))]:
        suited = [
            hop for t, hop in rings.items()
            if any(finder.suits(u, t) for k, u in samples.items() if kind in (None, k))
        ]
        radius = max(radius, sorted(suited)[min(count, len(suited)) - 1] if suited else 0)
    near = [t for t, hop in rings.items() if hop <= radius]
    if any(t not in finder.supplied(u) for u in units for t in near):
        radius += gc.ORDER_SUPPLY_DETOUR
    return radius


def deploying(finder: Pathfinder, units, goal: int, passing: Collection, reserved: Collection[int]):
    """Répartit des unités autour d'une tuile, en rendant la main de temps en temps.

    Args:
        passing: unités qui auront quitté leur tuile, celles du groupe comprises
        reserved: tuiles promises à d'autres
    Returns:
        ({unité: tuile}, [unités sans place]), par StopIteration.value
    """
    units = sorted(units, key=lambda u: u.id)
    rings = _rings(finder, goal, passing, reserved)
    aims = rings if finder.tiles[goal].is_water() else (goal,)
    able = [
        u for u in units if rings and any(finder.suits(u, t) and finder.connected(u, t) for t in aims)
    ]
    placed: Dict = {}
    if able:
        fields = [finder.field(u, passing) for u in able]
        radius, widest = _first_radius(finder, able, rings), max(rings.values())
        while True:
            places = sorted((t for t, hop in rings.items() if hop <= radius),
                            key=lambda t: (rings[t], t))
            for field in fields:
                yield from field.searching(places)
            placed = yield from _matching(finder, able, fields, places, rings, goal)
            if len(placed) == len(able) or radius >= widest:
                break
            radius += 2
    return placed, [u for u in units if u not in placed]


def _matching(finder, units, fields, places, rings, goal) -> Dict:
    """Donne à chaque unité une des places qu'elle peut atteindre, au mieux pour l'ensemble.

    Rend la main de temps en temps ; {unité: tuile} est StopIteration.value.
    """
    costs = []
    for unit, field in zip(units, fields):
        line, supplied = [], finder.supplied(unit)
        for tile_id in places:
            if tile_id not in field.reached or not finder.suits(unit, tile_id):
                line.append(2 * _LEFT_OUT)
                continue
            turns, _, cost, _ = field.reached[tile_id]
            hungry = tile_id != goal and tile_id not in supplied
            line.append(hungry * _HUNGRY + rings[tile_id] * _HOP + turns * turns * _TURN
                        + round(10 * cost) * _TENTH)
        costs.append(line + [_LEFT_OUT] * len(units))
    chosen = yield from _assigning(costs)
    return {
        unit: places[column] for unit, column in zip(units, chosen) if column < len(places)
    }


def deploy(*args) -> Tuple[Dict, list]:
    """Comme deploying(), d'une traite."""
    return finish(deploying(*args))


def exchange(finder: Pathfinder, units, places: Dict, goal: int, passing: Collection) -> Dict:
    """Redistribue entre des unités les places qu'elles ont déjà, {unité: tuile}, au mieux."""
    units, tiles = sorted(units, key=lambda u: u.id), sorted(set(places.values()))
    fields = [finder.field(unit, passing) for unit in units]
    for field in fields:
        field.search(tiles)
    placed = finish(_matching(finder, units, fields, tiles, dict.fromkeys(tiles, 0), goal))
    # Une unité momentanément sans chemin garde une place, la sienne si elle est encore libre
    free = [t for t in tiles if t not in placed.values()]
    for unit in units:
        if unit not in placed and free:
            placed[unit] = places[unit] if places[unit] in free else free[0]
            free.remove(placed[unit])
    return placed
