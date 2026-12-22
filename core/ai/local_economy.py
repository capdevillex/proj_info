"""
Dépenses locales, communes à toutes les IA.

L'or est commun au royaume, mais chaque réseau de villes paie avec ses propres matériaux : le
total d'un royaume peut suffire sans qu'aucun réseau ne puisse payer seul. Ces fonctions
choisissent où dépenser.
"""

import heapq
import math
from typing import Iterable, List, Optional, Set

from core.placement import hop_distances
from core.systems.movement import Movement
from core.systems.networks import city_networks
from world.construction import Road
from world.unit import Unit, UnitType

# Routes entre réseaux de villes. Elles ne coûtent rien à entretenir : seul compte leur prix
LINK_MAX_ROADS = 10  # tuiles à paver au-delà desquelles un marchand fait mieux l'affaire
LINK_ROADS_PER_TURN = 4
LINK_STOCK_RESERVE = 5  # bois et pierre que le réseau qui paie garde pour bâtir
NETWORKS_PER_MERCHANT = 3
MERCHANT_MIN_BUDGET = 3  # or par tour disponible avant d'engager un marchand


def recruit(engine, owner: int, unit_type: UnitType, tile_id: int) -> Optional[Unit]:
    """Recrute sur la tuile voulue, sinon au plus près d'une ville qui en a les moyens."""
    cost = engine.unit_cost(unit_type)
    if not engine.can_afford(owner, cost, tile_id):
        tile_id = _nearest_solvent_tile(engine, owner, cost, tile_id)
        if tile_id is None:
            return None
    return engine.buy_unit(unit_type, tile_id, owner)


def _nearest_solvent_tile(engine, owner: int, cost: dict, wanted: int) -> Optional[int]:
    """Tuile terrestre libre la plus proche de `wanted` où une unité peut être payée."""
    tiles = engine.state.map.tiles
    free: List[int] = [
        t for network in city_networks(engine.state, owner) if network.can_pay(cost)
        for city in network.cities for t in sorted(city.tile_ids)
        if not tiles[t].units and not tiles[t].is_water()
    ]
    if not free:
        return None
    distances = hop_distances(engine.state.map, [wanted])
    free.sort(key=lambda t: (distances.get(t, len(tiles)), t))
    return next((t for t in free if engine.can_afford(owner, cost, t)), None)


def upgrade_warehouses(engine, owner: int) -> None:
    """Agrandit les entrepôts des villes qui en ont les moyens.

    À appeler après les autres constructions : l'entrepôt absorbe ce qu'elles laissent.
    """
    for city in engine.state.get_cities_by_owner(owner):
        engine.upgrade_warehouse(city, owner)


def link_cities(engine, owner: int, known: Set[int], foreign: Iterable[int]) -> int:
    """Prolonge la route la plus courte qui reliera deux réseaux de villes du royaume.

    À appeler après les bâtiments, qui rapportent davantage, et avant les entrepôts.

    Args:
        known: tuiles découvertes, les seules où tracer une route.
        foreign: tuiles que le royaume sait appartenir à un autre.

    Returns:
        Le nombre de tuiles pavées ce tour-ci.
    """
    networks = city_networks(engine.state, owner)
    if len(networks) < 2:
        return 0
    if not any(min(n["wood"], n["stone"]) > LINK_STOCK_RESERVE for n in networks):
        return 0
    tiles, usable, built = engine.state.map.tiles, known.difference(foreign), 0
    for tile_id in _shortest_link(tiles, networks, usable):
        payer = engine.paying_network(tile_id, owner)
        if min(payer["wood"], payer["stone"]) <= LINK_STOCK_RESERVE:
            continue  # un autre réseau peut avancer la route de son côté
        if not engine.build_construction(tiles[tile_id], "Route", owner):
            break  # territoire d'une ville que le royaume n'a pas encore vue
        built += 1
        if built == LINK_ROADS_PER_TURN:
            break
    return built


def _shortest_link(tiles, networks: list, usable: Set[int]) -> List[int]:
    """Tuiles à paver pour relier les deux réseaux les plus proches, vide s'ils sont trop loin.

    Tous les réseaux s'étendent à la fois, une tuile déjà pavée ne coûtant rien : le plus
    court lien passe par une frontière entre les zones de deux réseaux.
    """
    def paving(tile_id):
        return 0 if Movement.has_road(tiles[tile_id]) else 1

    heap = [
        (paving(t), t, -1, i) for i, network in enumerate(networks)
        for city in network.cities for t in city.tile_ids if t in usable
    ]
    heapq.heapify(heap)
    reached = {}  # tuile -> (tuiles à paver pour l'atteindre, tuile précédente, réseau)
    links = []
    while heap:
        cost, tile_id, origin, i = heapq.heappop(heap)
        if tile_id in reached:
            continue
        reached[tile_id] = cost, origin, i
        for n in tiles[tile_id].neighbors:
            if n in reached:
                if reached[n][2] != i:
                    links.append((cost + reached[n][0], tile_id, n))
            elif n in usable and not tiles[n].is_water():
                step = cost + paving(n)
                if step <= (LINK_MAX_ROADS + 1) // 2:  # l'autre réseau fait l'autre moitié
                    heapq.heappush(heap, (step, n, tile_id, i))

    length, *ends = min(links, default=(math.inf,))
    if length > LINK_MAX_ROADS:
        return []
    path = []
    for tile_id in ends:
        while tile_id != -1:
            path.append(tile_id)
            tile_id = reached[tile_id][1]
    return [t for t in path if paving(t)]


def hire_merchant(engine, owner: int, budget: float) -> Optional[Unit]:
    """Engage un marchand par tour, jusqu'à un pour NETWORKS_PER_MERCHANT réseaux séparés.

    Args:
        budget: or par tour qui reste une fois l'entretien payé.
    """
    networks = city_networks(engine.state, owner)
    merchants = sum(
        u.owner == owner and u.unit_type == UnitType.MERCHANT for u in engine.state.units
    )
    if merchants >= len(networks) // NETWORKS_PER_MERCHANT or budget < MERCHANT_MIN_BUDGET:
        return None
    richest = max(networks, key=lambda n: n["wood"])  # l'or est commun, pas le bois
    return recruit(engine, owner, UnitType.MERCHANT, richest.cities[0].center_tile_id)
