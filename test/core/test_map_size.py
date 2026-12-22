"""Tests des tailles de carte : dimensions, cités-états, départs, sauvegarde."""
import json
from dataclasses import replace

import pytest

from ai_helpers import make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import LIMITS, GameSettings, add_kingdoms, limits
from core.persistence import load_game, save_game
from core.placement import land_masses, viable_start_tiles


@pytest.fixture
def small_sizes(monkeypatch):
    """Réduit les deux cartes, dont la génération prend plusieurs secondes."""
    for name, value in (("WIDTH", 80), ("HEIGHT", 60), ("MEDIUM_WIDTH", 60), ("MEDIUM_HEIGHT", 40)):
        monkeypatch.setattr(gc, name, value)


def _state(settings, seed=7):
    state = GameState(*settings.map_size.dimensions, seed, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    GameEngine(state).setup_city_states(settings.city_states)
    return state


def test_large_is_the_default_and_keeps_the_usual_dimensions():
    assert GameSettings().map_size is MapSize.LARGE
    assert MapSize.LARGE.dimensions == (gc.WIDTH, gc.HEIGHT) == (444, 250)
    assert GameSettings().city_states == gc.CITY_STATE_COUNT
    assert limits("city_states", MapSize.LARGE) == LIMITS["city_states"]
    assert MapSize.LARGE.start_min_landmass == gc.START_MIN_LANDMASS


def test_medium_is_smaller_with_the_same_shape():
    (width, height), (large_width, large_height) = (size.dimensions for size in MapSize)
    assert 0.5 <= width * height / (large_width * large_height) <= 0.67
    assert width / height == pytest.approx(large_width / large_height, abs=0.01)


def test_medium_never_has_more_than_two_city_states():
    assert limits("city_states", MapSize.MEDIUM) == (0, 2)
    assert GameSettings(map_size=MapSize.MEDIUM).city_states == 2
    assert GameSettings(map_size=MapSize.MEDIUM, city_states=1).city_states == 1
    assert replace(GameSettings(city_states=6), map_size=MapSize.MEDIUM).city_states == 2


def test_other_limits_do_not_depend_on_the_size():
    for name in ("humans", "ai_kingdoms"):
        assert limits(name, MapSize.MEDIUM) == limits(name, MapSize.LARGE) == LIMITS[name]


def test_smaller_lands_welcome_kingdoms_on_a_medium_map(monkeypatch):
    """Une masse de 210 tuiles suffit sur la carte moyenne, pas sur la grande."""
    size = 24
    water = {y * size + x for y in range(size) for x in (14, *range(23, 24))}
    map_ = make_grid_map(size, size, water=water)
    masses = land_masses(map_)
    assert len(masses[0]) == 14 * size > 300 > len(masses[1]) == 8 * size

    monkeypatch.setattr(gc, "MEDIUM_START_MIN_LANDMASS", 8 * size)
    assert set(viable_start_tiles(map_)) <= masses[0]
    monkeypatch.setattr(gc, "MEDIUM_WIDTH", map_.width)
    monkeypatch.setattr(gc, "MEDIUM_HEIGHT", map_.height)
    assert set(viable_start_tiles(map_)) & masses[1]


@pytest.mark.parametrize("size", MapSize)
def test_settings_of_a_loaded_game_keep_the_size(size, small_sizes, tmp_path):
    settings = GameSettings(map_size=size, city_states=1)
    path = str(tmp_path / "partie.json")
    save_game(_state(settings), path)
    loaded = load_game(path)
    assert (loaded.map.width, loaded.map.height) == size.dimensions
    assert GameSettings.from_state(loaded) == settings


def test_saves_of_both_sizes_load_one_after_the_other(small_sizes, tmp_path):
    states = {size: _state(GameSettings(map_size=size)) for size in MapSize}
    for size, state in states.items():
        save_game(state, str(tmp_path / size.value))
    for size in (MapSize.MEDIUM, MapSize.LARGE, MapSize.MEDIUM):
        loaded = load_game(str(tmp_path / size.value))
        assert loaded.map.grid == states[size].map.grid
        assert [c.center_tile_id for c in loaded.cities] == [
            c.center_tile_id for c in states[size].cities
        ]


def test_saves_from_before_the_setting_are_large(small_sizes, tmp_path):
    """Le format n'a pas changé : une ancienne sauvegarde a les dimensions de la grande carte."""
    path = tmp_path / "ancienne.json"
    data = save_game(_state(GameSettings()), str(path))
    assert set(data["map"]) == {"width", "height", "avg_cells_per_tile", "seed", "log"}
    path.write_text(json.dumps(data), encoding="utf-8")
    assert GameSettings.from_state(load_game(str(path))).map_size is MapSize.LARGE


def test_unknown_dimensions_count_as_large():
    assert GameSettings.from_state(make_state(make_grid_map(3, 3))).map_size is MapSize.LARGE


def test_every_kingdom_and_city_state_fits_on_a_medium_map():
    settings = GameSettings(humans=4, ai_kingdoms=4, map_size=MapSize.MEDIUM)
    state = GameState(*settings.map_size.dimensions, 555, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    engine = GameEngine(state)
    engine.setup_start_units()
    starts = {u.tile_id for u in state.units}
    assert len(starts) == 8
    assert len(engine.setup_city_states(settings.city_states)) == 2


@pytest.mark.parametrize("size, goal", [(MapSize.MEDIUM, 4000), (MapSize.LARGE, 5000)])
def test_wealth_goal_depends_on_the_size(size, goal, small_sizes):
    from core.systems.victory import WEALTH, Victory

    state = _state(GameSettings(map_size=size))
    assert Victory.progress(state, 0)[WEALTH]["target"] == goal
    state.player_resources[0]["gold"] = goal - 1
    Victory.update(state)
    assert state.wealth_streaks[0] == 0
    state.player_resources[0]["gold"] = goal
    Victory.update(state)
    assert state.wealth_streaks[0] == 1
