"""
Ruines : ce qu'elles sont, et ce que chaque royaume sait d'elles.

Une ruine n'est fouillée qu'une fois. Un royaume garde d'elle ce qu'il en a vu en dernier :
fouillée loin de ses yeux, elle lui paraît encore intacte. Leur placement et leurs
récompenses sont dans core/systems/ruins.py.
"""

from dataclasses import dataclass, field
from typing import Optional, Set

INTACT, EXPLORED = "intact", "explored"


@dataclass
class Ruin:
    """Ruine d'une tuile."""

    explorer: Optional[int] = None  # royaume qui l'a fouillée
    seen: Set[int] = field(default_factory=set)  # royaumes qui la savent fouillée

    @property
    def explored(self) -> bool:
        return self.explorer is not None


def observe(state, kingdom_id: int, visible: int) -> None:
    """Retient les ruines fouillées que ce royaume a sous les yeux."""
    for tile_id, ruin in getattr(state, "ruins", {}).items():
        if ruin.explored and visible >> tile_id & 1:
            ruin.seen.add(kingdom_id)


def appearance(state, tile_id: int) -> Optional[str]:
    """Ruine telle que le joueur courant la connaît : INTACT, EXPLORED, ou None sans ruine.

    Ne dit pas si la tuile est découverte. Sans brouillard (mode Admin), c'est son état réel.
    """
    ruin = getattr(state, "ruins", {}).get(tile_id)
    if ruin is None:
        return None
    known = state.current_player in ruin.seen if state.use_fow else ruin.explored
    return EXPLORED if known else INTACT


def known_intact(state, kingdom_id: int, known) -> list:
    """Tuiles découvertes dont ce royaume croit la ruine encore à fouiller, dans l'ordre."""
    return sorted(t for t, ruin in state.ruins.items() if t in known and kingdom_id not in ruin.seen)
