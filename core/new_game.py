"""Réglages d'une nouvelle partie : royaumes, difficulté, cités-états, taille et seed de la carte."""

import random
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from config import GameConfig as gc
from core.game_state import GameState
from core.map_size import MapSize
from world.kingdom import Kingdom

MAX_RANDOM_SEED = 1000  # les seeds tirées au hasard vont de 0 à cette valeur

# Bornes de chaque réglage. Les maximums viennent des identités définies dans config.py ; la
# taille de la carte peut les abaisser, voir limits().
LIMITS = {
    "humans": (1, len(gc.HUMAN_KINGDOMS)),
    "ai_kingdoms": (0, len(gc.AI_KINGDOMS)),
    "city_states": (0, len(gc.CITY_STATE_IDENTITIES)),
}


class Difficulty(Enum):
    """Stratégie des grands royaumes IA, enregistrée avec chacun dans la sauvegarde."""

    EASY = "basic"
    MEDIUM = "advanced"
    HARD = "utility"
    NEURAL = "neural"  # réseau de neurones entraîné, voir docs/IA_neuronale.md


def limits(name: str, map_size: MapSize) -> tuple[int, int]:
    """Bornes d'un réglage sur une carte de cette taille."""
    low, high = LIMITS[name]
    return low, map_size.max_city_states if name == "city_states" else high


@dataclass(frozen=True)
class GameSettings:
    """Réglages d'une partie, à conserver pour en relancer une identique."""

    humans: int = 1
    ai_kingdoms: int = gc.AI_KINGDOM_COUNT
    city_states: int = gc.CITY_STATE_COUNT
    seed: Optional[int] = None  # None : tirée au hasard à chaque partie
    difficulty: Difficulty = Difficulty.HARD  # IA par utilité des parties existantes
    map_size: MapSize = MapSize.LARGE

    def __post_init__(self):
        # Une carte moyenne ne garde que les cités-états qu'elle peut accueillir, y compris
        # quand leur nombre vient du réglage par défaut ou de la carte précédente.
        high = limits("city_states", self.map_size)[1]
        object.__setattr__(self, "city_states", min(self.city_states, high))

    def draw_seed(self) -> int:
        """Seed de la prochaine partie."""
        if self.seed is not None:
            return self.seed
        # Jamais le générateur global : la génération de la dernière carte l'a semé
        return random.SystemRandom().randint(0, MAX_RANDOM_SEED)

    @classmethod
    def from_state(cls, state: GameState) -> "GameSettings":
        """Déduit les réglages d'une partie chargée. La seed redevient aléatoire."""
        city_states = sum(k.is_city_state for k in state.kingdoms)
        counts = {
            "humans": len(state.human_ids),
            "ai_kingdoms": sum(k.is_ai for k in state.kingdoms) - city_states,
            "city_states": city_states,
        }
        strategies = {k.ai_params.get("strategy") for k in state.kingdoms if k.is_ai and not k.is_city_state}
        # Une ancienne partie peut mélanger les stratégies ou n'en indiquer aucune.
        difficulty = next((level for level in Difficulty if strategies == {level.value}), Difficulty.HARD)
        return cls(difficulty=difficulty, map_size=MapSize.of(state.map), **{
            name: max(LIMITS[name][0], min(count, LIMITS[name][1]))
            for name, count in counts.items()
        })


def add_kingdoms(state: GameState, settings: GameSettings) -> None:
    """Ajoute à une partie neuve les autres joueurs humains, puis les royaumes IA.

    Le premier joueur existe déjà (voir GameState) et les cités-états sont créées par
    GameEngine.setup_city_states().
    """
    for kingdom_id in range(1, settings.humans):
        name, color = gc.HUMAN_KINGDOMS[kingdom_id]
        state.add_kingdom(Kingdom(kingdom_id, name, color))
    for i, (name, color, ai_params) in enumerate(gc.AI_KINGDOMS[:settings.ai_kingdoms]):
        params = {**ai_params, "strategy": settings.difficulty.value}
        if settings.difficulty is not Difficulty.HARD:
            # BasicAI et AdvancedAI ne reçoivent que les poids numériques du royaume.
            params.pop("profile", None)
        state.add_kingdom(
            Kingdom(settings.humans + i, name, color, is_ai=True, ai_params=params)
        )
