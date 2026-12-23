"""
Occupation des villes : une ville ne se prend pas en y entrant, mais en y tenant un tour.

Une unité terrestre armée qui entre au centre d'une ville ennemie sans défense l'occupe. Si elle y
est encore au début du tour suivant de son royaume, la ville est prise : son propriétaire a donc
toujours un tour pour la délivrer. Jusque-là la ville reste à lui, sans autre restriction.

L'occupation cesse si l'unité s'en va ou meurt, ou si la guerre qui l'a permise prend fin : une
nouvelle guerre ne la reprend pas, il faut tenir un nouveau tour.
"""

from typing import NamedTuple, Optional

from core.relations import are_hostile


class Occupation(NamedTuple):
    """Ce qu'une ville occupée retient ; l'unité est celle qui tient son centre."""

    kingdom: int
    turn: int  # tour où elle a commencé
    war: int  # tour où a été déclarée la guerre qui la permet


def can_occupy(unit) -> bool:
    """Seule une unité terrestre armée prend les villes."""
    return unit.BASE_ATTACK > 0 and not unit.FLY and unit.LAND_AFFINITY


def war_start(state, kingdom_id: int, owner: int) -> int:
    """Tour où a été déclarée la guerre entre deux royaumes, 0 si elle dure depuis toujours."""
    diplomacy = getattr(state, "diplomacy", None)
    return 0 if diplomacy is None else diplomacy.relation(kingdom_id, owner).since


def holder(state, city):
    """Unité qui tient le centre d'une ville d'un ennemi et peut la prendre, ou None."""
    tile = state.map.tiles.get(city.center_tile_id)
    unit = tile.units[0] if tile is not None and tile.units else None
    if unit is None or not can_occupy(unit) or not are_hostile(state, unit.owner, city.owner):
        return None
    return unit


def occupier(state, city) -> Optional[object]:
    """Unité qui occupe une ville, None si elle n'est pas occupée.

    Une ville telle qu'on s'en souvient hors de vue (core/memory.py) ne dit rien de son occupation.
    """
    record = getattr(city, "occupation", None)
    if record is None:
        return None
    unit = holder(state, city)
    if unit is None or unit.owner != record.kingdom:
        return None
    return unit if record.war == war_start(state, unit.owner, city.owner) else None
