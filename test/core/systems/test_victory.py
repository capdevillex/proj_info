"""Tests des conditions de victoire (core/systems/victory.py)."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.systems import Victory
from world.kingdom import Kingdom
from world.technology import TECH_TREE
from world.unit import UnitType


@pytest.fixture
def engine():
    """Trois grands royaumes installés dans les coins d'une grille."""
    engine = GameEngine(make_state(make_grid_map(6, 6), ai_kingdoms=2))
    for owner, center in enumerate((0, 5, 30)):
        add_city(engine.state, owner, center)
    engine.end_turn()
    return engine


def _raze(state, owner):
    state.cities = [c for c in state.cities if c.owner != owner]


def _set_gold(state, owner, gold):
    state.player_resources[owner]["gold"] = gold


def test_nobody_wins_at_start(engine):
    assert Victory.check(engine.state) is None
    assert not engine.game_over_pending


def test_domination_requires_every_rival(engine):
    _raze(engine.state, 1)
    assert Victory.check(engine.state) is None
    _raze(engine.state, 2)
    assert Victory.check(engine.state) == (0, "domination")


def test_capturing_the_last_cities_ends_the_game(engine):
    for city in list(engine.state.cities):
        engine.capture_city(city, 0)
    engine.end_turn()
    state = engine.state
    assert (state.winner, state.victory_type, state.victory_turn) == (0, "domination", 2)
    assert engine.game_over_pending


def test_city_states_do_not_count(engine):
    state = engine.state
    state.add_kingdom(Kingdom(3, "Cité", (0, 0, 0), is_ai=True, is_city_state=True))
    add_city(state, 3, 35)
    state.get_kingdom(3).researched = set(TECH_TREE)
    engine.end_turn()
    assert Victory.check(state) is None
    _raze(state, 1)
    _raze(state, 2)
    assert Victory.check(state) == (0, "domination")


def test_colon_keeps_a_kingdom_alive_but_troops_do_not(engine):
    state = engine.state
    _raze(state, 1)
    _raze(state, 2)
    engine.spawn_unit(UnitType.SOLDIER, 5, owner=1)
    colon = engine.spawn_unit(UnitType.COLON, 30, owner=2)
    assert Victory.is_eliminated(state, 1)
    assert not Victory.is_eliminated(state, 2)
    assert Victory.check(state) is None
    engine.remove_unit(colon)
    assert Victory.check(state) == (0, "domination")


def test_start_colons_are_not_an_elimination():
    engine = GameEngine(make_state(make_grid_map(6, 6), ai_kingdoms=1))
    engine.spawn_unit(UnitType.COLON, 0, owner=0)
    engine.spawn_unit(UnitType.COLON, 35, owner=1)
    engine.end_turn()
    assert engine.state.victory_type is None


def test_kingdom_placed_in_admin_mode_is_not_a_rival():
    """Des troupes sans ville ni contrôleur ne donnent pas de victoire, et n'en bloquent pas."""
    engine = GameEngine(make_state(make_grid_map(6, 6)))
    state = engine.state
    add_city(state, 0, 0)
    state.add_kingdom(Kingdom(1, "Barbares", (0, 0, 0), is_ai=True))
    soldier = engine.spawn_unit(UnitType.SOLDIER, 35, owner=1)
    engine.end_turn()
    engine.remove_unit(soldier)
    engine.end_turn()
    assert state.victory_type is None
    assert Victory.progress(state, 0)["domination"] == {"current": 0, "target": 0, "ratio": 0.0}


def test_units_of_an_unregistered_owner_are_ignored(engine):
    engine.spawn_unit(UnitType.SOLDIER, 14, owner=9)
    engine.end_turn()
    assert engine.state.victory_type is None


def test_technology(engine):
    kingdom = engine.state.get_kingdom(1)
    kingdom.researched = set(list(TECH_TREE)[1:])
    assert Victory.check(engine.state) is None
    kingdom.researched = set(TECH_TREE)
    assert Victory.check(engine.state) == (1, "technology")


@pytest.fixture
def low_goal(monkeypatch):
    """Objectif d'or qu'une seule ville peut garder dans son inventaire."""
    monkeypatch.setattr(gc, "VICTORY_WEALTH_GOLD", gc.CITY_GOLD_STORAGE // 2)


def test_wealth_must_be_held(engine, low_goal):
    state = engine.state
    _set_gold(state, 0, 10 * gc.VICTORY_WEALTH_GOLD)
    for _ in range(gc.VICTORY_WEALTH_TURNS - 1):
        engine.end_turn()
    assert state.victory_type is None
    engine.end_turn()
    assert (state.winner, state.victory_type) == (0, "wealth")


def test_wealth_streak_is_reset_below_the_threshold(engine, low_goal):
    state = engine.state
    _set_gold(state, 0, 10 * gc.VICTORY_WEALTH_GOLD)
    engine.end_turn()
    assert state.wealth_streaks[0] == 1
    _set_gold(state, 0, 0)
    engine.end_turn()
    assert state.wealth_streaks[0] == 0


def test_player_elimination_without_winner(engine):
    _raze(engine.state, 0)
    engine.end_turn()
    assert engine.state.winner is None
    assert engine.state.victory_type == "elimination"
    assert engine.game_over_pending


def test_continue_does_not_trigger_the_end_again(engine):
    state = engine.state
    _raze(state, 0)
    engine.end_turn()
    engine.continue_after_end()
    _raze(state, 1)
    engine.end_turn()
    assert not engine.game_over_pending
    assert (state.winner, state.victory_type, state.victory_turn) == (None, "elimination", 2)


def test_progress(engine):
    state = engine.state
    _raze(state, 1)
    _set_gold(state, 0, gc.VICTORY_WEALTH_GOLD // 2)
    state.get_kingdom(0).researched = {"forge"}
    progress = Victory.progress(state, 0)
    assert progress["domination"] == {"current": 1, "target": 2, "ratio": 0.5}
    assert progress["technology"]["current"] == 1
    assert progress["technology"]["target"] == len(TECH_TREE)
    assert progress["wealth"]["ratio"] == 0.5
    assert progress["wealth"]["turns_held"] == 0
    assert progress["wealth"]["turns_target"] == gc.VICTORY_WEALTH_TURNS


def test_a_player_wins_as_soon_as_the_last_rival_falls(engine):
    """La dernière ville adverse tombe au début du tour suivant, et la partie finit aussitôt."""
    state = engine.state
    _raze(state, 1)
    target = state.get_cities_by_owner(2)[0]
    beside = next(iter(state.map.tiles[target.center_tile_id].neighbors))
    soldier = engine.spawn_unit(UnitType.SOLDIER, beside, owner=0)
    engine.diplomacy.declare_war(0, 2)
    turn = state.turn
    assert engine.move_unit(soldier, target.center_tile_id)
    assert state.winner is None
    engine.end_turn()
    assert (state.winner, state.victory_type, state.victory_turn) == (0, "domination", turn + 1)
    assert engine.game_over_pending
