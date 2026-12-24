"""Une partie chargée continue comme si elle n'avait pas été interrompue (core/ai/recall.py)."""
import json

import pytest

from config import GameConfig as gc
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import Difficulty, GameSettings, add_kingdoms
from core.persistence import load_game, save_game, serialize
from world.city import City
from world.unit import Unit


def all_ai_game(seed: int, difficulty: Difficulty) -> GameEngine:
    """Partie sur carte moyenne où tous les royaumes sont joués par des IA."""
    settings = GameSettings(ai_kingdoms=3, city_states=2, seed=seed, difficulty=difficulty,
                            map_size=MapSize.MEDIUM)
    state = GameState(*settings.map_size.dimensions, seed, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    player = state.get_kingdom(0)
    player.is_ai, player.ai_params = True, {"strategy": difficulty.value}
    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    engine.setup_ruins()
    register_controllers(engine)
    return engine


def rounds(engine, number: int) -> list:
    """Parties telles que sauvegardées à la fin de chacun des tours suivants."""
    states = []
    for _ in range(number):
        engine.end_turn()
        states.append(json.loads(json.dumps(serialize(engine.state))))
    return states


@pytest.mark.parametrize("difficulty, seed, start", [
    (Difficulty.MEDIUM, 1, 30),  # diverge sans la mémoire des IA
    (Difficulty.HARD, 1, 25),  # diverge avec des coûts de trajet périmés
    (Difficulty.NEURAL, 1, 25),
    (Difficulty.NEURAL, 2, 40),
])
def test_a_loaded_game_goes_on_as_an_uninterrupted_one(difficulty, seed, start, tmp_path):
    engine = all_ai_game(seed, difficulty)
    for _ in range(start):
        engine.end_turn()
    path = tmp_path / "partie.json"
    save_game(engine.state, path)
    uninterrupted = rounds(engine, 6)

    Unit._unit_counter = City._next_id = 0  # comme dans un jeu relancé
    loaded = GameEngine(load_game(path))
    register_controllers(loaded)
    for turn, (expected, got) in enumerate(zip(uninterrupted, rounds(loaded, 6)), start=1):
        differing = [key for key in expected if expected[key] != got[key]]
        assert not differing, f"tour +{turn}"
