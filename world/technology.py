"""
Arbre technologique : définition des technologies et lecture de leurs effets.

Chaque effet est un bonus additif identifié par une clé ; les bonus de toutes les
technologies acquises d'un royaume s'additionnent. Clés utilisées :

    farm_food_bonus      nourriture supplémentaire par Ferme
    sawmill_wood_bonus   bois supplémentaire par Scierie
    mine_stone_bonus     pierre supplémentaire par Mine
    city_gold_bonus      or supplémentaire par ville
    growth_bonus         accélération de la croissance des villes (0.5 = +50 %)
    science_bonus        multiplicateur de science (0.25 = +25 %)
    attack_bonus         multiplicateur d'attaque des unités
    naval_attack_bonus   bonus d'attaque réservé aux bateaux
    defense_bonus        multiplicateur de défense des unités
    supply_range_bonus   tuiles supplémentaires de portée du ravitaillement
    movement_bonus       points de mouvement supplémentaires
    vision_bonus         tuiles de vision supplémentaires pour les unités
    phalanx              permet de former des phalanges (core/systems/formation.py)
    field_healing        les troupes ravitaillées se soignent aussi hors des villes
    city_radius_bonus    tuiles supplémentaires entre une ville et ce qu'elle peut annexer
    partner_vision       montre les villes des alliés et des partenaires commerciaux
"""

from dataclasses import dataclass, field
from typing import Dict, Tuple

BRANCHES = ("Militaire", "Économie", "Exploration")


@dataclass(frozen=True)
class Technology:
    """Une technologie de l'arbre, immuable et partagée par tous les royaumes."""

    id: str
    name: str
    branch: str  # une valeur de BRANCHES
    cost: int  # science à accumuler
    prerequisites: Tuple[str, ...]
    description: str
    effects: Dict[str, float] = field(default_factory=dict)


_TECHNOLOGIES = [
    # Économie
    Technology(
        "agriculture", "Agriculture", "Économie", 15, (),
        "+1 nourriture par Ferme", {"farm_food_bonus": 1},
    ),
    Technology(
        "outillage", "Outillage", "Économie", 20, (),
        "+1 bois par Scierie et +1 pierre par Mine",
        {"sawmill_wood_bonus": 1, "mine_stone_bonus": 1},
    ),
    Technology(
        "ecriture", "Écriture", "Économie", 30, (),
        "+25 % de science", {"science_bonus": 0.25},
    ),
    Technology(
        "monnaie", "Monnaie", "Économie", 70, ("outillage",),
        "+2 or par ville", {"city_gold_bonus": 2},
    ),
    Technology(
        "irrigation", "Irrigation", "Économie", 200, ("agriculture",),
        "Croissance des villes 50 % plus rapide", {"growth_bonus": 0.5},
    ),
    Technology(
        "urbanisme", "Urbanisme", "Économie", 300, ("monnaie",),
        "Vos villes s'étendent 1 tuile plus loin de leur centre", {"city_radius_bonus": 1},
    ),
    Technology(
        "philosophie", "Philosophie", "Économie", 900, ("ecriture", "monnaie"),
        "+50 % de science", {"science_bonus": 0.5},
    ),
    Technology(
        "astronomie", "Astronomie", "Économie", 300, ("navigation",),
        "+10 % de science", {"science_bonus": 0.10},
    ),
    # Militaire
    Technology(
        "forge", "Forge", "Militaire", 25, (),
        "+10 % d'attaque", {"attack_bonus": 0.10},
    ),
    Technology(
        "phalange", "Phalange", "Militaire", 150, ("forge",),
        "Trois soldats voisins peuvent former une phalange, lente mais très solide",
        {"phalanx": 1},
    ),
    Technology(
        "armures", "Armures", "Militaire", 250, ("forge",),
        "+15 % de défense", {"defense_bonus": 0.15},
    ),
    Technology(
        "tactique", "Tactique", "Militaire", 2200, ("armures", "ecriture"),
        "+15 % d'attaque", {"attack_bonus": 0.15},
    ),
    Technology(
        "intendance", "Intendance", "Militaire", 350, ("armures",),
        "+1 tuile de portée du ravitaillement et +10 % de défense",
        {"supply_range_bonus": 1, "defense_bonus": 0.10},
    ),
    Technology(
        "medecine", "Médecine", "Militaire", 400, ("irrigation",),
        "Vos troupes se soignent partout où elles sont ravitaillées, à terre",
        {"field_healing": 1},
    ),
    # Exploration
    Technology(
        "cartographie", "Cartographie", "Exploration", 20, (),
        "+1 tuile de vision pour les unités", {"vision_bonus": 1},
    ),
    Technology(
        "ambassades", "Ambassades", "Exploration", 50, (),
        "Vous voyez les villes de vos alliés, protégés et partenaires commerciaux",
        {"partner_vision": 1},
    ),
    Technology(
        "navigation", "Navigation", "Exploration", 100, ("cartographie",),
        "+1 tuile de vision pour toutes les unités et +20 % d'attaque pour les bateaux",
        {"vision_bonus": 1, "naval_attack_bonus": 0.20},
    ),
    Technology(
        "equitation", "Équitation", "Exploration", 300, ("cartographie",),
        "+1 point de mouvement", {"movement_bonus": 1},
    ),
    Technology(
        "logistique", "Logistique", "Exploration", 1900, ("equitation", "monnaie"),
        "+1 point de mouvement", {"movement_bonus": 1},
    ),
]

TECH_TREE: Dict[str, Technology] = {tech.id: tech for tech in _TECHNOLOGIES}


def sum_effects(researched, key: str, default: float = 0.0) -> float:
    """
    Additionne à `default` les bonus `key` des technologies acquises.

    Un multiplicateur s'obtient avec default=1.0, un bonus fixe avec default=0.
    """
    return default + sum(
        TECH_TREE[tech_id].effects.get(key, 0) for tech_id in researched if tech_id in TECH_TREE
    )


def kingdom_effect(state, kingdom_id: int, key: str, default: float = 0.0) -> float:
    """
    Comme sum_effects, à partir de l'état du jeu et de l'ID du royaume.

    Retourne `default` si l'état ne gère pas de royaumes ou si celui-ci est inconnu
    (unités ennemies placées à la main, par exemple).
    """
    for kingdom in getattr(state, "kingdoms", ()):
        if kingdom.kingdom_id == kingdom_id:
            return sum_effects(kingdom.researched, key, default)
    return default
