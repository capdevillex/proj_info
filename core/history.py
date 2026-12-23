"""
Mémoire de la partie : quelques chiffres par royaume et par tour, et les moments marquants.

Sert aux graphiques de fin de partie (ui/stats_screen.py). Avant la fin, rien n'en est montré :
elle décrit tous les royaumes, même ceux que cache le brouillard. Une partie chargée depuis une
sauvegarde sans mémoire commence ses courbes au tour du chargement.
"""

from dataclasses import asdict, dataclass, field
from itertools import groupby
from typing import Dict, Iterable, List, Optional

GOLD, POPULATION, CITIES, ARMY, TECHS, LAND = METRICS = (
    "gold", "population", "cities", "army", "techs", "land",
)

WAR, CAPTURE, ELIMINATION = "war", "capture", "elimination"


@dataclass(frozen=True)
class Moment:
    """Fait marquant : `actor` déclare une guerre à `other`, lui prend `city`, ou est éliminé."""

    turn: int
    kind: str
    actor: int
    other: Optional[int] = None
    city: str = ""


@dataclass
class Curve:
    """Valeurs d'un royaume, une par tour à partir de `start`."""

    start: int
    values: Dict[str, List[int]] = field(default_factory=lambda: {name: [] for name in METRICS})

    @property
    def last_turn(self) -> int:
        return self.start + len(self.values[GOLD]) - 1

    def at(self, metric: str, turn: int) -> Optional[int]:
        """Valeur à un tour, None s'il n'a pas été relevé."""
        if not self.start <= turn <= self.last_turn:
            return None
        return self.values[metric][turn - self.start]


class History:
    """Courbes de tous les royaumes et moments marquants."""

    def __init__(self):
        self.curves: Dict[int, Curve] = {}
        self.moments: List[Moment] = []
        self.gone: set = set()  # royaumes dont l'élimination est déjà connue

    def __eq__(self, other) -> bool:
        return isinstance(other, History) and vars(self) == vars(other)

    def note(self, turn: int, kind: str, actor: int, other: Optional[int] = None,
             city: str = "") -> None:
        """Retient un moment marquant."""
        self.moments.append(Moment(turn, kind, actor, other, city))

    def record(self, state, eliminated: Iterable[int] = ()) -> None:
        """Relève les chiffres du tour courant, une seule fois, et les nouvelles éliminations."""
        turn, first = state.turn, not self.curves
        for kingdom_id in sorted(set(eliminated) - self.gone):
            if not first:  # sinon on ignore quand elle a eu lieu
                self.note(turn, ELIMINATION, kingdom_id)
            self.gone.add(kingdom_id)
        for kingdom_id, numbers in _measure(state).items():
            curve = self.curves.setdefault(kingdom_id, Curve(turn))
            if curve.last_turn < turn:
                for metric, value in numbers.items():
                    curve.values[metric].append(value)

    # ---------- Sauvegarde ----------

    def serialize(self) -> dict:
        """Forme compacte : une valeur répétée n'est écrite qu'une fois (« 3x12 » : 12 fois 3)."""
        return {
            "curves": {
                str(kid): {"start": curve.start,
                           **{name: _pack(values) for name, values in curve.values.items()}}
                for kid, curve in self.curves.items()
            },
            "moments": [
                {key: value for key, value in asdict(m).items() if value not in (None, "")}
                for m in self.moments
            ],
            "gone": sorted(self.gone),
        }

    @classmethod
    def deserialize(cls, data: Optional[dict]) -> "History":
        """Relit serialize() ; une sauvegarde plus ancienne (None) n'a pas de mémoire."""
        history = cls()
        if data:
            history.curves = {
                int(kid): Curve(curve["start"], {name: _unpack(curve[name]) for name in METRICS})
                for kid, curve in data["curves"].items()
            }
            history.moments = [Moment(**moment) for moment in data["moments"]]
            history.gone = set(data["gone"])
        return history


def _measure(state) -> Dict[int, Dict[str, int]]:
    """Chiffres de chaque royaume, en un seul passage sur les villes et les unités."""
    numbers = {k.kingdom_id: dict.fromkeys(METRICS, 0) for k in state.kingdoms}
    for kingdom in state.kingdoms:
        row = numbers[kingdom.kingdom_id]
        row[TECHS] = len(kingdom.researched)
        row[GOLD] = state.player_resources.get(kingdom.kingdom_id, {}).get("gold", 0)
    for city in state.cities:
        if city.owner in numbers:
            row = numbers[city.owner]
            row[POPULATION] += city.population
            row[CITIES] += 1
            row[LAND] += len(city.tile_ids)
    for unit in state.units:
        if unit.owner in numbers:
            numbers[unit.owner][ARMY] += unit.BASE_ATTACK * max(0, unit.hp) / unit.BASE_HP
    return {kid: {name: round(value) for name, value in row.items()}
            for kid, row in numbers.items()}


def _pack(values: List[int]) -> str:
    runs = ((value, len(list(run))) for value, run in groupby(values))
    return " ".join(f"{value}x{count}" if count > 1 else str(value) for value, count in runs)


def _unpack(text: str) -> List[int]:
    values = []
    for run in text.split():
        value, _, count = run.partition("x")
        values += [int(value)] * int(count or 1)
    return values
