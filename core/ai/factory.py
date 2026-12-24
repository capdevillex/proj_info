"""Création des contrôleurs IA à partir des royaumes d'une partie."""

import random
from typing import Optional

from core.ai.advanced_ai import AdvancedAI
from core.ai.base_ai import BaseAI
from core.ai.basic_ai import BasicAI
from core.ai.city_state_ai import CityStateAI
from core.ai.neural import NeuralAI
from core.ai.neural.network import default_network
from core.ai.utility import UtilityAI

# Stratégies choisies par la clé "strategy" de ai_params. Cette clé suit le royaume dans
# la sauvegarde ; sans elle (anciennes parties), un royaume joue DEFAULT_STRATEGY.
AI_CLASSES = {
    "advanced": AdvancedAI,
    "basic": BasicAI,
    "city_state": CityStateAI,
    "neural": NeuralAI,
    "utility": UtilityAI,
}
DEFAULT_STRATEGY = "utility"


def create_ai(kingdom, rng: Optional[random.Random] = None) -> BaseAI:
    """Instancie l'IA adaptée à un royaume.

    Une stratégie inconnue (sauvegarde d'une autre version) se rabat sur DEFAULT_STRATEGY,
    de même que l'IA neuronale sans poids utilisables (fichier absent ou d'une autre version).
    """
    params = dict(kingdom.ai_params)
    # Retirée des poids : une IA peut supposer qu'ils sont tous numériques
    strategy = params.pop("strategy", "city_state" if kingdom.is_city_state else DEFAULT_STRATEGY)
    ai_class = AI_CLASSES.get(strategy, AI_CLASSES[DEFAULT_STRATEGY])
    if ai_class is NeuralAI and default_network() is None:
        ai_class = AI_CLASSES[DEFAULT_STRATEGY]
    return ai_class(kingdom.kingdom_id, params, rng=rng)


def register_controllers(engine, rng: Optional[random.Random] = None) -> None:
    """Enregistre un contrôleur pour chaque royaume IA de la partie.

    À appeler sur tout GameEngine neuf, à la création comme au chargement d'une partie :
    les contrôleurs ne sont pas sauvegardés, ils se déduisent des royaumes.
    """
    rng = rng or getattr(engine.state, "rng", None)  # les IA tirent dans le hasard de la partie
    for kingdom in engine.state.kingdoms:
        if kingdom.is_ai:
            engine.register_ai(create_ai(kingdom, rng))
