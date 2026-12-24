"""
Vocabulaire du réseau : les nombres qu'il reçoit, famille de décision par famille.

Le réseau note une action à la fois. Son entrée réunit la situation du royaume (GLOBAL) et la
description de l'action (ACTIONS[famille]). Toutes les valeurs sont ramenées à l'ordre de
grandeur de 1. Ajouter, retirer ou redéfinir une entrée change FEATURE_VERSION : des poids
appris pour une autre version sont alors refusés.
"""

from typing import Dict, Sequence

import numpy as np

from world.technology import TECH_TREE

FEATURE_VERSION = 1

GLOBAL = (
    "turn", "large_map", "cities", "population", "gold", "gold_goal", "income", "net_income",
    "wood", "stone", "iron", "food", "shortage", "researched", "army", "army_per_city", "colons",
    "explored", "rivals", "wars", "threatened", "enemy_cities", "undefended_cities", "enemies",
    "war_ratio", "rival_near_victory",
)

EFFECTS = tuple(sorted({key for tech in TECH_TREE.values() for key in tech.effects}))

SPEND_KINDS = (
    "stop", "soldier", "archer", "cavalry", "artillery", "colon", "annex", "farm", "sawmill",
    "mine", "university", "fort",
)
UNIT_KINDS = (
    "hold", "strike", "city_attack", "city_guard", "approach", "frontier", "ruin", "shelter", "front",
)
DIPLO_KINDS = ("nothing", "war", "peace", "alliance", "trade", "gift")
UNIT_TYPES = ("soldier", "archer", "cavalry", "artillery", "phalanx")

ACTIONS: Dict[str, Sequence[str]] = {
    "spend": SPEND_KINDS + (
        "price", "price_share", "value", "owned", "distance", "site_value", "threatened",
    ),
    "unit": UNIT_KINDS + UNIT_TYPES + (
        "hp", "on_center", "occupying", "in_danger", "turns", "reachable", "stays", "exposure",
        "dealt", "kill", "counter", "target_armed", "target_occupier", "undefended", "defenders",
        "friends", "assigned",
    ),
    "research": EFFECTS + ("cost", "turns", "unlocks", "military", "economy", "exploration"),
    "diplo": DIPLO_KINDS + (
        "ratio", "distance", "city_state", "at_war", "allied", "near_victory", "their_cities",
        "rich",
    ),
    "site": (
        "value", "distance", "from_home", "from_foreign", "first_city", "outlook", "rank",
        "previous",
    ),
}

FAMILIES = tuple(ACTIONS)
_INDEX = {
    family: {name: len(GLOBAL) + i for i, name in enumerate(names)}
    for family, names in ACTIONS.items()
}


def input_size(family: str) -> int:
    return len(GLOBAL) + len(ACTIONS[family])


def global_vector(values: Dict[str, float]) -> np.ndarray:
    """Situation du royaume, dans l'ordre de GLOBAL ; une entrée oubliée est une erreur."""
    return np.array([values[name] for name in GLOBAL], dtype=np.float32)


def encode(family: str, situation: np.ndarray, values: Dict[str, float]) -> np.ndarray:
    """Entrée du réseau pour une action : situation puis description. Les absentes valent 0."""
    x = np.zeros(input_size(family), dtype=np.float32)
    x[:len(GLOBAL)] = situation
    index = _INDEX[family]
    for name, value in values.items():
        x[index[name]] = value
    return np.clip(x, -5.0, 5.0, out=x)
