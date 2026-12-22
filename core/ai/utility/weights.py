"""
Poids de décision de UtilityAI : signification, bornes et profils.

Les valeurs réglées sont dans profiles.json, écrit par tools/ai_tune.py ; ce module en est
la documentation et garantit qu'un poids absent garde une valeur sensée.
"""

import json
from pathlib import Path
from typing import Dict, NamedTuple

from config import GameConfig as gc

PROFILES_PATH = Path(__file__).with_name("profiles.json")
DEFAULT_PROFILE = "equilibre"


class Weight(NamedTuple):
    """Poids réglable : valeur par défaut, bornes et type."""

    default: float
    low: float
    high: float
    integer: bool = False


WEIGHTS: Dict[str, Weight] = {
    # Expansion
    # Distance minimale entre deux villes, en tuiles ; celle des règles du jeu est un plancher
    "spacing": Weight(gc.CITY_MIN_SPACING, gc.CITY_MIN_SPACING, gc.CITY_MIN_SPACING + 4, True),
    "colon_bias": Weight(1.0, 0.2, 4.0),  # intérêt d'une nouvelle ville face aux autres dépenses
    "max_colons": Weight(2, 1, 6, True),  # colons en route en même temps
    "site_horizon": Weight(30, 15, 60, True),  # tours anticipés pour choisir la première ville
    # Économie
    "tile_bias": Weight(1.0, 0.2, 4.0),  # intérêt d'une tuile face aux autres dépenses
    "material_bias": Weight(1.0, 0.2, 4.0),  # intérêt du bois et de la pierre quand ils manquent
    "food_horizon": Weight(8, 2, 16),  # habitants de marge au-delà desquels la nourriture n'intéresse plus
    "science_floor": Weight(0, 0, 150, True),  # revenus réservés à la croissance avant toute Université
    "science_share": Weight(0.5, 0.0, 1.0),  # part du reste des revenus consacrée aux Universités
    # Tours restants avant la victoire par la richesse à partir desquels épargner prime ; 0 : jamais
    "wealth_horizon": Weight(22, 0, 60, True),
    # Armée
    "army_share": Weight(0.3, 0.0, 0.9),  # part des revenus consacrée à l'entretien des troupes
    "army_urgency": Weight(0.15, 0.02, 0.8),  # intérêt d'une recrue quand l'armée est vide
    "garrison": Weight(0.5, 0.0, 1.0),  # part des villes gardées une fois un rival rencontré
    # Distance, en tuiles, d'une ville ennemie connue sous laquelle fortifier une ville gardée ; 0 : jamais
    "fort_radius": Weight(8, 0, 14, True),
    "scouts": Weight(1, 0, 4, True),  # unités en exploration
    "archer_share": Weight(0.6, 0.0, 1.0),  # part d'archers dans l'armée de campagne
    "cavalry_share": Weight(0.0, 0.0, 1.0),
    "artillery_share": Weight(0.12, 0.0, 1.0),  # perce les forts ; au-delà, elle n'apporte rien de plus
    "caution": Weight(0.3, 0.0, 2.0),  # poids des dégâts subis face aux dégâts infligés
    "assault_ratio": Weight(1.5, 0.0, 4.0),  # supériorité exigée pour assiéger ; 0 : chacun pour soi
    "raid_turns": Weight(8, 0, 16),  # trajet accepté pour prendre une ville sans défense
    # Diplomatie
    "belligerence": Weight(0.5, 0.0, 1.0),  # goût de la guerre ; 0 : cherche la paix avec tous
    # Recherche
    "military_tech": Weight(1.0, 0.1, 4.0),
    "exploration_tech": Weight(1.0, 0.1, 4.0),
}


def load_profiles(path: Path = PROFILES_PATH) -> Dict[str, dict]:
    """Profils disponibles : {nom: {"description", "style", "regle"}}.

    "style" contient les poids imposés qui font le caractère du profil, "regle" ceux que
    tools/ai_tune.py a trouvés en respectant ce style.
    """
    return json.loads(path.read_text(encoding="utf-8"))


def resolve(params: dict) -> Dict[str, float]:
    """Poids complets d'un royaume : défauts, puis profil, puis réglages explicites.

    Un profil inconnu (sauvegarde d'une autre version) se rabat sur le profil par défaut.
    """
    profiles = load_profiles()
    profile = profiles.get(params.get("profile", DEFAULT_PROFILE), profiles[DEFAULT_PROFILE])
    weights = {name: weight.default for name, weight in WEIGHTS.items()}
    for source in (profile["regle"], profile["style"], params):
        weights.update({k: v for k, v in source.items() if k in WEIGHTS})
    return weights
