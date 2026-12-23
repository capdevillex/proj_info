"""
Soins des unités : une ville soigne les troupes, un port répare les navires.

En fin de tour, une unité blessée récupère une part de ses PV sur le territoire d'une ville de
son royaume ou d'un allié ; un navire, sur l'eau qui touche un de leurs ports. Il faut qu'elle
n'ait pas combattu depuis la fin du tour précédent, donc une garnison attaquée à chaque tour ne
récupère rien, et que la ville ait de la nourriture en réserve. Un royaume qui n'a pas pu payer
son entretien ne soigne personne.
"""

from typing import Collection, Dict, List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.relations import are_allied
from core.systems.networks import network_of
from core.systems.sea_routes import has_port


class Healing(NamedTuple):
    """Soins prévus pour une unité en fin de tour : des PV, ou la raison de leur absence."""

    amount: float
    refusal: Optional[str] = None
    sheltered: bool = True  # elle est au bon endroit


def is_boat(unit) -> bool:
    """Indique si l'unité est un navire. Une troupe embarquée ou un avion n'en est pas un."""
    return not unit.LAND_AFFINITY and not unit.FLY


def healing_places(state, owner: int, boats: bool = False) -> Dict[int, object]:
    """Tuiles où un royaume soigne ses troupes, ou répare ses navires : {tuile: ville}."""
    tiles = state.map.tiles
    places = {}
    for city in state.cities:
        if city.owner != owner and not are_allied(state, owner, city.owner):
            continue
        for tile_id in city.tile_ids:
            if tile_id not in tiles:
                continue
            if not boats:
                places[tile_id] = city
            elif has_port(tiles[tile_id]):
                places.update((n, city) for n in tiles[tile_id].neighbors if tiles[n].is_water())
    return places


def planned_healing(state, unit, places: Optional[Dict[int, object]] = None) -> Healing:
    """Soins qu'une unité recevrait si le tour finissait maintenant.

    Args:
        places: healing_places() de son royaume, s'il est déjà connu.
    """
    missing = unit.BASE_HP - unit.hp
    if missing <= 0:
        return Healing(0)
    boat = is_boat(unit)
    if places is None:
        places = healing_places(state, unit.owner, boat)
    city = places.get(unit.tile_id)
    if city is None:
        where = "sur l'eau, contre un de vos ports" if boat else "sur les terres d'une de vos villes"
        return Healing(0, where, sheltered=False)
    if unit.has_fought:
        return Healing(0, "elle a combattu ce tour-ci")
    if network_of(state, city)["food"] <= 0:
        return Healing(0, f"{city.name} n'a plus de nourriture")
    return Healing(min(missing, unit.BASE_HP * gc.HEALING_RATIO))


def heal_units(state, unpaid: Collection[int] = ()) -> List[Tuple[object, float]]:
    """Soigne toutes les unités qui peuvent l'être : [(unité, PV rendus)].

    Args:
        unpaid: royaumes qui n'ont pas payé tout leur entretien.
    """
    healed, places = [], {}
    for unit in state.units:
        if unit.hp >= unit.BASE_HP or unit.has_fought or unit.owner in unpaid:
            continue
        key = unit.owner, is_boat(unit)
        if key not in places:
            places[key] = healing_places(state, *key)
        amount = planned_healing(state, unit, places[key]).amount
        if amount > 0:
            unit.hp += amount
            healed.append((unit, amount))
    return healed
