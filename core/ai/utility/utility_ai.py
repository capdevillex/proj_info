"""Contrôleur de l'IA par utilité : enchaîne observation, économie et armée."""

import random
from typing import Optional

from core.ai.base_ai import BaseAI
from core.ai.diplomat import Diplomat
from core.ai.navy import play_navy
from core.ai.unrest import calm_revolt
from core.ai.utility.economy import Economy
from core.ai.utility.military import Military
from core.ai.utility.weights import resolve
from core.ai.utility.world_view import WorldView
from core.relations import friends_of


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
        self.diplomat = Diplomat(kingdom_id, self.weights["belligerence"])
        self.economy = Economy(self.view, self.weights)
        self.military = Military(self.view, self.economy, self.weights)

    def play_turn(self, state, engine) -> None:
        self.view.begin_turn(state, engine)
        self.negotiate()
        self.economy.begin_turn()
        self.economy.plan_research()
        calm_revolt(state, engine, self.kingdom_id)
        self.economy.plan_buildings()
        self.military.assess()
        self.military.emergency_garrisons()
        self.economy.plan_trade()
        idle = self.economy.play_colons()
        self.economy.spend(self.military.recruit)
        self.economy.plan_buildings()  # met en valeur les tuiles tout juste acquises
        self.military.fortify()
        self.military.play()
        play_navy(engine, self.kingdom_id, self.view.known, self.economy.income - self.economy.upkeep())
        self.view.refresh()
        for colon in idle:
            if not self.military.visit_ruin(colon):
                self.military.explore(colon)

    def negotiate(self) -> None:
        """Laisse agir le conseiller diplomatique, puis relit qui est ennemi."""
        view = self.view
        homes = [c.center_tile_id for c in view.cities]
        cities = {center: memory.owner for center, memory in view.foreign_cities.items()}
        self.diplomat.observe(
            view.state, view.engine, view.foreigners.values(), cities, view.field(homes) if homes else {}
        )
        friends = friends_of(view.state, self.kingdom_id)
        self.diplomat.plan()
        if friends_of(view.state, self.kingdom_id) != friends:
            view.forget_relations()
