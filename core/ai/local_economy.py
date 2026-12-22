"""
Dépenses locales, communes à toutes les IA.

L'or est commun au royaume, mais chaque réseau de villes paie avec ses propres matériaux : le
total d'un royaume peut suffire sans qu'aucun réseau ne puisse payer seul. Ces fonctions
choisissent où dépenser.
"""

from typing import List, Optional

from core.systems.networks import city_networks
from core.placement import hop_distances
from world.unit import Unit, UnitType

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
        if not tiles[t].units and not tiles[t].is_water() and engine.can_afford(owner, cost, t)
    ]
    if not free:
        return None
    distances = hop_distances(engine.state.map, [wanted])
    return min(free, key=lambda t: (distances.get(t, len(tiles)), t))


def upgrade_warehouses(engine, owner: int) -> None:
    """Agrandit les entrepôts des villes qui en ont les moyens.

    À appeler après les autres constructions : l'entrepôt absorbe ce qu'elles laissent.
    """
    for city in engine.state.get_cities_by_owner(owner):
        engine.upgrade_warehouse(city, owner)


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
