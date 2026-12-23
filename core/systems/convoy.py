"""
Horaire d'une marche : où chaque unité finit chacun de ses tours, sans que deux se gênent.

Un trajet seul (core/systems/routes.py) ignore les autres unités en marche. À plusieurs, elles se
disputent les mêmes haltes : l'horaire réserve à chacune une tuile par tour, et la fait patienter
ou s'écarter quand la place est prise. Il est donc à la fois ce que l'on annonce au joueur et ce
que l'on joue : sans imprévu, la durée annoncée est la durée réelle.

Le temps se compte en fins de tour : 0 est la situation présente, 1 la fin du tour en cours.

Les unités sont placées l'une après l'autre, la plus longue marche d'abord : les autres, qui ont de
la marge, s'arrangent autour. Pour chacune, on remonte de sa destination vers son départ, en ne
passant que par des tuiles qu'elle a pu atteindre à temps ; le premier essai est presque toujours
le bon. Celle que les précédentes ont enfermée passe en tête, et tout recommence.

L'ordre de placement change la durée totale : on le retouche quelques fois en faisant passer
d'abord la dernière arrivée, et l'on garde le meilleur horaire.
"""

from typing import Collection, Dict, List, NamedTuple, Optional, Tuple

from core.systems.routes import Pathfinder

Legs = Tuple[Tuple[int, ...], ...]

_FOREVER = 10**6
_YIELD_EVERY = 40  # tuiles examinées entre deux pauses
_TRIES = 8  # ordres de placement essayés


class Timetable:
    """Tuile de chaque unité à la fin de chaque tour ; elle ne quitte plus la dernière."""

    def __init__(self):
        self._stays: Dict[object, List[int]] = {}  # unité -> tuiles, par tour
        self._holders: Dict[Tuple[int, int], object] = {}  # (tuile, tour) -> unité de passage
        self._settled: Dict[int, tuple] = {}  # tuile -> (unité, tour où elle s'y installe)
        self._last_use: Dict[int, int] = {}  # tuile -> dernier tour réservé

    def add(self, unit, stays: List[int]) -> None:
        self._stays[unit] = stays
        for turn, tile_id in enumerate(stays):
            self._holders[tile_id, turn] = unit
            self._last_use[tile_id] = max(turn, self._last_use.get(tile_id, 0))
        self._settled[stays[-1]] = unit, len(stays) - 1
        self._last_use[stays[-1]] = _FOREVER

    def holder(self, tile_id: int, turn: int):
        """Unité qui finit ce tour ici, None si la tuile est libre."""
        unit = self._holders.get((tile_id, turn))
        if unit is None and tile_id in self._settled:
            settled, since = self._settled[tile_id]
            if since <= turn:
                return settled
        return unit

    def free_from(self, tile_id: int) -> int:
        """Premier tour à partir duquel plus personne ne s'arrête ici."""
        return self._last_use.get(tile_id, -1) + 1

    def closes_a_ring(self, start: int, end: int, turn: int) -> bool:
        """Chacun attendrait que le suivant libère sa tuile, et le dernier attendrait cette unité."""
        tile_id = end
        while (unit := self.holder(tile_id, turn - 1)) is not None:
            stays = self._stays[unit]
            tile_id = stays[min(turn, len(stays) - 1)]
            if tile_id == start:
                return True
            if tile_id == end:
                return False
        return False


class March(NamedTuple):
    """Unité à placer dans l'horaire."""

    unit: object
    target: int
    late: bool = False  # elle a déjà agi : son premier tour se passe sur place


def scheduling(finder: Pathfinder, marches: List[March], passing: Collection, table_of,
               closed: Collection[int] = (), tries: int = _TRIES):
    """Établit l'horaire d'un groupe, en rendant la main de temps en temps.

    Args:
        passing: unités en marche, celles du groupe comprises
        table_of: donne un nouvel horaire où figurent déjà les autres unités en marche
        closed: tuiles qui ne se libéreront pas avant la fin de ce tour
        tries: ordres de placement à essayer
    Returns:
        {unité: une étape par tour}, par StopIteration.value. Une étape d'une seule tuile est une
        attente. Les unités qui n'ont pas trouvé de chemin n'y figurent pas.
    """
    fields = {}
    for march in marches:
        fields[march.unit] = field = finder.field(march.unit, passing)
        yield from field.searching((march.target,))
    lost = [m for m in marches if m.target not in fields[m.unit].reached]
    marches = sorted(
        (m for m in marches if m not in lost),
        key=lambda m: (-fields[m.unit].reached[m.target][0], -fields[m.unit].reached[m.target][2],
                       m.unit.id),
    )
    # Aucune ne peut arriver avant le tour où elle arriverait seule
    soonest = max(
        (fields[m.unit].reached[m.target][0] + (m.late and m.target != m.unit.tile_id)
         for m in marches), default=0,
    )
    best, result = None, {}
    for _ in range(tries):
        found, marches = yield from _placing_all(marches, lost, fields, table_of, closed)
        if not found:
            break
        turns = sorted((len(stays) - 1 for stays in found.values()), reverse=True)
        if best is None or (-len(found), turns) < best:
            best, result = (-len(found), turns), found
        last = max(marches, key=lambda m: (len(found[m.unit]), m.unit.id))
        if last is marches[0] or turns[0] <= soonest:
            break
        marches = [last, *(m for m in marches if m is not last)]
    return {
        unit: tuple(fields[unit].leg(a, b) for a, b in zip(stays, stays[1:]))
        for unit, stays in result.items()
    }


def _placing_all(marches: List[March], lost: List[March], fields: Dict, table_of, closed):
    """Place les unités dans cet ordre, retouché si l'une d'elles est enfermée.

    Returns:
        ({unité: tuile à chaque fin de tour}, ordre suivi), par StopIteration.value
    """
    marches, lost, promoted = list(marches), list(lost), set()
    while True:
        table, found = table_of(), {}
        for march in lost:
            table.add(march.unit, [march.unit.tile_id])
        for march in marches:
            stays = yield from _placing(march, fields[march.unit], table, closed, len(marches))
            if stays is None:
                break
            table.add(march.unit, stays)
            found[march.unit] = stays
        else:
            return found, marches
        marches.remove(march)
        if march in promoted:  # même servie la première, elle ne passe pas
            lost.append(march)
        else:
            promoted.add(march)
            marches.insert(0, march)


def _placing(march: March, field, table: Timetable, closed: Collection[int], slack: int):
    """Tuile de l'unité à chaque fin de tour, None si elle ne passe pas."""
    unit, target, late = march
    start = unit.tile_id
    soonest = field.reached[target][0] + (late and target != start)
    dead = set()  # (tuile, tour) où elle ne peut pas être
    count = 0

    def may_be(tile_id: int, turn: int) -> bool:
        if turn == 0 or (late and turn == 1):
            return tile_id == start and (turn == 0 or table.holder(tile_id, turn) is None)
        return (
            field.reached[tile_id][0] + (late and tile_id != start) <= turn
            and table.holder(tile_id, turn) is None
            and not (turn == 1 and tile_id != start and tile_id in closed)
        )

    first = max(soonest, table.free_from(target))
    for arrival in range(first, first + slack + 1):
        if not may_be(target, arrival):
            continue
        stays, choices = [target], [iter(field.before(target))]
        while len(stays) <= arrival:
            turn, here = arrival - len(stays), stays[-1]  # où était-elle à la fin de ce tour ?
            for tile_id in choices[-1]:
                count += 1
                if ((tile_id, turn) not in dead and may_be(tile_id, turn)
                        and (tile_id == here or not table.closes_a_ring(tile_id, here, turn + 1))):
                    stays.append(tile_id)
                    choices.append(iter(field.before(tile_id)))
                    break
            else:
                dead.add((here, turn + 1))
                stays.pop()
                choices.pop()
                if not stays:
                    break
            if count >= _YIELD_EVERY:
                count = 0
                yield
        if stays:
            return stays[::-1]
    return None
