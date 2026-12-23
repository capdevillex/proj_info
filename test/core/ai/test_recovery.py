"""Tests du repli des blessés par les IA de royaume."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.ai.advanced_ai import AdvancedAI
from core.ai.recovery import needs_rest
from core.ai.utility.utility_ai import UtilityAI
from core.game_engine import GameEngine
from world.unit import UnitType


@pytest.fixture
def engine():
    """Le royaume 1 tient une ville à gauche et en connaît une, gardée, à droite."""
    state = make_state(make_grid_map(16, 3), ai_kingdoms=2)
    add_city(state, 1, 17, [0, 1, 2, 16, 18, 32, 33, 34])
    add_city(state, 2, 29, [28, 30])
    engine = GameEngine(state)
    engine.spawn_unit(UnitType.SOLDIER, 29, 2)
    for city in state.cities:
        city.stock.update(food=20, gold=50)
    return engine


def test_rest_lasts_until_the_unit_is_fit(engine):
    unit = engine.spawn_unit(UnitType.SOLDIER, 5, 1)
    for share, away, home in ((0.3, True, True), (0.5, False, True), (0.8, False, False)):
        unit.hp = share * unit.BASE_HP
        assert (needs_rest(unit, False), needs_rest(unit, True)) == (away, home)


@pytest.mark.parametrize("ai_class", [AdvancedAI, UtilityAI])
def test_a_wounded_unit_goes_home_and_heals(engine, ai_class):
    state = engine.state
    state.kingdom_discovered[1] = (1 << len(state.map.tiles)) - 1
    engine.spawn_unit(UnitType.SOLDIER, 17, 1)  # garnison
    unit = engine.spawn_unit(UnitType.SOLDIER, 23, 1)
    unit.hp = 0.3 * unit.BASE_HP
    ai = ai_class(1, {}, random.Random(0))
    for _ in range(4):
        ai.play_turn(state, engine)
        state.cities[0].stock["gold"] = 100  # le prix d'un colon ne doit pas empêcher les soins
        engine._end_round()
    assert unit in state.units and unit.tile_id in state.cities[0].tile_ids
    assert unit.hp > 0.3 * unit.BASE_HP
