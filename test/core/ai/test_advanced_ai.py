"""Tests du déroulé du tour et de la connaissance du monde d'AdvancedAI."""
import random

import pytest

from ai_helpers import add_city, discover_all, make_advanced_game, make_grid_map
from core.ai.advanced_ai import AdvancedAI
from core.ai.strategy import Phase
from world.resources import Resource
from world.unit import UnitType

W, H = 16, 10


def play(engine, ai):
    ai.play_turn(engine.state, engine)


def make_rich_game(**params):
    """Carte variée où le royaume IA démarre avec un colon."""
    map_ = make_grid_map(W, H, water={5, 6, 7})
    kinds = [Resource.FOOD2, Resource.STONE1, Resource.WOOD1, Resource.GOLD1, Resource.FOOD1]
    for tile in map_.tiles.values():
        tile.resource = kinds[tile.id * 7 % len(kinds)]
    engine, ai = make_advanced_game(map_, **params)
    engine.spawn_unit(UnitType.COLON, 3 * W + 3, owner=1)
    return engine, ai


def test_always_researching():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    kingdom = engine.state.get_kingdom(1)
    for _ in range(12):
        play(engine, ai)
        assert kingdom.current_research is not None
        engine._end_round()
    assert kingdom.researched


def test_phase_and_params_follow_the_game():
    engine, ai = make_advanced_game(make_grid_map(W, H), aggression=0.5)
    city = add_city(engine.state, 1, 0)
    play(engine, ai)
    assert ai.phase is Phase.EARLY
    city.production["gold"] = 200
    play(engine, ai)
    assert ai.phase is Phase.LATE
    assert ai.params["aggression"] > 0.5
    assert ai.base_params["aggression"] == 0.5  # le caractère du royaume, lui, ne change pas


def test_sees_exactly_what_its_kingdom_sees():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0, tiles=[1])
    engine.spawn_unit(UnitType.ARCHER, 5 * W + 5, owner=1)
    for researched in (set(), {"cartographie"}):
        engine.state.get_kingdom(1).researched = researched
        ai.state, ai.engine = engine.state, engine
        ai._begin_turn()
        ai.observe()
        assert ai.visible == engine.state.get_kingdom_visibility(1)


def test_ignores_unseen_enemies():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    engine.spawn_unit(UnitType.SOLDIER, W * H - 1, owner=0)
    add_city(engine.state, 0, W * H - 2)
    play(engine, ai)
    assert ai.visible_enemies() == []
    assert ai.enemy_city_centers() == []


def test_remembers_recent_enemies():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    enemy = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
    play(engine, ai)
    assert ai._strongest_enemy_power() > 0
    engine.remove_unit(enemy)
    play(engine, ai)
    assert ai._strongest_enemy_power() == 0  # la tuile est vue, et vide


def test_lost_memory_is_rebuilt():
    """Au chargement d'une partie, un contrôleur neuf reprend un royaume en cours."""
    engine, _ = make_rich_game()
    for _ in range(30):
        engine.end_turn()
    add_city(engine.state, 0, W * H - 1)
    discover_all(engine)
    engine.remember(1, -1)  # ce que le royaume a vu avant d'être sauvegardé
    fresh = AdvancedAI(1, {}, rng=random.Random(1))
    play(engine, fresh)
    assert W * H - 1 in fresh.enemy_city_centers()


def test_notices_the_loss_of_its_own_city():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    lost = add_city(engine.state, 1, W * H - 1)
    play(engine, ai)
    engine.capture_city(lost, 0)
    play(engine, ai)
    assert W * H - 1 in ai.enemy_city_centers()


def test_grows_from_a_single_colon():
    engine, _ = make_rich_game(expansion=1.0)
    random.seed(0)
    for _ in range(60):
        engine.end_turn()
    assert len(engine.state.get_cities_by_owner(1)) >= 2
    assert len(engine.state.get_kingdom(1).researched) >= 3
    assert any(u.BASE_ATTACK > 0 for u in engine.state.units)


@pytest.mark.parametrize("owner_has_city", [True, False])
def test_kingdom_without_units_plays_safely(owner_has_city):
    engine, ai = make_advanced_game(make_grid_map(W, H))
    if owner_has_city:
        add_city(engine.state, 1, 0)
    play(engine, ai)
