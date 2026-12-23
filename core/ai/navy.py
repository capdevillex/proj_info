"""
Marine des IA de royaume : garder ses routes maritimes ouvertes et couper celles de l'ennemi.

Une IA ne construit un navire que s'il a une tâche : couler celui qui bloque deux de ses villes,
ou, si elle est riche, fermer une route ennemie dont elle a découvert tout le trajet. Ses navires
sans tâche se postent sur ses propres routes, où leur présence suffit à empêcher un blocus. Elle ne
tient compte que des navires qu'elle voit ; comme un joueur, elle sait si ses liaisons sont coupées.
"""

import math
from typing import List, NamedTuple, Optional, Set

from core.ai.recovery import needs_rest
from core.placement import hop_distances
from core.relations import are_hostile
from core.memory import known_state
from core.systems.control_zone import ControlZone
from core.systems.healing import healing_places
from core.systems.movement import Movement
from core.systems.networks import network_of
from core.systems.sea_routes import all_sea_routes, cut_routes, sea_reach
from world.unit import Boat, UnitType

MAX_DEFENDERS = 2  # navires au plus quand une liaison est coupée
MAX_RAIDERS = 1  # navires au plus pour bloquer l'ennemi
RAID_GOLD = 2.5 * Boat.BASE_COST  # trésor à partir duquel un blocus vaut la dépense
RAID_SURPLUS = 3  # or par tour qui doit rester après l'entretien
MAX_VOYAGE = 14  # tuiles d'eau au plus jusqu'à la tâche
MIN_TRADE = 0.6  # part des dégâts reçus qu'une attaque doit au moins infliger


class Task(NamedTuple):
    """Tuile d'eau où un navire est utile."""

    tile_id: int
    defends: bool  # une liaison du royaume est coupée


def play_navy(engine, owner: int, known: Set[int], surplus: float) -> None:
    """Construit un navire s'il a une tâche, puis fait jouer tous ceux du royaume.

    Args:
        known: tuiles découvertes.
        surplus: or par tour qui reste au royaume après l'entretien.
    """
    state = engine.state
    boats = [u for u in state.units if u.owner == owner and u.is_boat]
    visible = state.get_kingdom_visibility(owner)
    tasks = _tasks(state, owner, known, visible)
    if tasks and _wants_boat(engine, owner, tasks, len(boats), surplus):
        boat = _launch(engine, owner, tasks[0], known)
        if boat is not None:
            boats.append(boat)
    if not boats:
        return
    posts = [task.tile_id for task in tasks] or _escort_posts(state, owner)
    for boat in boats:
        if boat not in state.units:
            continue
        docks = list(healing_places(state, owner, boats=True))
        resting = docks and needs_rest(boat, boat.tile_id in docks)
        goal = _sail(engine, boat, docks if resting or not posts else posts, known)
        if goal in posts and len(posts) > 1:
            posts.remove(goal)  # le navire suivant s'occupe d'une autre tuile
        _fire(engine, boat)


def _tasks(state, owner: int, known: Set[int], visible: int) -> List[Task]:
    """Tuiles à gagner, liaisons du royaume d'abord."""
    def sees(tile_id):
        return bool(visible >> tile_id & 1)

    routes = [r for r in all_sea_routes(state, sees) if r.cities[0].owner == owner]
    # Celles des autres, d'après les ports et les villes dont il se souvient
    routes += [
        r for r in all_sea_routes(known_state(state, owner, visible), sees)
        if r.cities[0].owner != owner
    ]
    if not routes:
        return []
    cut = {frozenset(r.ports) for r in cut_routes(state) if r.cities[0].owner == owner}
    defence, raids = [], []
    for route in routes:
        if route.cities[0].owner == owner:
            a, b = route.cities
            if frozenset(route.ports) in cut and b not in network_of(state, a).cities:
                blockers = [unit.tile_id for unit in route.blockers]
                defence.append(Task(blockers[0] if blockers else _middle(route), True))
        elif are_hostile(state, owner, route.cities[0].owner) and known.issuperset(route.tile_ids):
            gate = _gate(state, route)
            if gate is not None:
                raids.append(Task(gate, False))
    return defence + raids


def _middle(route) -> int:
    return route.water[len(route.water) // 2]


def _gate(state, route) -> Optional[int]:
    """Tuile qui suffit à couper une route, None s'il y a toujours un détour."""
    start, end = route.ports
    for tile_id in sorted(route.water, key=lambda t: (t != _middle(route), t)):
        if end not in sea_reach(state.map.tiles, start, lambda t: t == tile_id):
            return tile_id
    return None


def _escort_posts(state, owner: int) -> List[int]:
    """Milieu des routes du royaume : un navire qui s'y tient empêche de les couper là."""
    # Trajets les plus courts, sans tenir compte des navires : un détour en trahirait un caché
    routes = all_sea_routes(state, lambda tile_id: False)
    return [_middle(route) for route in routes if route.cities[0].owner == owner]


def _wants_boat(engine, owner: int, tasks: List[Task], boats: int, surplus: float) -> bool:
    """Indique si un navire de plus se justifie."""
    if tasks[0].defends:
        return boats < MAX_DEFENDERS and surplus >= Boat.UPKEEP_COST
    gold = engine.state.player_resources[owner]["gold"]
    return boats < MAX_RAIDERS and gold >= RAID_GOLD and surplus >= RAID_SURPLUS + Boat.UPKEEP_COST


def _voyage(state, goals, known: Set[int]) -> dict:
    """Distance par mer de chaque tuile d'eau découverte à la plus proche des tâches."""
    tiles = state.map.tiles
    return hop_distances(state.map, goals, MAX_VOYAGE, lambda t: t in known and tiles[t].is_water())


def _launch(engine, owner: int, task: Task, known: Set[int]):
    """Construit un navire au plus près d'une tâche. None si elle est hors d'atteinte ou trop chère."""
    state, tiles = engine.state, engine.state.map.tiles
    voyage = _voyage(state, [task.tile_id], known)
    docks = sorted(
        (voyage[n], n) for city in state.get_cities_by_owner(owner) for t in city.tile_ids
        for n in tiles[t].neighbors if n in voyage and not tiles[n].units
    )
    cost = engine.unit_cost(UnitType.BOAT)
    for _, tile_id in docks:
        if engine.can_afford(owner, cost, tile_id):
            return engine.buy_unit(UnitType.BOAT, tile_id, owner)
    return None


def _sail(engine, boat, goals: List[int], known: Set[int]) -> Optional[int]:
    """Avance vers le plus proche des buts. Retourne le but visé, None s'ils sont hors d'atteinte."""
    state = engine.state
    voyage = _voyage(state, [boat.tile_id], known)
    # Un but occupé par un ennemi compte aussi : on s'en approche pour l'attaquer
    goal = min((g for g in goals if g in voyage), key=lambda g: (voyage[g], g), default=None)
    if goal is None or goal == boat.tile_id or not boat.can_move():
        return goal
    field = _voyage(state, [goal], known)
    zone = ControlZone(state, boat.owner, state.get_kingdom_visibility(boat.owner))
    options = Movement.get_reachable_tiles(state, boat, zone) & field.keys()
    best = min(options, key=lambda t: (field[t], t), default=None)
    if best is not None and field[best] < field.get(boat.tile_id, math.inf):
        engine.move_unit(boat, best, zone)
    return goal


def _fire(engine, boat) -> None:
    """Attaque l'ennemi voisin contre lequel l'échange est le meilleur, s'il est acceptable."""
    state = engine.state
    if boat not in state.units or not boat.unit_can_attack():
        return
    visible, damage = state.get_kingdom_visibility(boat.owner), engine.combat.compute_damage
    best, best_score = None, 0.0
    for tile_id in sorted(state.map.tiles[boat.tile_id].neighbors):
        for enemy in state.map.tiles[tile_id].units:
            if not visible >> tile_id & 1 or not are_hostile(state, boat.owner, enemy.owner):
                continue
            dealt = damage(state, boat, enemy) / max(1, enemy.hp)
            taken = damage(state, enemy, boat) / max(1, boat.hp)
            if dealt >= 1 or dealt >= MIN_TRADE * taken:
                score = dealt + enemy.is_boat  # un navire de moins ouvre peut-être une route
                if score > best_score:
                    best, best_score = tile_id, score
    if best is not None:
        engine.attack_unit(boat, best)
