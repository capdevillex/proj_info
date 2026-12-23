"""
Soins des unités : une ville soigne les troupes, un port répare les navires.

En fin de tour, une unité blessée récupère une part de ses PV sur le territoire d'une ville de
son royaume ou d'un allié ; un navire, sur l'eau qui touche un de leurs ports. Il faut qu'elle
n'ait pas combattu depuis la fin du tour précédent, donc une garnison attaquée à chaque tour ne
récupère rien, et que la ville ait de la nourriture en réserve. Un royaume qui n'a pas pu payer
son entretien ne soigne personne.

Avec la technologie Médecine, ses troupes se soignent aussi à terre partout où elles sont
ravitaillées, aux mêmes conditions, avec la nourriture de la ville qui les ravitaille.
"""

from typing import Collection, Dict, List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.relations import are_allied
from core.systems.logistics import Logistics
from core.systems.networks import network_of
from core.systems.sea_routes import has_port
from world.technology import kingdom_effect


class Healing(NamedTuple):
    """Soins prévus pour une unité en fin de tour : des PV, ou la raison de leur absence."""

    amount: float
    refusal: Optional[str] = None
    sheltered: bool = True  # elle est au bon endroit


def has_field_healing(state, owner: int) -> bool:
    """Le royaume soigne ses troupes partout où elles sont ravitaillées."""
    return kingdom_effect(state, owner, "field_healing") > 0


def healing_places(state, owner: int, boats: bool = False) -> Dict[int, object]:
    """Tuiles où un royaume soigne ses troupes, ou répare ses navires : {tuile: ville}."""
    tiles = state.map.tiles
    places = {}
    if not boats and has_field_healing(state, owner):
        places = {t: city for t, city in Logistics.supplying_cities(state, owner).items()
                  if not tiles[t].is_water()}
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


def planned_healing(
    state, unit, places: Optional[Dict[int, object]] = None, tile_id: Optional[int] = None
) -> Healing:
    """Soins qu'une unité recevrait si le tour finissait maintenant.

    Args:
        places: healing_places() de son royaume, s'il est déjà connu.
        tile_id: où elle sera alors, si un ordre de marche l'éloigne d'ici.
    """
    missing = unit.BASE_HP - unit.hp
    if missing <= 0:
        return Healing(0)
    boat = unit.is_boat
    if places is None:
        places = healing_places(state, unit.owner, boat)
    city = places.get(unit.tile_id if tile_id is None else tile_id)
    if city is None:
        if boat:
            where = "sur l'eau, contre un de vos ports"
        elif has_field_healing(state, unit.owner):
            where = "à terre, là où vos villes la ravitaillent"
        else:
            where = "sur les terres d'une de vos villes"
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
        key = unit.owner, unit.is_boat
        if key not in places:
            places[key] = healing_places(state, *key)
        amount = planned_healing(state, unit, places[key]).amount
        roster = getattr(state, "roster", None)  # un général médecin soigne mieux
        if amount > 0 and roster:
            extra = unit.BASE_HP * roster.unit_bonus(unit, "healing")
            amount = min(unit.BASE_HP - unit.hp, amount + extra)
        if amount > 0:
            unit.hp += amount
            healed.append((unit, amount))
    return healed
