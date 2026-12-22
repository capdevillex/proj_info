"""
Placement initial des royaumes et des cités-états sur la carte.

Fonctions pures de lecture : elles choisissent des tuiles, c'est le moteur qui y
place les unités et les villes.
"""

from collections import deque
from typing import Callable, Dict, Iterable, List, Optional, Set

from config import GameConfig as gc


def hop_distances(
    map_,
    sources: Iterable[int],
    limit: Optional[int] = None,
    passable: Optional[Callable[[int], bool]] = None,
) -> Dict[int, int]:
    """Distance en nombre de tuiles depuis la source la plus proche (BFS multi-sources).

    Args:
        map_: la carte.
        sources: ids des tuiles de départ (distance 0).
        limit: distance maximale explorée, illimitée par défaut.
        passable: filtre sur l'id des tuiles traversables, toutes par défaut.

    Returns:
        {tile_id: distance} pour les tuiles atteintes.
    """
    distances = {tile_id: 0 for tile_id in sources}
    queue = deque(distances)
    while queue:
        current = queue.popleft()
        next_distance = distances[current] + 1
        if limit is not None and next_distance > limit:
            continue
        for neighbor in map_.tiles[current].neighbors:
            if neighbor not in distances and (passable is None or passable(neighbor)):
                distances[neighbor] = next_distance
                queue.append(neighbor)
    return distances


def land_masses(map_) -> List[Set[int]]:
    """Composantes connexes de tuiles terrestres, de la plus grande à la plus petite."""

    def is_land(tile_id):
        return not map_.tiles[tile_id].is_water()

    masses, seen = [], set()
    for tile_id in map_.tiles:
        if tile_id not in seen and is_land(tile_id):
            mass = set(hop_distances(map_, [tile_id], passable=is_land))
            seen |= mass
            masses.append(mass)
    return sorted(masses, key=len, reverse=True)


def viable_start_tiles(map_) -> List[int]:
    """Tuiles où un royaume peut démarrer : sur une grande masse terrestre, entourées de terre.

    Si la carte n'en a aucune, se rabat sur la plus grande masse terrestre, puis sur
    n'importe quelle tuile.
    """
    masses = land_masses(map_)
    if not masses:
        return list(map_.tiles)

    viable = []
    for mass in masses:
        if len(mass) < gc.START_MIN_LANDMASS:
            break
        for tile_id in mass:
            around = hop_distances(map_, [tile_id], limit=gc.START_LAND_RADIUS, passable=mass.__contains__)
            if len(around) >= gc.START_MIN_LAND_AROUND:
                viable.append(tile_id)
    return viable or list(masses[0])
