"""Création des contrôleurs IA à partir des royaumes d'une partie."""

import random
from typing import Optional

from core.ai.advanced_ai import AdvancedAI
from core.ai.base_ai import BaseAI
from core.ai.basic_ai import BasicAI
from core.ai.city_state_ai import CityStateAI

# Stratégies choisies par la clé "strategy" de ai_params. Cette clé suit le royaume dans
# la sauvegarde ; sans elle (anciennes parties), un royaume joue AdvancedAI.
AI_CLASSES = {
    "advanced": AdvancedAI,
    "basic": BasicAI,
    "city_state": CityStateAI,
}


def create_ai(kingdom, rng: Optional[random.Random] = None) -> BaseAI:
    """Instancie l'IA adaptée à un royaume.

    Une stratégie inconnue (sauvegarde d'une autre version) se rabat sur AdvancedAI.
    """
    default = "city_state" if kingdom.is_city_state else "advanced"
    cls = AI_CLASSES.get(kingdom.ai_params.get("strategy", default), AdvancedAI)
    return cls(kingdom.kingdom_id, kingdom.ai_params, rng=rng)


def register_controllers(engine, rng: Optional[random.Random] = None) -> None:
    """Enregistre un contrôleur pour chaque royaume IA de la partie.

    À appeler sur tout GameEngine neuf, à la création comme au chargement d'une partie :
    les contrôleurs ne sont pas sauvegardés, ils se déduisent des royaumes.
    """
    for kingdom in engine.state.kingdoms:
        if kingdom.is_ai:
            engine.register_ai(create_ai(kingdom, rng))
