"""Calculs de trajets des IA sur une carte de coûts d'entrée {tuile: coût}."""

import heapq
import math
from typing import Container, Dict, Iterable, Set


def travel_costs(
    tiles, sources: Iterable[int], costs: Dict[int, float], limit: float = math.inf
) -> Dict[int, float]:
    """Coût du trajet de chaque tuile praticable vers la plus proche des sources (Dijkstra).

    Args:
        tiles: {id: tuile} de la carte.
        sources: tuiles d'arrivée ; elles peuvent être impraticables, on s'en approche alors.
        costs: coût d'entrée de chaque tuile praticable, les autres sont infranchissables.
        limit: coût au-delà duquel la recherche s'arrête.
    """
    distances = dict.fromkeys(sources, 0.0)
    heap = [(0.0, tile_id) for tile_id in sorted(distances)]
    while heap:
        distance, current = heapq.heappop(heap)
        if distance > distances[current]:
            continue
        # Le trajet se lit à rebours : venir d'un voisin coûte l'entrée sur current
        next_distance = distance + costs.get(current, 1.0)
        if next_distance > limit:
            continue
        for neighbor in tiles[current].neighbors:
            if neighbor in costs and next_distance < distances.get(neighbor, math.inf):
                distances[neighbor] = next_distance
                heapq.heappush(heap, (next_distance, neighbor))
    return distances


def tiles_within(
    tiles, start: int, costs: Dict[int, float], movement: float, blocked: Container[int]
) -> Set[int]:
    """Tuiles que l'on peut atteindre depuis start avec un nombre de points de mouvement.

    Args:
        costs: coût d'entrée de chaque tuile praticable.
        blocked: tuiles infranchissables, en plus de celles absentes de costs.
    """
    spent = {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        cost, current = heapq.heappop(heap)
        if cost > spent[current]:
            continue
        for neighbor in tiles[current].neighbors:
            if neighbor not in costs or neighbor in blocked:
                continue
            total = cost + costs[neighbor]
            if total <= movement and total < spent.get(neighbor, math.inf):
                spent[neighbor] = total
                heapq.heappush(heap, (total, neighbor))
    del spent[start]
    return set(spent)


def turns_to_reach(
    tiles, targets: Iterable[int], costs: Dict[int, float], movement: float, max_turns: int
) -> Dict[int, int]:
    """Nombre de tours de marche de chaque tuile vers la plus proche des cibles.

    Un déplacement ne s'interrompt pas entre deux tuiles : chaque tour repart, avec tous
    ses points de mouvement, d'une tuile où finissait le précédent.

    Args:
        movement: points de mouvement par tour.
        max_turns: horizon ; les tuiles plus lointaines sont absentes du résultat.
    """
    turns = {tile_id: 0 for tile_id in targets}
    reached = list(turns)
    for turn in range(1, max_turns + 1):
        # Une tuile entourée de tuiles déjà atteintes ne mène à rien de nouveau
        edge = [t for t in reached if not turns.keys() >= tiles[t].neighbors]
        reached = [t for t in travel_costs(tiles, edge, costs, movement) if t not in turns]
        turns.update(dict.fromkeys(reached, turn))
    return turns
