"""
Phalanges des IA : quand réunir des soldats, commun à toutes.

Une phalange prend le tour de trois soldats et ne frappe plus qu'une fois : elle ne vaut le coup
que près de l'ennemi, pour tenir une place, et s'il n'a pas surtout des archers et de
l'artillerie. Ne sont proposés que des soldats qui n'ont rien trouvé de mieux à faire ce tour-ci.
"""

from typing import Iterable, List, Set

from core.placement import hop_distances
from core.systems.combat import Combat
from core.systems.formation import SIZE, is_unlocked, plan_around, soldier_error
from world.unit import Phalanx, UnitType

FRONT_RADIUS = 5  # tuiles : un ennemi plus lointain n'atteindra pas la phalange au tour suivant
MIN_FOES = 2  # contre un éclaireur isolé, trois soldats libres de bouger valent mieux
MAX_COUNTERS = 0.5  # part des ennemis proches qui sont efficaces contre elle, au plus
MIN_HP = 0.6  # part des PV de la phalange, en dessous de laquelle mieux vaut se soigner


def headcount(units: Iterable) -> int:
    """Nombre d'unités ordinaires que représente une armée : une phalange en vaut trois."""
    return sum(unit.RANKS for unit in units)


def _worth_facing(foes: List) -> bool:
    """Ces ennemis justifient une phalange : assez nombreux, et trop peu ont l'avantage sur elle."""
    counters = headcount(
        foe for foe in foes
        if Combat.EFFECTIVENESS.get(foe.unit_type, {}).get(UnitType.PHALANX, 1.0) > 1
    )
    total = headcount(foes)
    return total >= MIN_FOES and counters <= MAX_COUNTERS * total


def form_phalanxes(engine, owner: int, soldiers: Iterable, foes: Iterable,
                   guards_only: bool = False) -> List:
    """Réunit les soldats disponibles d'un royaume là où une phalange lui servira.

    Args:
        soldiers: unités que l'IA veut bien employer ; les autres ne sont pas touchées
        foes: ennemis armés qu'elle voit
        guards_only: ne former de phalange que sur le centre d'une ville

    Returns:
        Les soldats qui ont disparu.
    """
    state = engine.state
    foes = {foe.tile_id: foe for foe in foes if not foe.is_boat}
    if not foes or not is_unlocked(state, owner):
        return []
    free = {u.id: u for u in soldiers if soldier_error(state, u, owner) is None}
    if len(free) < SIZE:
        return []
    front = hop_distances(state.map, foes, FRONT_RADIUS)
    centers: Set[int] = {c.center_tile_id for c in state.cities if c.owner == owner}
    gone = []
    # D'abord là où elle gardera une ville, puis au plus près de l'ennemi
    for pivot in sorted(free.values(), key=lambda u: (u.tile_id not in centers,
                                                      front.get(u.tile_id, FRONT_RADIUS), u.id)):
        if pivot.id not in free or pivot.tile_id not in front:
            continue
        if guards_only and pivot.tile_id not in centers:
            break
        near = hop_distances(state.map, [pivot.tile_id], FRONT_RADIUS)
        if not _worth_facing([foe for tile_id, foe in foes.items() if tile_id in near]):
            continue
        plan = plan_around(state, pivot, owner)
        if plan.error is not None or plan.hp < MIN_HP * Phalanx.BASE_HP:
            continue
        # Ni un soldat occupé ailleurs, ni la garnison d'une autre ville
        if any(u.id not in free or u.tile_id in centers for u in plan.soldiers[1:]):
            continue
        if engine.form_phalanx([pivot], owner) is not None:
            gone += plan.soldiers
            for soldier in plan.soldiers:
                del free[soldier.id]
    return gone
