"""
Le général et l'explorateur : ils mènent un groupe d'unités selon sa mission.

Les coups, les sièges, les soins et l'exploration sont ceux de l'IA par utilité, limités au
groupe ; la main du personnage borne le reste. Aucun d'eux ne déclare de guerre : seules les
villes et les unités des royaumes déjà ennemis les intéressent.
"""

import math

from config import GameConfig as gc
from core.characters.model import ATTACK, COMBAT, DEFENSE, EXPLORE, FLEE, FORBIDDEN, LIMITS, PATROL
from core.characters.troops import affordable_upkeep, deliver, strength, wanted_type
from core.relations import are_hostile
from core.systems.healing import healing_places
from core.systems.logistics import Logistics

_FIT_HP = 0.75  # part de PV au-delà de laquelle une unité à l'abri repart
_LOCAL_RADIUS = 5  # tuiles où se jauge un rapport de force
_PATROL_REACH = 2  # distance à laquelle un point de patrouille est atteint
_REST_RECRUIT = 8  # tours sans recruter après un renvoi, sauf guerre
_KEEP = {DEFENSE: 2, PATROL: 2, COMBAT: 1}  # unités gardées en temps de paix


def play(turn, leader) -> None:
    """Joue le tour d'un général ou d'un explorateur."""
    view = turn.view
    group = [u for u in view.units if u.id in leader.units]
    if not group:
        return
    mission = leader.mission
    if turn.state.roster.ordered(leader.owner, "defend") and mission != EXPLORE:
        mission = DEFENSE
    anchor = _anchor(turn, leader, group, mission)
    threats = _threats(view, leader, [u.tile_id for u in group] + [anchor])
    war = _at_war(turn, leader.owner)
    leader.peace_turns = 0 if war or threats else leader.peace_turns + 1

    if mission != EXPLORE:
        helped = turn.answer_help(leader, group)
        if helped is not None:
            mission, anchor = DEFENSE, helped

    supply = _supply_limit(turn, leader)
    view.limit = supply[0]
    free = [u for u in group if turn.state.orders.get(u.id) is None and u.can_move()]
    free = _hold_sieges(turn, leader, free)
    free = _care(turn, leader, free, supply)
    if mission != EXPLORE and leader.settings["posture"] != FLEE:
        view.limit = None
        used = deliver(turn, leader, free)
        view.limit = supply[0]
        free = [u for u in free if u.id not in used and u in turn.state.units]

    if mission == EXPLORE:
        _explore(turn, leader, free, anchor)
    else:
        if leader.settings["posture"] == FLEE:
            free = _flee(turn, leader, free)
        {DEFENSE: _defense, PATROL: _patrol, COMBAT: _combat}[mission](
            turn, leader, free, anchor, threats)
    view.limit = None
    if not _demobilise(turn, leader, mission):
        _recruit(turn, leader, mission, anchor, threats, war)


# ---------- Situation ----------


def _at_war(turn, owner: int) -> bool:
    """En guerre avec un royaume dont il connaît quelque chose."""
    known = {m.owner for m in turn.view.foreign_cities.values()}
    known.update(u.owner for u in turn.view.foreigners.values())
    return any(are_hostile(turn.state, owner, other) for other in known)


def _anchor(turn, leader, group, mission: str) -> int:
    """Point autour duquel il agit : sa cible, sinon la ville du royaume la plus proche."""
    cities = turn.view.cities
    defend = turn.state.roster.ordered(leader.owner, "defend")
    if leader.target is not None and not (defend and mission == DEFENSE):
        return leader.target
    here = group[0].tile_id
    if not cities:
        return here
    dist = turn.state.map.dist
    return min(cities, key=lambda c: (dist(here, c.center_tile_id), c.id)).center_tile_id


def _threats(view, leader, spots) -> list:
    near = set()
    for tile_id in set(spots):
        near |= view.near(tile_id, leader.alert_radius)
    return [u for u in view.armed_enemies() if u.tile_id in near]


def _supply_limit(turn, leader) -> tuple:
    """(limite des déplacements, champ de retour vers le ravitaillement).

    Une unité ne s'éloigne pas de plus de tours hors ravitaillement que son réglage ne le
    permet, augmentés de ce que ses bonus lui donnent de vivres.
    """
    view, state = turn.view, turn.state
    if not view.cities:
        return None, None
    supplied = Logistics.get_supplied_tiles(state, leader.owner) & view.known
    if not supplied:
        return None, None
    field = view.field(supplied)
    allowed_turns = leader.settings["supply_turns"] + int(leader.bonus("grace"))
    cache = {}

    def limit(unit):
        if unit.FLY or unit.SELF_SUPPLIED or unit.is_boat:
            return None
        if unit.unit_type not in cache:
            cache[unit.unit_type] = {
                t for t in view.known
                if t in supplied
                or t in field and view.turns(field[t], unit.unit_type) <= allowed_turns
            }
        return cache[unit.unit_type]

    return limit, field


# ---------- Ce qui passe avant la mission ----------


def _hold_sieges(turn, leader, free) -> list:
    """Une unité sur le centre d'une ville ennemie y reste : c'est ainsi qu'on la prend."""
    targets = turn.view.targets()
    holding = [u for u in free if u.tile_id in targets]
    for unit in holding:
        turn.military.strike(unit, hold=True)
    return [u for u in free if u not in holding]


def _care(turn, leader, free, supply) -> list:
    """Ramène les blessés et ceux qui manquent de vivres ; rend les autres."""
    view, limit, field = turn.view, supply[0], supply[1]
    shelters = healing_places(turn.state, leader.owner).keys() & view.known
    remaining = []
    for unit in free:
        ratio = unit.hp / unit.BASE_HP
        hurt = ratio < leader.settings["retreat_hp"]
        resting = unit.tile_id in shelters and ratio < min(_FIT_HP, leader.settings["retreat_hp"] + 0.3)
        hungry = (limit is not None and limit(unit) is not None
                  and unit.turns_without_supply > 0
                  # plus tard, l'attrition la rattraperait en chemin
                  and unit.turns_without_supply + view.turns(field.get(unit.tile_id, 0),
                                                             unit.unit_type)
                  > Logistics.GRACE_TURNS + int(leader.bonus("grace")))
        if (hurt or resting) and shelters:
            if unit.tile_id not in shelters:
                view.step(unit, view.field(shelters, unit.unit_type))
            turn.military.strike(unit, hold=True)
        elif hungry:
            view.limit = None
            view.step(unit, field)
            view.limit = limit
            turn.hand.say("info", "Une unité rentre se ravitailler", unit.tile_id)
        else:
            remaining.append(unit)
    return remaining


def _flee(turn, leader, free) -> list:
    """Posture de fuite : s'écarter des ennemis en vue, sans jamais frapper."""
    view = turn.view
    remaining = []
    for unit in free:
        foes = [e.tile_id for e in view.armed_enemies()
                if e.tile_id in view.near(unit.tile_id, leader.alert_radius)]
        if not foes:
            remaining.append(unit)
            continue
        away = view.hops(foes, leader.alert_radius + unit.max_distance + 2)
        options = view.reach(unit) | {unit.tile_id}
        best = max(sorted(options), key=lambda t: away.get(t, math.inf))
        if away.get(best, math.inf) > away.get(unit.tile_id, math.inf):
            view.move(unit, best)
            turn.hand.say("info", "Une unité se dérobe devant l'ennemi", best)
    return remaining


def _strike(turn, leader, unit) -> bool:
    """Frappe selon la posture. True si l'unité a frappé."""
    posture = leader.settings["posture"]
    if posture == FLEE:
        return False
    view = turn.view
    bold = posture == ATTACK
    if bold:
        near = view.near(unit.tile_id, _LOCAL_RADIUS)
        foes = [e for e in view.armed_enemies() if e.tile_id in near]
        mine = [u for u in view.units if u.id in leader.units and u.tile_id in near]
        bold = strength(mine) >= leader.settings["threshold"] * strength(foes)
    return turn.military.strike(unit, hold=not bold)


def _react(turn, leader, free, anchor: int, radius: int) -> list:
    """Frappe ou approche les ennemis entrés dans la zone ; rend les unités restées libres."""
    view = turn.view
    zone = view.near(anchor, radius + 2)
    intruders = [u for u in view.armed_enemies() if u.tile_id in zone]
    remaining = []
    for unit in free:
        if _strike(turn, leader, unit):
            continue
        if intruders and leader.settings["posture"] == ATTACK and (
                strength([u for u in view.units if u.id in leader.units])
                >= leader.settings["threshold"] * strength(intruders)):
            if view.step(unit, view.field([e.tile_id for e in intruders], unit.unit_type)):
                _strike(turn, leader, unit)
                continue
        remaining.append(unit)
    return remaining


# ---------- Missions ----------


def _defense(turn, leader, free, anchor, threats) -> None:
    view = turn.view
    free = _react(turn, leader, free, anchor, leader.settings["radius"])
    near = view.near(anchor, 1)
    for unit in free:
        if unit.tile_id not in near:
            view.step(unit, view.field([anchor], unit.unit_type))


def _patrol(turn, leader, free, anchor, threats) -> None:
    view = turn.view
    points = leader.patrol
    if not points:
        _defense(turn, leader, free, anchor, threats)
        return
    point = points[leader.patrol_index % len(points)]
    reached = view.near(point, _PATROL_REACH)
    group = [u for u in view.units if u.id in leader.units]
    if 2 * sum(u.tile_id in reached for u in group) >= len(group):
        leader.patrol_index = (leader.patrol_index + 1) % len(points)
        point = points[leader.patrol_index]
    if threats:
        free = _react(turn, leader, free, group[0].tile_id, leader.alert_radius - 2)
    for unit in free:
        view.step(unit, view.field([point], unit.unit_type))


def _combat(turn, leader, free, anchor, threats) -> None:
    """Assiège la ville désignée, ou la ville ennemie connue la plus proche."""
    view, military = turn.view, turn.military
    targets = view.targets()
    center = leader.target if leader.target in targets else None
    if center is None and targets and free:
        field = view.field(targets)
        first = min(free, key=lambda u: (field.get(u.tile_id, math.inf), u.id))
        hops = view.hops([first.tile_id])
        center = min(targets, key=lambda t: (hops.get(t, math.inf), t))
    remaining = []
    for unit in free:
        if not military.capture(unit) and not _strike(turn, leader, unit):
            remaining.append(unit)
    if center not in view.targets():  # aucune ville visée, ou prise à l'instant
        if not _at_war(turn, leader.owner):
            turn.hand.say("info", "Aucun ennemi en guerre : je tiens la position")
        _defense(turn, leader, remaining, anchor, threats)
        return
    homes = [c.center_tile_id for c in view.cities]
    if leader.settings["posture"] != ATTACK or not remaining:
        _defense(turn, leader, remaining, anchor, threats)
        return
    pool = {u.id: u for u in remaining}
    # La supériorité exigée pour assiéger est le seuil d'attaque du général
    military.weights = {**military.weights, "assault_ratio": leader.settings["threshold"]}
    if view.limit and any(view.limit(u) is not None and center not in view.limit(u) for u in pool.values()):
        turn.hand.blocked(f"Cible trop loin du ravitaillement (réglage : "
                          f"{leader.settings['supply_turns']} tour(s))", center)
    military._besiege(center, pool)
    if pool and homes:
        military.front = center
        military._gather(pool, homes)
    if center in military.sieges:
        turn.hand.say("info", "Siège en cours", center)


def _explore(turn, leader, free, anchor) -> None:
    view, military = turn.view, turn.military
    if leader.target is not None:  # le secteur choisi : le reste est laissé de côté
        sector = view.near(leader.target, leader.settings["radius"] * 4)
        military._claimed = view.known - sector
    for unit in _flee(turn, leader, free):
        if not military.visit_ruin(unit) and not military.explore(unit):
            turn.hand.say("info", "Plus rien à découvrir à portée", unit.tile_id)


# ---------- Effectifs ----------


def _needed(turn, leader, mission: str, anchor: int, threats, war: bool) -> int:
    """Effectif que la mission réclame."""
    if mission == EXPLORE:
        return 1
    if not war and not threats:
        return _KEEP[mission]
    if mission == COMBAT:
        targets = turn.view.targets()
        spot = leader.target if leader.target in targets else None
        defenders = len([u for u in turn.view.armed_enemies()
                         if spot is None or u.tile_id in turn.view.near(spot, 6)])
        return math.ceil(leader.settings["threshold"] * (1 + defenders)) + 1
    return 2 + len(threats)


def _recruit(turn, leader, mission, anchor, threats, war) -> None:
    settings, view = leader.settings, turn.view
    mode = settings["recruit"]
    if mode == FORBIDDEN:
        return
    calm = not war and not threats
    if calm and turn.state.turn - leader.disbanded_turn < _REST_RECRUIT:
        return
    wanted = (settings["limit_size"] if mode == LIMITS
              else _needed(turn, leader, mission, anchor, threats, war))
    count = sum(u.id in leader.units for u in view.units)
    if count >= min(wanted, leader.group_size) or not view.cities:
        return
    dist = turn.state.map.dist
    for city in sorted(view.cities, key=lambda c: (dist(c.center_tile_id, anchor), c.id)):
        free = [t for t in city.tile_ids
                if not view.tiles[t].units and not view.tiles[t].is_water()]
        if free:
            break
    else:
        turn.hand.blocked("Aucune tuile libre pour recruter")
        return
    tile_id = min(free, key=lambda t: (dist(city.center_tile_id, t), t))
    unit_type, reason = wanted_type(turn, leader, tile_id, bool(threats))
    if unit_type is None:
        turn.hand.blocked(f"Recrutement impossible : {reason}", tile_id)
    elif not affordable_upkeep(turn, leader, unit_type, bool(threats)):
        turn.hand.blocked("Recrutement suspendu : l'entretien serait trop lourd", tile_id)
    else:
        turn.hand.recruit(unit_type, tile_id)


def _demobilise(turn, leader, mission: str) -> bool:
    """La paix revenue depuis quelques tours, renvoie les unités en trop."""
    choice = leader.settings["disband"]
    if (choice == "never" or mission == EXPLORE
            or leader.peace_turns < gc.CHARACTER_PEACE_TURNS):
        return False
    group = [u for u in turn.view.units if u.id in leader.units]
    keep = _KEEP[mission]
    if leader.settings["recruit"] == LIMITS:
        keep = max(keep, leader.settings["limit_size"])
    spare = [u for u in group if choice == "all" or u.id in leader.recruits]
    spare = sorted(spare, key=lambda u: (u.hp / u.BASE_HP, -u.id))[:max(0, len(group) - keep)]
    return bool(spare) and turn.hand.disband(spare) > 0
