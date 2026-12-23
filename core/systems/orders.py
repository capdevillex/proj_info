"""
Ordres de marche : une unité ou un groupe rejoint une destination en plusieurs tours.

Déroulement :
- Donné, l'ordre fait avancer l'unité tout de suite, si elle le peut encore.
- Ensuite elle avance à la FIN de chaque tour de son joueur, trajet recalculé. Le joueur garde ainsi
  la main tout son tour : il voit ce qui a changé, et peut encore déplacer l'unité, la faire attaquer
  ou annuler. Avancer dès le début lui prendrait ce choix. Avec plusieurs joueurs humains, rien ne
  bouge ni ne s'affiche au tour d'un autre.
- Déplacer l'unité à la main, l'envoyer au combat ou lui donner un autre ordre remplace l'ordre.

Prudence :
- Une unité en marche n'attaque pas et ne déclare pas de guerre. Elle ne prend une ville que si
  c'est sa destination.
- Elle fait halte, et le joueur est prévenu une fois, si un ennemi armé apparaît près d'elle, si elle
  est attaquée, si une nouvelle guerre menace son trajet ou si une présence cachée l'a arrêtée.
  Elle repart quand le joueur le demande (resume). Un ennemi déjà signalé ne l'arrête plus.
- Chemin coupé, elle attend et repart d'elle-même dès qu'il rouvre. Le joueur est prévenu une fois.
- Une place perdue en route est remplacée par une autre près de la même destination.
- Une unité qui n'avance plus, à cause des siennes, fait redistribuer les places de son groupe. Tant
  qu'il en reste en route, une unité arrivée peut donc avancer d'une place pour les laisser passer.

Un groupe est l'ensemble des ordres d'un royaume qui ont la même destination.
Les ordres sont dans GameState.orders, {identifiant d'unité: MarchOrder}, et sauvegardés avec lui.
"""

from dataclasses import dataclass, field
from typing import Dict, List, NamedTuple, Optional, Set

from config import GameConfig as gc
from core.placement import hop_distances
from core.relations import are_hostile
from core.systems.control_zone import ControlZone
from core.systems.deployment import deploy, deploying, exchange, finish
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
        return cls(**{**data, "foes": set(data["foes"]), "wars": set(data["wars"])})


class Plan(NamedTuple):
    """Ce que donnerait un ordre."""

    goal: int
    routes: Dict  # unité -> Route
    left_out: List  # unités qui ne peuvent pas y aller
    error: str = ""  # raison d'un refus ; rien ne bouge alors
    turns: int = 0  # jusqu'à l'arrivée de la dernière unité, ce tour-ci compris


def turns_left(unit, route: Route) -> int:
    """Tours jusqu'à l'arrivée, celui-ci compris : une unité qui a déjà bougé attend le suivant."""
    return route.turns + (route.turns > 0 and not unit.can_move())


class Orders:
    """Donne et fait suivre les ordres de marche d'une partie."""

    def __init__(self, engine):
        self.engine = engine

    @property
    def state(self):
        return self.engine.state

    # ---------- Lecture ----------

    def get(self, unit) -> Optional[MarchOrder]:
        """Ordre d'une unité, None sans ordre ou si elle est arrivée."""
        order = self.state.orders.get(unit.id)
        return None if order is None or order.target == unit.tile_id else order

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

    def _group(self, owner: int, goal: int) -> list:
        """Unités qui vont vers une destination, celles qui y attendent les autres comprises."""
        orders = self.state.orders
        return [
            u for u in self.state.units if u.owner == owner and u.id in orders
            and orders[u.id].goal == goal and not orders[u.id].halt
        ]

    def route(self, unit, finder: Pathfinder) -> Optional[Route]:
        """Trajet qui reste à une unité, None sans ordre ou sans chemin."""
        order = self.get(unit)
        if order is None:
            return None
        return finder.field(unit, self._marching(unit.owner)).route(order.target)

    def routing(self, units, finder: Pathfinder):
        """Trajets qui restent, {unité: Route} dans StopIteration.value ; rend la main parfois."""
        routes = {}
        for unit in units:
            order = self.get(unit)
            if order is not None:
                field_ = finder.field(unit, self._marching(unit.owner))
                yield from field_.searching((order.target,))
                routes[unit] = field_.route(order.target)
        return {unit: route for unit, route in routes.items() if route is not None}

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
                    "Un groupe n'attaque pas : visez une tuile libre")
        if goal in finder.zone.closed:
            return "On ne s'arrête pas au centre d'une ville étrangère sans guerre"
        if alone and not finder.suits(units[0], goal):
            return ("Cette unité ne va pas sur l'eau" if finder.tiles[goal].is_water()
                    else "Cette unité ne va pas à terre")
        if alone and goal in finder.taken(units[0]):
            return "Cette tuile est occupée"
        return ""

    def planning(self, units, goal: int, finder: Pathfinder):
        """Prépare un ordre en rendant la main de temps en temps ; le Plan est StopIteration.value.

        Une unité seule va exactement où on l'envoie, un groupe se répartit autour.
        """
        error = self.refusal(units, goal, finder)
        if error:
            return Plan(goal, {}, list(units), error)
        passing = {*units, *self._marching(units[0].owner)}
        if len(units) == 1:
            targets, left_out = {units[0]: goal}, []
            yield from finder.field(units[0], passing).searching((goal,))
        else:
            mine = {unit.id for unit in units}
            others = [o.target for uid, o in self.state.orders.items() if uid not in mine]
            targets, left_out = yield from deploying(finder, units, goal, passing, others)
        routes = {u: finder.field(u, passing).route(target) for u, target in targets.items()}
        left_out += [u for u, route in routes.items() if route is None]
        routes = {u: route for u, route in routes.items() if route is not None}
        if not routes:
            return Plan(goal, {}, left_out, "Aucun chemin connu jusqu'ici")
        turns = max(turns_left(unit, route) for unit, route in routes.items())
        return Plan(goal, routes, left_out, turns=turns)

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
        plan = plan or self.plan(units, goal)
        foes, wars = self._foes_in_sight(units[0].owner), self._enemies(units[0].owner)
        for unit, route in plan.routes.items():
            self.forget(unit)
            if route.turns:
                self.state.orders[unit.id] = MarchOrder(
                    goal, route.legs[-1][-1], foes={foe.id for foe in foes}, wars=set(wars)
                )
        self._advance([unit for unit in plan.routes if self.get(unit)])
        self._dismiss(units[0].owner)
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
            order.halt, order.told = "", True
            order.foes |= {foe.id for foe in self._foes_in_sight(unit.owner)}
            order.wars = self._enemies(unit.owner)
        if halted:
            self._advance(halted)
        return len(halted)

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
        finder = None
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
                finder = finder or Pathfinder(self.state, owner)
                if self._is_threatened(unit, declared, foes, finder):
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
            self.engine.diplomacy.tell(units[0].owner, f"{who} en marche : {what}, {why}", "danger")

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

    def _is_threatened(self, unit, kingdoms: Set[int], foes, finder: Pathfinder) -> bool:
        """Le trajet qui reste passe chez ces royaumes, ou près de leurs troupes visibles."""
        route = self.route(unit, finder)
        if route is None:
            return False
        danger = {
            t for c in self.state.cities if c.owner in kingdoms for t in c.tile_ids
            if t in finder.known
        }
        near = [foe.tile_id for foe in foes if foe.owner in kingdoms]
        danger |= hop_distances(self.state.map, near, gc.ORDER_ALERT_RANGE).keys()
        return not danger.isdisjoint(route.tiles)

    # ---------- Marche ----------

    def _advance(self, units) -> None:
        """Fait avancer d'un tour des unités d'un même royaume, sans qu'elles se gênent."""
        waiting = [u for u in units if u.can_move()]
        if not waiting:
            return
        owner = waiting[0].owner
        finder = Pathfinder(self.state, owner)
        lost = {
            self.get(u).goal for u in waiting
            if not finder.field(u, self._marching(owner)).can_stop(self.get(u).target)
        }
        self._redeploy(owner, lost, finder, new_places=True)
        waiting, cut = self._with_a_route(waiting, finder)
        waiting = self._march(waiting, finder)
        if waiting or cut:  # les places prises par les premières barrent peut-être la route
            goals = {self.get(u).goal for u in waiting + cut}
            waiting += cut + self._redeploy(owner, goals, finder)
            waiting, cut = self._with_a_route(waiting, finder)
            waiting = self._march(waiting, finder)
        for unit in waiting:  # bloquées par des unités qui ne bougeront plus ce tour-ci
            self._go_round(unit, finder)
        advancing = {self.get(u).goal for u in units if self.get(u) and not u.can_move()}
        self._report_cut([
            u for u in waiting + cut
            if self.get(u) and u.can_move() and self._is_worth_telling(u, finder, advancing)
        ])
        self._dismiss(owner)

    def _is_worth_telling(self, unit, finder: Pathfinder, advancing: Set[int]) -> bool:
        """Le chemin est coupé, ou des unités du joueur le barrent depuis trop longtemps.

        Args:
            advancing: destinations dont le groupe avance encore ; y faire la queue est normal
        """
        order = self.get(unit)
        order.stuck = 0 if order.goal in advancing else order.stuck + 1
        mine = [other for other in self.state.units if other.owner == unit.owner]
        return (order.stuck >= gc.ORDER_PATIENCE
                or finder.field(unit, mine).route(order.target) is None)

    def _march(self, waiting: list, finder: Pathfinder) -> list:
        """Joue tous les déplacements possibles. Rend les unités restées sur place.

        Les plus proches de leur but partent d'abord et libèrent le passage. Une unité dont la
        halte est encore occupée par une autre en marche laisse passer son tour, puis réessaie.
        """
        routes: Dict = {}  # gardés tant qu'aucun obstacle n'y change
        waiting, moved = list(waiting), True
        while waiting and moved:
            moved = False
            for unit in waiting:
                if unit not in routes:
                    routes[unit] = self.route(unit, finder)
            waiting.sort(key=lambda u: self._rank(u, routes[u]))
            for unit in list(waiting):
                route = routes[unit] = routes.get(unit) or self.route(unit, finder)
                if route is None:
                    continue
                held_by = [o for o in finder.occupied.get(route.legs[0][-1], ()) if o is not unit]
                if any(not self.is_marching(other) for other in held_by):
                    route = routes[unit] = self.route(unit, finder)  # une unité s'est installée là
                    if route is None or finder.occupied.get(route.legs[0][-1]):
                        continue
                elif held_by:
                    continue
                changed = self._step(unit, route, finder)
                routes = {u: r for u, r in routes.items() if r and changed.isdisjoint(r.tiles)}
                waiting.remove(unit)
                moved = True
        return waiting

    def _go_round(self, unit, finder: Pathfinder) -> None:
        """Contourne les unités qui barrent la route, d'autant plus volontiers que l'attente a duré."""
        route = self.route(unit, finder)
        detour = finder.field(unit).route(self.get(unit).target)
        patience = 1 + self.get(unit).stuck
        if detour is not None and (route is None or detour.turns <= route.turns + patience):
            self._step(unit, detour, finder)

    @staticmethod
    def _rank(unit, route: Optional[Route]) -> tuple:
        return (1, 0, 0, unit.id) if route is None else (0, route.turns, route.cost, unit.id)

    def _redeploy(self, owner: int, goals: Set[int], finder: Pathfinder, new_places=False) -> list:
        """Redistribue les places autour de ces destinations. Rend les unités qui repartent.

        Args:
            new_places: cherche d'autres places, au lieu d'échanger celles du groupe
        """
        restarted = []
        for goal in sorted(goals):
            group = self._group(owner, goal)
            settled = {unit for unit in group if self.get(unit) is None}
            passing = {*self._marching(owner), *group}
            if new_places:
                ids = {unit.id for unit in group}
                others = [o.target for uid, o in self.state.orders.items() if uid not in ids]
                targets, _ = deploy(finder, group, goal, passing, others)
            else:
                places = {unit: self.state.orders[unit.id].target for unit in group}
                targets = exchange(finder, group, places, goal, passing)
            for unit, target in targets.items():
                self.state.orders[unit.id].target = target
                if unit in settled and self.get(unit) and unit.can_move():
                    restarted.append(unit)
        return restarted

    def _with_a_route(self, units, finder: Pathfinder) -> tuple:
        """Sépare les unités qui ont un chemin des autres, sans celles qui sont arrivées."""
        units = [u for u in units if self.get(u)]
        ready = [u for u in units if self.route(u, finder) is not None]
        return ready, [u for u in units if u not in ready]

    def _step(self, unit, route: Route, finder: Pathfinder) -> Set[int]:
        """Avance d'un tour sur un trajet. Rend les tuiles où un obstacle est apparu ou parti."""
        order, leg = self.get(unit), route.legs[0]
        if not self.engine.move_unit(unit, leg[-1], finder.zone, path=leg):
            return set()
        order.cut, order.stuck = False, 0
        if unit.tile_id not in (order.target, leg[-1]):
            order.halt = HIDDEN
            self._tell([unit], "halte", HALTS[HIDDEN])
        return finder.refresh()

    def _dismiss(self, owner: int) -> None:
        """Oublie les ordres des unités arrivées, quand plus personne ne les suit."""
        orders = self.state.orders
        coming = {self.get(unit).goal for unit in self._marching(owner)}
        for unit in self.state.units:
            if unit.owner == owner and unit.id in orders and self.get(unit) is None \
                    and orders[unit.id].goal not in coming:
                self.forget(unit)

    def _report_cut(self, units) -> None:
        new = [u for u in units if not self.get(u).cut]
        for unit in new:
            self.get(unit).cut = True
        self._tell(new, "attente", CUT)
