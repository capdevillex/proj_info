"""Création des contrôleurs IA à partir des royaumes d'une partie."""

import random
from typing import Optional

from core.ai.advanced_ai import AdvancedAI
from core.ai.base_ai import BaseAI
from core.ai.city_state_ai import CityStateAI


def create_ai(kingdom, rng: Optional[random.Random] = None) -> BaseAI:
    """Instancie l'IA adaptée à un royaume."""
    cls = CityStateAI if kingdom.is_city_state else AdvancedAI
    return cls(kingdom.kingdom_id, kingdom.ai_params, rng=rng)


def register_controllers(engine, rng: Optional[random.Random] = None) -> None:
    """Enregistre un contrôleur pour chaque royaume IA de la partie.

    À appeler sur tout GameEngine neuf, à la création comme au chargement d'une partie :
    les contrôleurs ne sont pas sauvegardés, ils se déduisent des royaumes.
    """
    for kingdom in engine.state.kingdoms:
        if kingdom.is_ai:
            engine.register_ai(create_ai(kingdom, rng))
