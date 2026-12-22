"""Tests des réglages d'une nouvelle partie et des identités des royaumes."""
from itertools import combinations

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.advanced_ai import AdvancedAI
from core.ai.basic_ai import BasicAI
from core.ai.city_state_ai import CityStateAI
from core.ai.factory import register_controllers
from core.ai.utility import UtilityAI
from core.game_engine import GameEngine
from core.game_state import GameState
from core.new_game import LIMITS, MAX_RANDOM_SEED, Difficulty, GameSettings, add_kingdoms
from core.persistence import load_game, save_game
from world.kingdom import Kingdom

# Écart CIELAB en dessous duquel deux couleurs de royaume se confondent sur la carte
MIN_COLOR_DISTANCE = 30


def _lab(color):
    """Convertit une couleur sRGB (0 à 255) en CIELAB."""
    linear = [
        ((c / 255 + 0.055) / 1.055) ** 2.4 if c > 10 else c / 255 / 12.92 for c in color
    ]
    matrix = ((0.4124, 0.3576, 0.1805), (0.2126, 0.7152, 0.0722), (0.0193, 0.1192, 0.9505))
    white = (0.9505, 1.0, 1.089)
    x, y, z = (
        (t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116)
        for t in (sum(m * v for m, v in zip(row, linear)) / w for row, w in zip(matrix, white))
    )
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def test_every_kingdom_color_is_distinct():
    colors = {name: color for name, color, *_ in gc.HUMAN_KINGDOMS + gc.AI_KINGDOMS}
    colors |= dict(gc.CITY_STATE_IDENTITIES)
    assert len(colors) == sum(high for _, high in LIMITS.values())
    for a, b in combinations(colors, 2):
        distance = sum((p - q) ** 2 for p, q in zip(_lab(colors[a]), _lab(colors[b]))) ** 0.5
        assert distance >= MIN_COLOR_DISTANCE, (a, b)


def test_default_settings_are_the_usual_game():
    state = make_state(make_grid_map(3, 3))
    add_kingdoms(state, GameSettings())
    assert [(k.kingdom_id, k.name, k.is_ai) for k in state.kingdoms] == [
        (0, "Joueur 1", False), (1, "Barbares", True), (2, "Marchands", True)
    ]
    assert GameSettings().city_states == 3


def test_humans_come_first_in_the_turn_order():
    state = make_state(make_grid_map(3, 3))
    add_kingdoms(state, GameSettings(humans=3, ai_kingdoms=1))
    assert state.turn_order == [0, 1, 2, 3]
    assert state.human_ids == [0, 1, 2]
    assert state.get_kingdom(3).name == "Barbares"


def test_seed():
    assert GameSettings(seed=0).draw_seed() == 0
    assert 0 <= GameSettings().draw_seed() <= MAX_RANDOM_SEED


def test_settings_of_a_loaded_game():
    state = make_state(make_grid_map(3, 3))
    settings = GameSettings(humans=2, ai_kingdoms=3, city_states=0)
    add_kingdoms(state, settings)
    assert GameSettings.from_state(state) == settings


@pytest.mark.parametrize("level, controller", [
    (Difficulty.EASY, BasicAI),
    (Difficulty.MEDIUM, AdvancedAI),
    (Difficulty.HARD, UtilityAI),
])
def test_difficulty_survives_reload_and_controls_all_rivals(level, controller, tmp_path):
    settings = GameSettings(ai_kingdoms=2, city_states=1, difficulty=level)
    state = GameState(60, 40, 7, tile_area=35, log=False)
    add_kingdoms(state, settings)
    state.add_kingdom(Kingdom(3, "Raguse", (200, 160, 60), is_ai=True, is_city_state=True))
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    loaded = load_game(path)
    assert GameSettings.from_state(loaded) == settings
    engine = GameEngine(loaded)
    register_controllers(engine)
    assert {kid: type(ai) for kid, ai in engine._ai_controllers.items()} == {
        1: controller, 2: controller, 3: CityStateAI,
    }


@pytest.mark.parametrize("level", Difficulty)
def test_only_medium_and_hard_kingdoms_plan_research(level):
    state = make_state(make_grid_map(6, 6))
    add_kingdoms(state, GameSettings(ai_kingdoms=1, difficulty=level))
    add_city(state, 1, 0)
    engine = GameEngine(state)
    register_controllers(engine)
    engine.end_turn()
    assert (state.get_kingdom(1).current_research is not None) == (level is not Difficulty.EASY)


def test_the_largest_game_fits_on_the_map():
    """Tous les royaumes reçoivent un départ distant des autres, sur une carte de taille réelle."""
    state = GameState(gc.WIDTH, gc.HEIGHT, 555, tile_area=gc.TILE_AVG_AREA, log=False)
    settings = GameSettings(**{name: high for name, (_, high) in LIMITS.items()})
    add_kingdoms(state, settings)
    engine = GameEngine(state)
    engine.setup_start_units()
    great = [k.kingdom_id for k in state.kingdoms]
    assert [u.owner for u in state.units] == great
    starts = [u.tile_id for u in state.units]
    assert min(state.map.dist(a, b) for a, b in combinations(starts, 2)) >= 8
    assert len(engine.setup_city_states(settings.city_states)) == settings.city_states
