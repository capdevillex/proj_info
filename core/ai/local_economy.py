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
from core.systems.sea_routes import has_port, sea_reach
from world.construction import Port, is_coastal
from world.unit import Unit, UnitType

# Routes entre réseaux de villes. Elles ne coûtent rien à entretenir : seul compte leur prix
LINK_MAX_ROADS = 10  # tuiles à paver au-delà desquelles un marchand fait mieux l'affaire
LINK_ROADS_PER_TURN = 4
LINK_STOCK_RESERVE = 5  # bois et pierre que le réseau qui paie garde pour bâtir
PORT_IN_ROADS = 8  # tuiles de route que vaut un port à bâtir, d'après ses matériaux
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


def link_cities(
    engine, owner: int, known: Set[int], foreign: Iterable[int], budget: float = math.inf
) -> int:
    """Avance la liaison la moins chère entre deux réseaux du royaume : une route ou des ports.

    À appeler après les bâtiments, qui rapportent davantage, et avant les entrepôts.

    Args:
        known: tuiles découvertes, les seules où tracer une route.
        foreign: tuiles que le royaume sait appartenir à un autre.
        budget: or par tour disponible, dont dépend l'entretien des ports.

    Returns:
        Le nombre de tuiles de route et de ports bâtis ce tour-ci.
    """
    networks = city_networks(engine.state, owner)
    if len(networks) < 2:
        return 0
    if not any(min(n["wood"], n["stone"]) > LINK_STOCK_RESERVE for n in networks):
        return 0
    tiles, usable, built = engine.state.map.tiles, known.difference(foreign), 0
    paving = _shortest_link(tiles, networks, usable)
    ports = _sea_link(tiles, networks, known)
    if ports and (not paving or len(ports) * PORT_IN_ROADS < len(paving)):
        return _build_ports(engine, owner, ports, budget)
    for tile_id in paving:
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


def _sea_link(tiles, networks: list, known: Set[int]) -> List[int]:
    """Côtes où bâtir un port pour relier deux réseaux par la mer, vide si c'est impossible.

    Le moins de ports à bâtir d'abord, puis la traversée la plus courte.
    """
    network_at = {
        t: i for i, network in enumerate(networks) for city in network.cities for t in city.tile_ids
    }
    best = None
    for start in sorted(network_at):
        if not is_coastal(tiles[start], tiles):
            continue
        for end, water in sea_reach(tiles, start).items():
            if start < end and network_at.get(end, network_at[start]) != network_at[start]:
                missing = [t for t in (start, end) if not has_port(tiles[t])]
                link = len(missing), len(water), missing
                if (best is None or link < best) and known.issuperset(water):
                    best = link
    return best[2] if best else []


def _build_ports(engine, owner: int, sites: List[int], budget: float) -> int:
    """Bâtit les ports d'une liaison, tous à la fois : un port seul coûte sans rien relier."""
    if budget < len(sites) * Port.UPKEEP:
        return 0
    for tile_id in sites:
        payer = engine.paying_network(tile_id, owner)
        if any(payer[name] < amount + LINK_STOCK_RESERVE for name, amount in Port.COST.items()):
            return 0
    tiles = engine.state.map.tiles
    return sum(engine.build_construction(tiles[t], "Port", owner) for t in sites)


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
