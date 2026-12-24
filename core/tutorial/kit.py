"""
Ce que partagent les chapitres : leur forme, leur partie de départ et la régie de leurs étapes.

Chaque chapitre part de la carte des bases, déjà un peu peuplée (deux villes reliées), pour aller
droit à son sujet. Comme dans les bases, sa régie ne fait rien quand rien ne manque : elle peut
être appelée à tout moment, et chaque mise en place se suffit à elle-même, de sorte qu'un chapitre
repris au milieu reste faisable.
"""

from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from core.placement import hop_distances
from core.relations import Status
from core.systems.movement import Movement
from core.tutorial.stage import (
    PLAYER, Stage, armed_units, capital, create_game, missing_roads, suggested_technology,
)
from core.tutorial.steps import Step
from world.unit import UnitType

_REVEAL = 12  # tuiles découvertes autour de la capitale dès l'ouverture d'un chapitre


class Chapter(NamedTuple):
    """Un parcours indépendant du tutoriel."""

    id: str
    title: str
    summary: str  # une ligne, dans le menu des chapitres
    steps: Tuple[Step, ...]
    create: Callable  # () -> GameEngine
    needs: Dict[str, Callable] = {}  # mises en place : f(stage) -> bool, voir stage.py
    goals: Dict[str, Callable] = {}  # conditions lues dans la partie : f(stage) -> bool
    pointers: Dict[str, Callable] = {}  # tuiles à désigner : f(stage, sélection) -> Pointer


def new_game(research: bool = True):
    """Partie d'un chapitre : la capitale, sa voisine, leur route, et les environs découverts.

    Args:
        research: lance une recherche, pour que la fin du tour ne la réclame pas.
    """
    engine = create_game()
    director = Stage(engine)
    director.prepare("link")
    state = engine.state
    for tile_id in missing_roads(state):
        director.supply({"wood": 10, "stone": 10})
        engine.build_construction(state.map.tiles[tile_id], "Route", PLAYER)
    reveal(director, capital(state).center_tile_id, _REVEAL)
    tech = suggested_technology(state)
    if research and tech:
        engine.start_research(PLAYER, tech.id)
    director.supply({"food": 40, "wood": 20, "stone": 15, "iron": 15, "gold": 60})
    engine.diplomacy.look(PLAYER, state.visibility)
    return engine


def rival(state) -> int:
    """Le grand royaume voisin."""
    return next(k.kingdom_id for k in state.kingdoms if k.is_ai and not k.is_city_state)


def meet(state, other: int) -> None:
    """Le joueur et ce royaume se connaissent."""
    state.diplomacy.met.setdefault(PLAYER, set()).add(other)
    state.diplomacy.met.setdefault(other, set()).add(PLAYER)


def set_relation(stage, other: int, status: Status, since: Optional[int] = None) -> None:
    """Impose la relation qu'une étape suppose, sans passer par les règles."""
    state = stage.state
    relation = state.diplomacy.edit(PLAYER, other)
    changed = relation.status is not status or (since is not None and relation.since != since)
    relation.status = status
    if since is not None:
        relation.since = since
    if status is not Status.ALLIANCE:
        relation.truce_until = state.turn + 10 if status is Status.TRUCE else 0
    if status is Status.WAR:
        relation.trade = False
    if changed:
        stage.changed()


def reveal(stage, center: int, radius: int) -> None:
    """Découvre les environs d'une tuile."""
    for tile_id in hop_distances(stage.state.map, [center], limit=radius):
        stage.state.discovered |= 1 << tile_id


def land_near(state, center: int, closest: int = 0) -> List[int]:
    """Terres sans unité ni centre de ville, de la plus proche à la plus lointaine par la terre."""
    tiles = state.map.tiles
    centers = {city.center_tile_id for city in state.cities}
    distances = hop_distances(state.map, [center], passable=lambda t: not tiles[t].is_water())
    return sorted(
        (t for t, d in distances.items()
         if d >= closest and t not in centers and not tiles[t].has_units()
         and t not in getattr(state, "ruins", {})),
        key=lambda t: (distances[t], t),
    )


def rest(unit) -> None:
    """Rend à une unité son tour entier."""
    unit.reset_turn()


def recruit_near(stage, center: int, unit_type: UnitType = UnitType.SOLDIER, owner: int = PLAYER,
                 closest: int = 1):
    """Fait arriver une unité sur la terre libre la plus proche. None s'il n'y en a plus."""
    free = land_near(stage.state, center, closest)
    return stage.engine.spawn_unit(unit_type, free[0], owner) if free else None


def neighbors_of(state, tile_id: int) -> list:
    return sorted(
        n for n in state.map.tiles[tile_id].neighbors if not state.map.tiles[n].is_water()
    )


def beside(stage, tile_id: int, count: int) -> list:
    """Au moins `count` unités armées et reposées du joueur au contact d'une tuile, s'il y a place.

    Des volontaires arrivent pour celles qui manquent.
    """
    state = stage.state
    ready = [
        u for u in armed_units(state)
        if tile_id in state.map.tiles[u.tile_id].neighbors and not u.has_attacked
    ]
    for neighbor in neighbors_of(state, tile_id):
        if len(ready) >= count:
            break
        if not state.map.tiles[neighbor].has_units():
            unit = stage.engine.spawn_unit(UnitType.SOLDIER, neighbor, PLAYER)
            if unit is not None:
                ready.append(unit)
    return ready


def can_reach(state, unit, tile_id: int) -> bool:
    return tile_id in Movement.get_reachable_tiles(state, unit)
