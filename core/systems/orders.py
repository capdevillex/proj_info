"""
Ordres de marche : une unité ou un groupe rejoint une destination en plusieurs tours.

Déroulement :
- Donné, l'ordre fait avancer l'unité tout de suite, si elle le peut encore.
- Ensuite elle avance à la FIN de chaque tour de son joueur. Le joueur garde ainsi
  la main tout son tour : il voit ce qui a changé, et peut encore déplacer l'unité, la faire attaquer
  ou annuler. Avancer dès le début lui prendrait ce choix. Avec plusieurs joueurs humains, rien ne
  bouge ni ne s'affiche au tour d'un autre.
- Déplacer l'unité à la main, l'envoyer au combat ou lui donner un autre ordre remplace l'ordre.

Prudence :
- Une unité en marche n'attaque pas et ne déclare pas de guerre. Elle n'occupe une ville que si
  c'est sa destination.
- Elle fait halte, et le joueur est prévenu une fois, si un ennemi armé apparaît près d'elle, si elle
  est attaquée, si une nouvelle guerre menace son trajet ou si une présence cachée l'a arrêtée.
  Elle repart quand le joueur le demande (resume). Un ennemi déjà signalé ne l'arrête plus.
- Chemin coupé, elle attend et repart d'elle-même dès qu'il rouvre. Le joueur est prévenu une fois.
- Une place perdue en route est remplacée par une autre près de la même destination.

Un groupe est l'ensemble des ordres d'un royaume qui ont la même destination. Il suit un horaire
commun (core/systems/convoy.py), établi avec l'ordre et joué tel quel. Il est refait dès que le
royaume apprend quelque chose qui le change : passage barré, terre découverte, route, technologie.
Les ordres sont dans GameState.orders, {identifiant d'unité: MarchOrder}, et sauvegardés avec lui.
"""

from dataclasses import dataclass, field
from typing import Dict, List, NamedTuple, Optional, Set

from config import GameConfig as gc
from core.placement import hop_distances
from core.relations import are_hostile
from core.systems.control_zone import ControlZone
from core.systems.convoy import Legs, March, Timetable, scheduling
from core.systems.deployment import deploying, finish
from core.systems.routes import Pathfinder, Route

# Raisons d'une halte, complétées par « : » et les unités concernées
FOE, ATTACKED, WAR, HIDDEN = "foe", "attacked", "war", "hidden"
HALTS = {
    FOE: "ennemi en vue",
    ATTACKED: "attaque subie",
    WAR: "la guerre menace le trajet",
    HIDDEN: "une présence jusque-là cachée barre le passage",
}
CUT = "chemin coupé"


@dataclass
class MarchOrder:
    """Ordre d'une unité."""

    goal: int  # tuile que le joueur a désignée
    target: int  # place de cette unité, sur cette tuile ou autour
    legs: Legs = ()  # une étape par tour restant ; vide tant qu'aucun chemin n'est trouvé
    moved_on: int = -1  # dernier tour de jeu où une étape a été jouée
    outlook: int = 0  # ce que le royaume savait en établissant l'horaire, voir Pathfinder.outlook
    halt: str = ""  # raison d'une halte, qui dure jusqu'à resume() ; vide en marche
    told: bool = True  # le joueur connaît cette halte
    cut: bool = False  # aucun chemin pour l'instant
    stuck: int = 0  # tours de suite sans avancer, gênée par les siennes
    foes: Set[int] = field(default_factory=set)  # unités ennemies déjà signalées
    wars: Set[int] = field(default_factory=set)  # royaumes déjà en guerre

    def serialize(self) -> dict:
        """Forme compatible avec le JSON."""
        return {**vars(self), "foes": sorted(self.foes), "wars": sorted(self.wars)}

    @classmethod
    def deserialize(cls, data: dict) -> "MarchOrder":
        legs = tuple(map(tuple, data.get("legs", ())))
        return cls(**{**data, "legs": legs, "foes": set(data["foes"]), "wars": set(data["wars"])})


def next_stop(state, unit) -> int:
    """Tuile où l'unité sera à la fin du tour, si son ordre se déroule comme prévu."""
    order = state.orders.get(unit.id)
    if (order is None or order.halt or not order.legs or order.moved_on == state.turn
            or not unit.can_move()):
        return unit.tile_id
    return order.legs[0][-1]


class Plan(NamedTuple):
    """Ce que donnerait un ordre."""

    goal: int
    routes: Dict  # unité -> Route
    left_out: List  # unités qui ne peuvent pas y aller
    error: str = ""  # raison d'un refus ; rien ne bouge alors
    turns: int = 0  # jusqu'à l'arrivée de la dernière unité, ce tour-ci compris


class Orders:
    """Donne et fait suivre les ordres de marche d'une partie."""

    def __init__(self, engine):
        self.engine = engine

    @property
    def state(self):
        return self.engine.state

    # ---------- Lecture ----------

    def get(self, unit) -> Optional[MarchOrder]:
        """Ordre d'une unité, None si elle n'en suit pas."""
        return self.state.orders.get(unit.id)

    def is_marching(self, unit) -> bool:
        """L'unité avancera d'elle-même à la fin du tour, ou attend que son chemin rouvre."""
        order = self.get(unit)
        return order is not None and not order.halt

    def followers(self, owner: int) -> list:
        """Unités d'un royaume qui ont un ordre, en halte ou non."""
        if not self.state.orders:
            return []
        return [u for u in self.state.units if u.owner == owner and self.get(u) is not None]

    def _marching(self, owner: int) -> list:
        return [u for u in self.followers(owner) if self.is_marching(u)]

    def route(self, unit) -> Optional[Route]:
        """Trajet qui reste à une unité, attentes comprises ; None sans ordre ou sans chemin."""
        order = self.get(unit)
        return Route(order.legs) if order is not None and order.legs else None

    def turns_left(self, unit) -> int:
        """Tours jusqu'à l'arrivée, celui-ci compris."""
        order = self.get(unit)
        return len(order.legs) + (order.moved_on == self.state.turn) if order and order.legs else 0

    def halted(self, owner: int) -> list:
        """Unités d'un royaume qui attendent qu'on les relance."""
        return [unit for unit in self.followers(owner) if self.get(unit).halt]

    # ---------- Préparation ----------

    def refusal(self, units, goal: int, finder: Pathfinder) -> str:
        """Raison évidente de refuser une destination, vide si l'on peut chercher un chemin."""
        alone = len(units) == 1
        if any(unit.owner != self.state.current_player for unit in units):
            return "Seules vos unités suivent vos ordres"
        if goal not in finder.known:
            return "Terre inconnue : aucun chemin sûr"
        if goal in finder.blocked:
            return ("Cible hors de portée : approchez, puis attaquez" if alone else
                    "Un ennemi tient cette tuile")
        if goal in finder.zone.closed:
            return "On ne s'arrête pas au centre d'une ville étrangère sans guerre"
        if alone and not finder.suits(units[0], goal):
            return ("Cette unité ne va pas sur l'eau" if finder.tiles[goal].is_water()
                    else "Cette unité ne va pas à terre")
        if alone and goal in finder.taken(units[0], self._marching(finder.owner)):
            return "Cette tuile est occupée"
        if alone and any(order.target == goal and unit_id != units[0].id
                         for unit_id, order in self.state.orders.items()):
            return "Cette tuile est promise à une autre unité en marche"
        return ""

    def planning(self, units, goal: int, finder: Pathfinder):
        """Prépare un ordre en rendant la main de temps en temps ; le Plan est StopIteration.value.

        Une unité seule va exactement où on l'envoie, un groupe se répartit autour.
        """
        error = self.refusal(units, goal, finder)
        if error:
            return Plan(goal, {}, list(units), error)
        marching, going, legs, left_out = self._marching(units[0].owner), list(units), {}, []
        while going:
            targets = {units[0]: goal}
            if len(units) > 1:
                mine = {unit.id for unit in going}
                others = [o.target for uid, o in self.state.orders.items() if uid not in mine]
                targets, _ = yield from deploying(finder, going, goal, {*going, *marching}, others)
            legs = yield from self._scheduling(targets, finder, {*going, *marching})
            staying = [unit for unit in going if unit not in legs]
            if not staying:
                break
            left_out += staying  # ils ne bougeront pas : les autres devront les contourner
            going = [unit for unit in going if unit in legs]
        if not legs:
            return Plan(goal, {}, left_out, "Aucun chemin connu jusqu'ici")
        routes = {unit: Route(legs[unit]) for unit in legs}
        return Plan(goal, routes, left_out, turns=max(route.turns for route in routes.values()))

    def _scheduling(self, targets: Dict, finder: Pathfinder, passing, **options):
        """Horaire de ces unités vers leurs places, entre celles qui sont déjà en marche."""
        state = self.state
        owner = finder.owner
        others = [u for u in self._marching(owner) if u not in targets]

        def table_of() -> Timetable:
            table = Timetable()
            for unit in others:
                order = self.get(unit)
                pause = [unit.tile_id] * (order.moved_on == state.turn)
                table.add(unit, [unit.tile_id, *pause, *(leg[-1] for leg in order.legs)])
            return table

        # Les autres ne partiront qu'à la fin du tour
        closed = {u.tile_id for u in others if self.get(u).moved_on != state.turn}
        marches = [
            March(unit, target, not unit.can_move() or self._has_moved_on(unit))
            for unit, target in targets.items()
        ]
        return (yield from scheduling(finder, marches, passing, table_of, closed, **options))

    def _has_moved_on(self, unit) -> bool:
        order = self.get(unit)
        return order is not None and order.moved_on == self.state.turn

    def plan(self, units, goal: int, finder: Optional[Pathfinder] = None) -> Plan:
        """Comme planning(), d'une traite."""
        return finish(self.planning(units, goal, finder or Pathfinder(self.state, units[0].owner)))

    # ---------- Ordres du joueur ----------

    def give(self, units, goal: int, plan: Optional[Plan] = None) -> Plan:
        """Envoie des unités vers une tuile et les fait avancer aussitôt.

        Args:
            plan: résultat de plan() pour ces unités, si la partie n'a pas changé depuis
        Returns:
            Le plan suivi. Les unités de `left_out` gardent leur ordre précédent.
        """
        finder = Pathfinder(self.state, units[0].owner)
        plan = plan or self.plan(units, goal, finder)
        foes, wars = self._foes_in_sight(units[0].owner), self._enemies(units[0].owner)
        for unit, route in plan.routes.items():
            self.forget(unit)
            if route.turns:
                self.state.orders[unit.id] = MarchOrder(
                    goal, route.legs[-1][-1], route.legs, outlook=finder.outlook(unit),
                    foes={foe.id for foe in foes}, wars=set(wars),
                )
        self._advance([unit for unit in plan.routes if self.get(unit)], finder)
        return plan

    def cancel(self, units) -> int:
        """Annule des ordres. Retourne combien l'ont été."""
        return sum(self.state.orders.pop(unit.id, None) is not None for unit in units)

    def forget(self, unit) -> None:
        """L'unité agit autrement ou quitte le jeu."""
        self.state.orders.pop(unit.id, None)

    def resume(self, units) -> int:
        """Remet en marche des unités en halte. Retourne combien l'ont été."""
        halted = [u for u in units if self.get(u) and self.get(u).halt]
        for unit in halted:
            order = self.get(unit)
            order.halt, order.told, order.legs = "", True, ()  # l'horaire a continué sans elle
            order.foes |= {foe.id for foe in self._foes_in_sight(unit.owner)}
            order.wars = self._enemies(unit.owner)
        if halted:
            self._advance(halted)
        return len(halted)

    def leave(self, unit) -> None:
        """Comme forget() ; le reste de son groupe n'a plus à l'attendre, et revoit son horaire."""
        order = self.state.orders.pop(unit.id, None)
        if order is None:
            return
        for other in self.followers(unit.owner):
            if self.get(other).goal == order.goal:
                self.get(other).outlook = 0  # voir _rescheduling()

    # ---------- Déroulement des tours ----------

    def end_turn(self, owner: int) -> None:
        """Fait avancer les unités en marche d'un joueur qui finit son tour."""
        marching = self._marching(owner)
        if not marching:
            return
        foes, wars = self._foes_in_sight(owner), self._enemies(owner)
        for unit in marching:  # ce qui est arrivé pendant son tour, le joueur l'a vu
            order = self.get(unit)
            order.foes |= {foe.id for foe in self._near(unit, foes)}
            order.wars = set(wars)
        self._advance(marching)

    def start_turn(self, owner: int) -> None:
        """Fait faire halte aux unités menacées, et prévient le joueur dont le tour commence."""
        followers = self.followers(owner)
        if not followers:
            return
        foes, wars = self._foes_in_sight(owner), self._enemies(owner)
        known = None
        for unit in followers:
            order = self.get(unit)
            if order.halt:
                continue
            new = [foe for foe in self._near(unit, foes) if foe.id not in order.foes]
            order.foes |= {foe.id for foe in new}
            declared = wars - order.wars
            order.wars = set(wars)
            if new:
                self._halt(order, FOE)
            elif declared:
                known = known or Pathfinder(self.state, owner).known
                if self._is_threatened(unit, declared, foes, known):
                    self._halt(order, WAR)
        for reason, text in HALTS.items():
            halted = [u for u in followers if self.get(u).halt == reason and not self.get(u).told]
            self._tell(halted, "halte", text)
            for unit in halted:
                self.get(unit).told = True

    def on_attack(self, victims) -> None:
        """Des unités viennent d'être attaquées."""
        for unit in victims:
            order = self.get(unit)
            if order is not None and not order.halt:
                self._halt(order, ATTACKED)

    @staticmethod
    def _halt(order: MarchOrder, reason: str) -> None:
        order.halt, order.told = reason, False

    def _tell(self, units, what: str, why: str) -> None:
        """Annonce en une fois ce qui arrive à toutes ces unités."""
        if units:
            who = "Une unité" if len(units) == 1 else f"{len(units)} unités"
            self.engine.diplomacy.tell(units[0].owner, f"{who} en marche : {what}, {why}", "danger",
                                       units[0].tile_id)

    # ---------- Menaces ----------

    def _enemies(self, owner: int) -> Set[int]:
        return {
            k.kingdom_id for k in self.state.kingdoms if are_hostile(self.state, owner, k.kingdom_id)
        }

    def _foes_in_sight(self, owner: int) -> list:
        """Ennemis armés que voit un royaume."""
        state = self.state
        visible = ControlZone(state, owner).visible
        return [
            u for u in state.units
            if u.BASE_ATTACK > 0 and u.owner != owner and visible >> u.tile_id & 1
            and are_hostile(state, owner, u.owner)
        ]

    def _near(self, unit, foes) -> list:
        if not foes:
            return []
        around = hop_distances(self.state.map, (unit.tile_id,), gc.ORDER_ALERT_RANGE)
        return [foe for foe in foes if foe.tile_id in around]

    def _is_threatened(self, unit, kingdoms: Set[int], foes, known: Set[int]) -> bool:
        """Le trajet qui reste passe chez ces royaumes, ou près de leurs troupes visibles."""
        route = self.route(unit)
        if route is None:
            return False
        danger = ControlZone(self.state, unit.owner).territory(kingdoms) & known
        near = [foe.tile_id for foe in foes if foe.owner in kingdoms]
        danger |= hop_distances(self.state.map, near, gc.ORDER_ALERT_RANGE).keys()
        return not danger.isdisjoint(route.tiles)

    # ---------- Marche ----------

    def _advance(self, units, finder: Optional[Pathfinder] = None) -> None:
        """Joue une étape de l'horaire d'unités d'un même royaume, en le refaisant s'il le faut."""
        turn, waiting = self.state.turn, []
        for unit in units:
            order = self.get(unit)
            if order.moved_on == turn:
                continue
            if unit.can_move():
                waiting.append(unit)
            elif order.legs and len(order.legs[0]) == 1:  # elle a agi avant de recevoir l'ordre
                order.legs, order.moved_on = order.legs[1:], turn
        if not waiting:
            return
        finder = finder or Pathfinder(self.state, waiting[0].owner)
        # Chaque tour de boucle joue des étapes, sauf le dernier : une découverte les interrompt
        repairing = False
        while waiting:
            finish(self._rescheduling(waiting, finder, repairing))
            repairing, count = True, len(waiting)
            # Une unité déjà sur place n'a plus d'ordre
            waiting = [u for u in self._play(waiting, finder) if self.get(u) is not None]
            if len(waiting) == count:
                break
        self._report_cut(waiting, finder)

    def preparing(self, owner: int):
        """Refait d'avance les horaires que end_turn() referait, en rendant la main souvent.

        Sans effet sur le résultat : end_turn() finit ce qui ne l'est pas. À abandonner dès que la
        partie change.
        """
        waiting = [u for u in self._marching(owner) if not self._has_moved_on(u) and u.can_move()]
        if waiting:
            yield from self._rescheduling(waiting, Pathfinder(self.state, owner))

    def _rescheduling(self, waiting: list, finder: Pathfinder, repairing: bool = False):
        """Refait l'horaire des groupes dont une unité n'a plus de chemin, ou en a peut-être un meilleur.

        Args:
            repairing: le tour est en train de se jouer. Seules les unités sans chemin en cherchent un
                autre, vite, et leur groupe sera revu en entier au tour suivant.
        """
        lost = [u for u in waiting if not self._can_follow(u, finder)]
        better = [] if repairing else [
            u for u in waiting if self.get(u).outlook != finder.outlook(u)
        ]
        marching = self._marching(finder.owner)
        for goal in sorted({self.get(u).goal for u in lost + better}):
            group = [u for u in (lost if repairing else marching) if self.get(u).goal == goal]
            targets = {unit: self.get(unit).target for unit in group}
            if any(not finder.field(u, marching).can_stop(t) for u, t in targets.items()):
                ids = {unit.id for unit in group}
                others = [o.target for uid, o in self.state.orders.items() if uid not in ids]
                places, _ = yield from deploying(finder, group, goal, marching, others)
                targets.update(places)
            options = {"tries": 1} if repairing else {}
            legs = yield from self._scheduling(targets, finder, marching, **options)
            for unit in group:
                order = self.get(unit)
                order.target = targets[unit]
                order.outlook = 0 if repairing else finder.outlook(unit)
                order.legs = legs.get(unit, ())
                if unit in legs and order.moved_on == self.state.turn:
                    order.legs = order.legs[1:]  # ce tour-ci est déjà joué
            settled = [u for u in group if u in legs and not self.get(u).legs]
            if settled:  # déjà sur place : les groupes suivants ne comptent plus dessus
                for unit in settled:
                    self.forget(unit)
                marching = self._marching(finder.owner)
                lost = [u for u in lost if self.get(u) is not None]

    def _can_follow(self, unit, finder: Pathfinder) -> bool:
        """L'horaire de l'unité tient toujours, d'après ce que sait son royaume."""
        order = self.get(unit)
        if not order.legs or order.legs[0][0] != unit.tile_id:
            return False
        marching = {u.tile_id for u in self._marching(finder.owner)}
        return all(
            len(leg) == 1 or (
                finder.controlled.isdisjoint(leg[1:-1]) and finder.blocked.isdisjoint(leg[1:])
                and leg[-1] not in finder.zone.closed
                and (leg[-1] not in finder.occupied or leg[-1] in marching)
            )
            for leg in order.legs
        )

    def _play(self, waiting: list, finder: Pathfinder) -> list:
        """Joue les étapes prévues pour ce tour. Rend les unités restées sur place.

        Une unité dont la halte est encore occupée laisse d'abord partir l'occupante.
        S'arrête dès qu'une découverte peut changer la suite.
        """
        waiting, moved = list(waiting), True
        while waiting and moved:
            moved = False
            for unit in list(waiting):
                order = self.get(unit)
                if order is None:  # elle était déjà sur place
                    waiting.remove(unit)
                    continue
                if not order.legs:
                    continue
                leg = order.legs[0]
                if len(leg) > 1:
                    if any(other is not unit for other in finder.occupied.get(leg[-1], ())):
                        continue
                    if not self.engine.move_unit(unit, leg[-1], finder.zone, path=leg):
                        continue
                waiting.remove(unit)
                moved = True
                order.legs, order.moved_on = order.legs[1:], self.state.turn
                order.cut, order.stuck = False, 0
                if unit.tile_id != leg[-1]:
                    order.halt = HIDDEN
                    self._tell([unit], "halte", HALTS[HIDDEN])
                elif not order.legs:
                    self.forget(unit)
                if len(leg) > 1 and finder.refresh():
                    return waiting
        return waiting

    def _report_cut(self, units, finder: Pathfinder) -> None:
        """Annonce les unités sans chemin, ou que d'autres du joueur retiennent depuis longtemps."""
        new = []
        for unit in units:
            order = self.get(unit)
            order.legs = ()  # l'horaire du groupe a continué sans elle
            order.stuck += 1
            mine = [other for other in self.state.units if other.owner == unit.owner]
            hopeless = finder.field(unit, mine).route(order.target) is None
            if not order.cut and (hopeless or order.stuck >= gc.ORDER_PATIENCE):
                order.cut = True
                new.append(unit)
        self._tell(new, "attente", CUT)
