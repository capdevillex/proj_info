"""Contrôleur de l'IA par utilité : enchaîne observation, économie et armée."""

import random
from typing import Optional

from core.ai.base_ai import BaseAI
from core.ai.utility.economy import Economy
from core.ai.utility.military import Military
from core.ai.utility.weights import resolve
from core.ai.utility.world_view import WorldView


class UtilityAI(BaseAI):
    """IA de royaume qui compare toutes ses dépenses sur une même échelle de rendement.

    Paramètres lus dans params :
        profile : nom d'un profil de profiles.json (style de jeu)
        et tout poids de weights.py, qui prime sur celui du profil.
    """

    def __init__(self, kingdom_id: int, params: dict, rng: Optional[random.Random] = None):
        super().__init__(kingdom_id, dict(params or {}))
        self.rng = rng or random.Random()
        self.weights = resolve(self.params)
        self.view = WorldView(kingdom_id)
        self.economy = Economy(self.view, self.weights)
        self.military = Military(self.view, self.economy, self.weights)

    def play_turn(self, state, engine) -> None:
        self.view.begin_turn(state, engine)
        self.economy.begin_turn()
        self.economy.plan_research()
        self.economy.plan_buildings()
        self.military.assess()
        self.military.emergency_garrisons()
        self.economy.plan_trade()
        idle = self.economy.play_colons()
        self.economy.spend(self.military.recruit)
        self.economy.plan_buildings()  # met en valeur les tuiles tout juste acquises
        self.military.play()
        for colon in idle:
            self.military.explore(colon)
