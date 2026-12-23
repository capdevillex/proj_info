"""
Attaque de groupe : plusieurs unités frappent l'une après l'autre l'ennemi d'une même tuile.

Seules frappent les unités à portée qui n'ont pas encore attaqué : aucune ne se déplace. La cible est
celle du moteur, la première unité de la tuile, et l'on s'arrête dès qu'elle tombe : les autres
gardent leur attaque.

Ordre, recalculé après chaque coup :
1. d'abord celles qui ne subiront pas de riposte : tireuses hors de portée, ou coup qui achève ;
2. puis celles que la riposte entame le moins, en proportion de leurs points de vie ;
3. en dernier, celles qu'elle tuerait. La prévision le dit, et le joueur confirme.

La prévision (forecast) et l'attaque (strike) suivent le même calcul, celui de Combat. Une unité que
la riposte tuerait sans que la prévision l'ait annoncé ne frappe pas.
"""

from copy import copy
from typing import Dict, List, NamedTuple, Optional, Tuple

from core.placement import hop_distances
from core.systems.combat import Combat


class Blow(NamedTuple):
    """Coup prévu."""

    attacker: object
    damage: float
    counter: float  # dégâts de la riposte


class Assault(NamedTuple):
    """Issue prévue d'une attaque de groupe."""

    defender: object
    blows: Tuple[Blow, ...]  # dans l'ordre où ils seront portés
    remaining: float  # points de vie qui resteraient à la cible, 0 si elle tombe
    spared: tuple = ()  # à portée, mais la cible serait déjà tombée
    far: tuple = ()  # hors de portée
    spent: tuple = ()  # ont déjà attaqué
    unarmed: tuple = ()

    @property
    def losses(self) -> list:
        """Unités que la riposte tuerait."""
        return [blow.attacker for blow in self.blows if blow.counter >= blow.attacker.hp]


def _next_blow(state, waiting, defender) -> Blow:
    """Meilleur coup suivant contre cette cible, voir l'ordre en tête du module."""

    def rank(blow: Blow) -> tuple:
        share = blow.counter / blow.attacker.hp
        return share >= 1, share, blow.damage < defender.hp, -blow.damage, blow.attacker.id

    blows = []
    for unit in waiting:
        preview = Combat.preview_damage(state, unit, defender)
        blows.append(Blow(unit, preview["damage"], preview["counter_damage"]))
    return min(blows, key=rank)


def forecast(state, units, tile_id: int) -> Optional[Assault]:
    """Ce que donnerait l'attaque de cette tuile par ces unités, sans effet de bord.

    Ne vérifie ni la guerre, ni ce que voit le joueur. None si la tuile est vide.
    """
    if not state.map.tiles[tile_id].units:
        return None
    sorts: Dict[str, List] = {"ready": [], "far": [], "spent": [], "unarmed": []}
    longest = max((unit.ATTACK_RANGE for unit in units), default=0)
    hops = hop_distances(state.map, (tile_id,), longest)
    for unit in sorted(units, key=lambda u: u.id):
        if not unit.BASE_ATTACK:
            sort = "unarmed"
        elif not unit.unit_can_attack():
            sort = "spent"
        else:
            sort = "ready" if hops.get(unit.tile_id, longest + 1) <= unit.ATTACK_RANGE else "far"
        sorts[sort].append(unit)

    waiting, blows = sorts.pop("ready"), []
    defender = state.map.tiles[tile_id].units[0]
    target = copy(defender)  # s'affaiblit à chaque coup, sans toucher à la partie
    while waiting and target.hp > 0:
        blow = _next_blow(state, waiting, target)
        blows.append(blow)
        waiting.remove(blow.attacker)
        target.hp -= blow.damage
    return Assault(defender, tuple(blows), max(0, target.hp), tuple(waiting),
                   **{sort: tuple(found) for sort, found in sorts.items()})


def strike(engine, units, tile_id: int):
    """Porte les coups l'un après l'autre. Générateur : rend (unité, tuile, résultat du moteur).

    S'arrête quand la cible tombe, ou si le joueur ne la voit plus.
    """
    state = engine.state
    plan = forecast(state, units, tile_id)
    if plan is None:
        return
    waiting, accepted = [blow.attacker for blow in plan.blows], plan.losses
    waiting += plan.spared
    defender, tile = plan.defender, state.map.tiles[tile_id]
    while waiting and tile.units and tile.units[0] is defender:
        if state.use_fow and not state.visibility >> tile_id & 1:
            return
        blow = _next_blow(state, waiting, defender)
        waiting.remove(blow.attacker)
        if blow.counter >= blow.attacker.hp and blow.attacker not in accepted:
            continue
        origin = blow.attacker.tile_id
        result = engine.attack_unit(blow.attacker, tile_id)
        if not result["success"]:
            return
        yield blow.attacker, origin, result
