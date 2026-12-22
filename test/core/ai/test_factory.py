"""Tests du choix de l'IA d'un royaume."""
import pytest

from ai_helpers import make_grid_map, make_state
from config import GameConfig as gc
from core.ai import factory
from core.ai.basic_ai import BasicAI
from core.ai.city_state_ai import CityStateAI
from core.ai.factory import create_ai
from core.ai.utility import UtilityAI
from core.ai.utility.weights import load_profiles
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from world.kingdom import Kingdom
from world.unit import UnitType


class OtherAI(BasicAI):
    pass


@pytest.fixture(autouse=True)
def other_strategy(monkeypatch):
    monkeypatch.setitem(factory.AI_CLASSES, "autre", OtherAI)


def make_kingdom(**changes):
    return Kingdom(1, "IA", (0, 0, 0), is_ai=True, **changes)


def test_strategy_key_selects_the_class():
    ai = create_ai(make_kingdom(ai_params={"strategy": "autre", "aggression": 1.0}))
    assert type(ai) is OtherAI
    assert ai.params["aggression"] == 1.0
    assert "strategy" not in ai.params  # les poids restent tous numériques


@pytest.mark.parametrize("params", [{}, {"strategy": "disparue"}])
def test_missing_or_unknown_strategy_falls_back(params):
    assert type(create_ai(make_kingdom(ai_params=params))) is UtilityAI


def test_city_state_default():
    assert type(create_ai(make_kingdom(is_city_state=True))) is CityStateAI


def test_an_old_save_without_strategy_still_plays(tmp_path, monkeypatch):
    """Les anciennes parties ne portent que les poids de BasicAI : l'IA par défaut les ignore."""
    old = {"aggression": 0.8, "exploration": 0.5, "expansion": 0.3, "defense": 0.2}
    state = make_state(make_grid_map(4, 4), ai_kingdoms=1, **old)
    state.map.serialize = lambda: dict(width=1, height=1, seed=1, avg_cells_per_tile=1)
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    monkeypatch.setattr("core.game_state.Map", lambda *a, **k: make_grid_map(4, 4))
    loaded = load_game(path)
    assert loaded.get_kingdom(1).ai_params == old
    engine = GameEngine(loaded)
    if 1 not in engine._ai_controllers:
        factory.register_controllers(engine)
    engine.spawn_unit(UnitType.COLON, 5, owner=1)
    for _ in range(3):
        engine.end_turn()
    assert type(engine._ai_controllers[1]) is UtilityAI
    assert loaded.get_cities_by_owner(1)


def test_every_ai_kingdom_has_a_known_strategy_and_profile():
    for name, _, params in gc.AI_KINGDOMS:
        ai = create_ai(make_kingdom(ai_params=dict(params)))
        assert type(ai) is factory.AI_CLASSES[params["strategy"]], name
        assert params["profile"] in load_profiles(), name


def test_strategy_survives_a_save(tmp_path, monkeypatch):
    state = make_state(make_grid_map(4, 4), ai_kingdoms=1, strategy="autre")
    state.map.serialize = lambda: dict(width=1, height=1, seed=1, avg_cells_per_tile=1)
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    monkeypatch.setattr("core.game_state.Map", lambda *a, **k: make_grid_map(4, 4))
    assert type(create_ai(load_game(path).get_kingdom(1))) is OtherAI
