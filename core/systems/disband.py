"""
Démobilisation : un royaume renvoie des unités dont il ne veut plus payer l'entretien.

L'unité quitte le jeu à l'instant. Là où le royaume pourrait la recruter, il récupère une part de
ses matériaux, réduite si elle est blessée ; l'or est toujours perdu. Recruter pour démobiliser
coûte donc à chaque fois. Une unité qui a agi ce tour-ci ou qui touche un ennemi ne peut pas être
renvoyée : ni raid gratuit, ni matériaux sauvés d'une garnison assiégée.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from config import GameConfig as gc
from core.relations import are_hostile
from world.unit import UnitType


def disband_error(state, unit, owner: int) -> Optional[str]:
    """Raison pour laquelle un royaume ne peut pas renvoyer une unité, None s'il le peut."""
    if unit.owner != owner:
        return "Cette unité n'est pas à vous"
    if unit.has_moved or unit.has_attacked:
        return "Elle a déjà agi ce tour-ci"
    tiles = state.map.tiles
    if any(
        other.BASE_ATTACK > 0 and are_hostile(state, owner, other.owner)
        for n in tiles[unit.tile_id].neighbors for other in tiles[n].units
    ):
        return "Un ennemi est à son contact"
    return None


@dataclass
class DisbandPlan:
    """Ce que donnerait le renvoi d'une liste d'unités."""

    units: List = field(default_factory=list)  # celles qui partiront
    refused: Dict[object, str] = field(default_factory=dict)  # unité -> raison
    upkeep: float = 0  # or économisé par tour
    materials: Dict[str, int] = field(default_factory=dict)  # récupérés, tous réseaux confondus


def disband_plan(engine, units, owner: int) -> DisbandPlan:
    """Prévoit une démobilisation, sans rien changer."""
    plan, state = DisbandPlan(), engine.state
    colons = sum(u.owner == owner and u.unit_type is UnitType.COLON for u in state.units)
    for unit in dict.fromkeys(units):
        error = disband_error(state, unit, owner)
        if unit.unit_type is UnitType.COLON and error is None:
            if colons == 1 and not state.get_cities_by_owner(owner):
                error = "Sans ville, votre royaume disparaîtrait avec son dernier colon"
            else:
                colons -= 1
        if error is not None:
            plan.refused[unit] = error
            continue
        plan.units.append(unit)
        plan.upkeep += unit.upkeep_cost
        for resource, amount in materials_back(engine, unit).items():
            plan.materials[resource] = plan.materials.get(resource, 0) + amount
    return plan


def materials_back(engine, unit) -> Dict[str, int]:
    """Matériaux que rend une unité : rien hors des tuiles où son royaume peut recruter."""
    if not engine.can_recruit_at(unit.tile_id, unit.owner):
        return {}
    share = gc.DISBAND_MATERIAL_SHARE * max(0.0, unit.hp) / unit.BASE_HP
    back = {
        resource: int(amount * share)
        for resource, amount in engine.unit_cost(unit.unit_type).items() if resource != "gold"
    }
    return {resource: amount for resource, amount in back.items() if amount}
