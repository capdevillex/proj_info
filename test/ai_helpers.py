"""Helpers des tests du moteur et des IA : GameState réel posé sur une petite carte fictive."""
from collections import deque
from unittest.mock import patch

from core.relations import Status
from core.game_state import GameState
from helpers import MockMap, make_tile
from world.biome import Biome
from world.kingdom import Kingdom


class GraphMap(MockMap):
    """MockMap avec la distance en tuiles de la vraie Map."""

    def dist(self, a, b):
        seen, queue = {a}, deque([(a, 0)])
        while queue:
            current, d = queue.popleft()
            if current == b:
                return d
            for n in self.tiles[current].neighbors:
                if n not in seen:
                    seen.add(n)
                    queue.append((n, d + 1))
        return float("inf")


def make_grid_map(width: int, height: int, water=()) -> GraphMap:
    """Grille width x height en 4-voisinage ; la tuile (x, y) a pour id y * width + x."""
    tiles = {}
    for y in range(height):
        for x in range(width):
            tid = y * width + x
            biome = Biome.WATER if tid in water else Biome.PLAIN
            tiles[tid] = make_tile(tid, cells=[(x, y)], biome=biome)
            if x > 0:
                tiles[tid].neighbors.add(tid - 1)
                tiles[tid - 1].neighbors.add(tid)
            if y > 0:
                tiles[tid].neighbors.add(tid - width)
                tiles[tid - width].neighbors.add(tid)
    map_ = GraphMap(tiles)
    map_.width, map_.height = width, height
    return map_


def make_state(map_, ai_kingdoms: int = 0, **ai_params) -> GameState:
    """GameState réel sur map_, avec ai_kingdoms royaumes IA (ids 1, 2, ...).

    Les royaumes y sont en guerre, contrairement à une partie neuve : la plupart des tests
    portent sur le combat et les manœuvres contre un ennemi."""
    with patch("core.game_state.Map", return_value=map_):
        state = GameState(10, 10, 42, 5, False)
    state.diplomacy.default = Status.WAR
    for kid in range(1, ai_kingdoms + 1):
        state.add_kingdom(
            Kingdom(kid, f"IA {kid}", (0, 0, 0), is_ai=True, ai_params=dict(ai_params))
        )
    return state


def add_city(state, owner: int, center: int, tiles=()):
    """Ajoute directement une ville au territoire donné, sans passer par un colon."""
    from world.city import City

    city = City(f"Ville {center}", owner, center, state)
    city.tile_ids.update(tiles)
    state.add_city(city)
    return city


def make_advanced_game(map_, **params):
    """Partie avec un seul royaume IA (id 1) contrôlé par AdvancedAI : (moteur, ia)."""
    import random

    from core.ai.advanced_ai import AdvancedAI
    from core.game_engine import GameEngine

    engine = GameEngine(make_state(map_, ai_kingdoms=1))
    ai = AdvancedAI(1, params, rng=random.Random(0))
    engine.register_ai(ai)
    return engine, ai


def discover_all(engine, kingdom_id: int = 1) -> None:
    """Fait découvrir toute la carte à un royaume."""
    engine.state.kingdom_discovered[kingdom_id] = (1 << len(engine.state.map.tiles)) - 1
