"""
Dépenses locales, communes à toutes les IA.

Chaque ville paie avec son propre inventaire : le total d'un royaume peut suffire sans
qu'aucune ville ne puisse payer seule. Ces fonctions choisissent où dépenser.
"""

from typing import List, Optional

from core.placement import hop_distances
from world.unit import Unit, UnitType


def solvent_cities(cities: list, cost: dict) -> list:
    """Villes qui peuvent payer un coût ; toutes s'il n'y en a aucune, pour choisir où épargner."""
    return [city for city in cities if city.can_pay(cost)] or list(cities)


def recruit(engine, owner: int, unit_type: UnitType, tile_id: int) -> Optional[Unit]:
    """Recrute sur la tuile voulue, sinon au plus près dans une ville qui en a les moyens."""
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
        t for city in engine.state.get_cities_by_owner(owner) if city.can_pay(cost)
        for t in sorted(city.tile_ids)
        if not tiles[t].units and not tiles[t].is_water() and engine.can_afford(owner, cost, t)
    ]
    if not free:
        return None
    distances = hop_distances(engine.state.map, [wanted])
    return min(free, key=lambda t: (distances.get(t, len(tiles)), t))
