"""
Raisonnement stratégique des IA : phase de jeu, poids de décision et recherche.

Fonctions pures : elles reçoivent un bilan du royaume et ne touchent ni à l'état du jeu
ni au moteur, ce qui les rend utilisables par toutes les IA.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

from core.systems.research import Research
from world.kingdom import Kingdom
from world.technology import TECH_TREE, Technology


class Phase(Enum):
    """Étape du développement d'un royaume."""

    EARLY = "début"  # expansion
    MID = "milieu"  # économie
    LATE = "fin"  # militaire et victoire


@dataclass(frozen=True)
class Situation:
    """Bilan d'un royaume, limité à ce qu'il sait."""

    cities: int
    city_target: int  # villes visées
    can_expand: bool  # un site de ville est accessible, ou un colon est en route
    gold_income: float  # revenus bruts par tour
    techs: int
    army_power: float  # puissance de l'armée du royaume
    enemy_power: float  # puissance des armées étrangères vues récemment
    threatened: float  # part des villes menacées, dans [0, 1]


# Passage en fin de partie : l'un de ces seuils de développement suffit
LATE_GOLD_INCOME = 45
LATE_TECHS = 10
# Une petite économie ne reste pas indéfiniment en phase d'expansion faute de place
EARLY_MIN_CITIES = 2

# Multiplicateurs des poids de décision selon la phase
PHASE_FACTORS = {
    Phase.EARLY: {"aggression": 0.6, "exploration": 1.3, "expansion": 1.5, "defense": 0.8},
    Phase.MID: {"aggression": 0.9, "exploration": 0.9, "expansion": 1.0, "defense": 1.0},
    Phase.LATE: {"aggression": 1.5, "exploration": 0.7, "expansion": 0.8, "defense": 1.0},
}
ADVANTAGE_AGGRESSION = 0.3  # agressivité gagnée avec une armée deux fois supérieure
WEAKNESS_DEFENSE = 0.3  # défense gagnée face à une armée deux fois supérieure
THREAT_DEFENSE = 0.5  # défense gagnée quand toutes les villes sont menacées

# Intérêt d'un effet technologique, par unité d'effet
EFFECT_VALUES = {
    "farm_food_bonus": 25,
    "sawmill_wood_bonus": 4,
    "mine_stone_bonus": 4,
    "city_gold_bonus": 40,
    "growth_bonus": 50,
    "science_bonus": 120,
    "attack_bonus": 400,
    "naval_attack_bonus": 40,
    "defense_bonus": 200,
    "supply_range_bonus": 15,
    "movement_bonus": 40,
    "vision_bonus": 12,
    "phalanx": 30,
    "field_healing": 40,
    "city_radius_bonus": 30,
    "partner_vision": 8,
}
BRANCH_FACTORS = {
    Phase.EARLY: {"Économie": 1.5, "Militaire": 0.5, "Exploration": 1.0},
    Phase.MID: {"Économie": 1.5, "Militaire": 0.8, "Exploration": 0.7},
    Phase.LATE: {"Économie": 0.8, "Militaire": 1.6, "Exploration": 0.8},
}


def phase_of(situation: Situation) -> Phase:
    """Déduit la phase de l'état du royaume, sans regarder le numéro du tour."""
    if situation.gold_income >= LATE_GOLD_INCOME or situation.techs >= LATE_TECHS:
        return Phase.LATE
    if situation.cities < EARLY_MIN_CITIES:
        return Phase.EARLY
    if situation.can_expand and situation.cities < situation.city_target:
        return Phase.EARLY
    return Phase.MID


def adapt_params(base: Dict[str, float], situation: Situation, phase: Phase) -> Dict[str, float]:
    """Pondère les poids de décision selon la phase, le rapport de force et les menaces."""
    params = {key: value * PHASE_FACTORS[phase].get(key, 1.0) for key, value in base.items()}

    # Dans [-1, 1] : 0 à égalité, +/-1 dès qu'un camp est deux fois plus fort que l'autre
    if situation.enemy_power > 0:
        ratio = (situation.army_power + 1) / (situation.enemy_power + 1)
        advantage = min(1.0, ratio - 1) if ratio >= 1 else -min(1.0, 1 / ratio - 1)
        if advantage > 0:
            params["aggression"] += ADVANTAGE_AGGRESSION * advantage
        else:
            params["aggression"] += ADVANTAGE_AGGRESSION * advantage / 2
            params["defense"] -= WEAKNESS_DEFENSE * advantage

    params["defense"] += THREAT_DEFENSE * situation.threatened
    return {key: min(1.0, max(0.0, value)) for key, value in params.items()}


def choose_technology(kingdom: Kingdom, phase: Phase, params: Dict[str, float]) -> Optional[str]:
    """Prochaine technologie à rechercher, ou None si l'arbre est terminé.

    Vise l'objectif de meilleur rapport intérêt / coût, prérequis manquants compris, et
    retourne la première étape disponible de cette chaîne.
    """
    best, best_score = None, -1.0
    for goal in TECH_TREE.values():
        if goal.id in kingdom.researched:
            continue
        chain = _missing_chain(kingdom, goal)
        interest = sum(_interest(tech, phase, params) for tech in chain)
        score = interest / sum(tech.cost for tech in chain)
        if score > best_score:
            best, best_score = chain, score
    if best is None:
        return None
    ready = [tech for tech in best if Research.can_research(kingdom, tech.id)]
    return min(ready, key=lambda tech: tech.cost).id if ready else None


def _missing_chain(kingdom: Kingdom, goal: Technology) -> List[Technology]:
    """La technologie visée et tous ses prérequis non acquis, sans doublon."""
    chain, stack = {}, [goal.id]
    while stack:
        tech = TECH_TREE[stack.pop()]
        if tech.id not in kingdom.researched and tech.id not in chain:
            chain[tech.id] = tech
            stack.extend(tech.prerequisites)
    return list(chain.values())


def _interest(tech: Technology, phase: Phase, params: Dict[str, float]) -> float:
    """Intérêt d'une technologie pour un royaume de ce caractère, dans cette phase."""
    taste = {
        "Économie": 1.0,
        "Militaire": 0.5 + max(params["aggression"], params["defense"]),
        "Exploration": 0.5 + params["exploration"],
    }.get(tech.branch, 1.0)
    value = sum(EFFECT_VALUES.get(key, 0) * amount for key, amount in tech.effects.items())
    return value * taste * BRANCH_FACTORS[phase].get(tech.branch, 1.0)
