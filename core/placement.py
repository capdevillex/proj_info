"""
Placement initial des royaumes et des cités-états sur la carte.

Fonctions pures de lecture : elles choisissent des tuiles, c'est le moteur qui y
place les unités et les villes.
"""

from collections import deque
from typing import Callable, Dict, Iterable, List, Optional, Set

from config import GameConfig as gc
from world.resources import Resource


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


def hops_by_land(map_, sources: Iterable[int], limit: Optional[int] = None) -> Dict[int, int]:
    """Comme hop_distances, sans jamais traverser l'eau : c'est la distance entre deux villes."""
    return hop_distances(map_, sources, limit, lambda t: not map_.tiles[t].is_water())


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


def resource_level(tile) -> int:
    """Niveau (0 à 3) de la ressource d'une tuile."""
    return 0 if tile.resource == Resource.NONE else int(tile.resource.name[-1])


def pick_city_state_tile(map_, candidates: Iterable[int], occupied: Iterable[int]) -> Optional[int]:
    """Choisit l'emplacement d'une cité-état, loin des tuiles déjà occupées.

    Au-delà de CITY_STATE_MIN_DISTANCE tuiles, l'éloignement ne compte plus et c'est
    la richesse des alentours qui départage les emplacements.
    """
    distances = hop_distances(map_, occupied)

    def score(tile_id):
        tile = map_.tiles[tile_id]
        wealth = resource_level(tile) + sum(resource_level(map_.tiles[n]) for n in tile.neighbors)
        far = min(distances.get(tile_id, gc.CITY_STATE_MIN_DISTANCE), gc.CITY_STATE_MIN_DISTANCE)
        return far, wealth, -tile_id

    free = [t for t in candidates if distances.get(t) != 0]
    return max(free, key=score, default=None)
