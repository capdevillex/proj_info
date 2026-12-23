"""
Phalange : trois soldats d'un royaume se réunissent en une seule unité.

Un soldat (le pivot) appelle deux soldats de tuiles voisines de la sienne ; la phalange apparaît
sur sa tuile. Aucun des trois ne doit avoir agi ce tour-ci, suivre un ordre de marche ou se
trouver sur l'eau. La phalange additionne leurs PV et leur entretien, et son tour est fini. C'est
définitif : elle ne se sépare plus.

Elle encaisse et riposte bien mieux qu'un soldat, surtout contre la cavalerie et les soldats. En
échange, elle ne frappe qu'une fois, ne tient qu'une tuile, avance lentement et craint les archers
et l'artillerie (voir core/systems/combat.py).
"""

from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from world.technology import kingdom_effect
from world.unit import Phalanx, UnitType

SIZE = Phalanx.RANKS  # soldats réunis


@dataclass(frozen=True)
class FormationPlan:
    """Ce que donnerait une phalange, ou la raison pour laquelle on ne peut pas la former."""

    soldiers: Tuple = ()  # le pivot d'abord, vide en cas de refus
    error: Optional[str] = None

    @property
    def hp(self) -> float:
        return sum(soldier.hp for soldier in self.soldiers)

    @property
    def upkeep(self) -> float:
        return sum(soldier.upkeep_cost for soldier in self.soldiers)


def is_unlocked(state, owner: int) -> bool:
    """Le royaume connaît la technologie qui permet de former des phalanges."""
    return kingdom_effect(state, owner, "phalanx") > 0


def soldier_error(state, unit, owner: int) -> Optional[str]:
    """Raison pour laquelle une unité ne peut pas rejoindre une phalange, ou None."""
    if unit.owner != owner:
        return "Cette unité n'est pas à vous"
    if unit.unit_type is not UnitType.SOLDIER:
        return "Seuls des soldats forment une phalange"
    if unit.has_moved or unit.has_attacked:
        return "Un des soldats a déjà agi ce tour-ci"
    if unit.id in state.orders:
        return "Un des soldats suit un ordre de marche"
    if state.map.tiles[unit.tile_id].is_water():
        return "Une phalange ne se forme pas sur l'eau"
    return None


def _ranked(state, soldiers) -> List:
    """Soldats à appeler d'abord : ceux qui ne gardent pas une ville, puis les plus vaillants."""
    centers = {city.center_tile_id for city in state.cities}
    return sorted(soldiers, key=lambda u: (u.tile_id in centers, -u.hp, u.id))


def plan_around(state, pivot, owner: int) -> FormationPlan:
    """Phalange que formerait un soldat avec ses voisins, sur sa propre tuile."""
    if not is_unlocked(state, owner):
        return FormationPlan(error="Il faut la technologie Phalange")
    error = soldier_error(state, pivot, owner)
    if error is not None:
        return FormationPlan(error=error)
    tiles = state.map.tiles
    around = [
        unit for n in tiles[pivot.tile_id].neighbors for unit in tiles[n].units
        if unit.owner == owner and unit.unit_type is UnitType.SOLDIER
    ]
    errors = {unit: soldier_error(state, unit, owner) for unit in around}
    ready = _ranked(state, [unit for unit in around if errors[unit] is None])
    if len(ready) < SIZE - 1:
        if len(around) < SIZE - 1:
            return FormationPlan(error=f"Il faut {SIZE - 1} autres soldats sur les tuiles voisines")
        return FormationPlan(error=next(errors[unit] for unit in around if errors[unit]))
    return FormationPlan((pivot, *ready[:SIZE - 1]))


def plan_among(state, units: Sequence, owner: int, pivot=None) -> FormationPlan:
    """Phalange que formeraient exactement ces unités.

    Args:
        pivot: celle dont la tuile est souhaitée ; à défaut, la plus ancienne qui touche les autres.
    """
    if not is_unlocked(state, owner):
        return FormationPlan(error="Il faut la technologie Phalange")
    units = list(dict.fromkeys(units))
    for unit in units:
        error = soldier_error(state, unit, owner)
        if error is not None:
            return FormationPlan(error=error)
    if len(units) != SIZE:
        return FormationPlan(error=f"Choisissez exactement {SIZE} soldats")
    tiles = state.map.tiles
    for center in sorted(units, key=lambda u: (u is not pivot, u.id)):
        others = [unit for unit in units if unit is not center]
        if all(unit.tile_id in tiles[center.tile_id].neighbors for unit in others):
            return FormationPlan((center, *others))
    return FormationPlan(error="L'un des soldats doit toucher les deux autres")
