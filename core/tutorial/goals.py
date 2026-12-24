"""Conditions des objectifs du tutoriel, lues dans l'état du jeu ou dans ce que le joueur a fait."""

from core.relations import are_hostile
from core.systems.control_zone import ControlZone
from core.systems.networks import city_networks
from core.tutorial.stage import PLAYER, armed_units, capital, city_state

# Faits que l'interface ou le moteur signalent, voir progress.py : la condition est le fait même
FACTS = (
    "panned", "zoomed", "inventory", "diplomacy", "help", "attacked", "grouped", "characters",
    "answered", "take_back", "appeased", "healed", "disbanded", "minimap", "victory",
)


def _has_building(state) -> bool:
    return any(
        construction.IS_BUILDING
        for city in state.get_cities_by_owner(PLAYER)
        for construction in city.get_constructions(state.map)
    )


def _in_zone(state) -> bool:
    zone, tiles = ControlZone(state, PLAYER), state.map.tiles
    return any(zone.units_controlling(tiles[unit.tile_id]) for unit in armed_units(state))


def _gift(state) -> bool:
    """Don accompli, ou devenu impossible parce que le joueur a préféré la guerre."""
    other = city_state(state)
    return other is None or (PLAYER, other) in state.diplomacy.gifts or are_hostile(state, PLAYER, other)


def _research(state) -> bool:
    kingdom = state.get_kingdom(PLAYER)
    return bool(kingdom.current_research or kingdom.researched)


_CONDITIONS = {
    "city": lambda state: capital(state) is not None,
    "building": _has_building,
    "research": _research,
    "turn": lambda state: state.turn > 0,
    "army": lambda state: bool(armed_units(state)),
    "linked": lambda state: any(len(n.cities) > 1 for n in city_networks(state, PLAYER)),
    "warehouse": lambda state: any(c.warehouse for c in state.get_cities_by_owner(PLAYER)),
    "reserve": lambda state: any(c.reserves for c in state.get_cities_by_owner(PLAYER)),
    "zone": _in_zone,
    "gift": _gift,
}
# Gestes du début, qui n'ont plus d'objet une fois la première ville fondée
_BEFORE_THE_CITY = ("selected", "moved")


def is_reached(goal: str, state, facts, chapter_goals=None, stage=None) -> bool:
    """Indique si un objectif est rempli, que ce soit maintenant ou d'avance.

    Args:
        chapter_goals: conditions propres au chapitre, qui lisent sa régie `stage`.
    """
    if chapter_goals and goal in chapter_goals:
        return chapter_goals[goal](stage)
    if goal in _CONDITIONS:
        return _CONDITIONS[goal](state)
    if goal in _BEFORE_THE_CITY:
        return goal in facts or capital(state) is not None
    if goal not in FACTS:
        raise ValueError(f"Objectif inconnu : {goal}")
    return goal in facts
