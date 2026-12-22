"""Tests des cités-états et de l'enregistrement des contrôleurs."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.ai.city_state_ai import ARMY_SIZE, DEFENSE_RADIUS, CityStateAI
from core.ai.factory import register_controllers
from core.ai.utility import UtilityAI
from core.game_engine import GameEngine
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import UnitType

W, H = 12, 8
CENTER = 4 * W + 5


@pytest.fixture
def engine():
    state = make_state(make_grid_map(W, H))
    state.add_kingdom(Kingdom(1, "Cité", (0, 0, 0), is_ai=True, is_city_state=True))
    engine = GameEngine(state)
    add_city(state, 1, CENTER)
    register_controllers(engine, random.Random(0))
    return engine


def test_register_controllers_picks_ai_by_kingdom(engine):
    engine.state.add_kingdom(Kingdom(2, "Royaume", (0, 0, 0), is_ai=True))
    register_controllers(engine)
    controllers = engine._ai_controllers
    assert set(controllers) == {1, 2}  # pas de contrôleur pour le joueur
    assert type(controllers[1]) is CityStateAI
    assert type(controllers[2]) is UtilityAI


def test_does_not_expand_and_stays_home(engine):
    for tile in engine.state.map.tiles.values():
        tile.resource = Resource.GOLD1
    engine.state.player_resources[1].update(gold=1000, iron=100, wood=100)
    engine._end_round = lambda: [u.reset_turn() for u in engine.state.units]  # sans croissance
    for _ in range(15):
        engine.end_turn()
    (city,) = engine.state.cities
    assert city.tile_ids == {CENTER}
    assert len(engine.state.units) == 1  # une seule tuile où recruter, jamais quittée
    assert UnitType.COLON not in [u.unit_type for u in engine.state.units]


def test_army_is_bounded(engine):
    engine.state.cities[0].tile_ids.update(engine.state.map.tiles[CENTER].neighbors)
    engine.state.player_resources[1].update(gold=1000, iron=100, wood=100)
    for _ in range(10):
        engine.end_turn()
    assert len(engine.state.units) == ARMY_SIZE


def test_attacks_only_what_comes_close(engine):
    engine.spawn_unit(UnitType.ARCHER, CENTER, owner=1)
    archer = engine.spawn_unit(UnitType.ARCHER, CENTER + 1, owner=1)
    far = engine.spawn_unit(UnitType.COLON, CENTER + DEFENSE_RADIUS + 1, owner=0)
    engine.end_turn()
    assert far.hp == far.BASE_HP  # à portée de tir, mais hors de la zone défendue
    engine.move_unit(far, far.tile_id - 1)
    engine.end_turn()
    assert far.hp < far.BASE_HP
    assert engine.state.map.dist(archer.tile_id, CENTER) <= DEFENSE_RADIUS


def test_researches_without_interruption(engine):
    kingdom = engine.state.get_kingdom(1)
    for _ in range(30):
        engine.end_turn()
        assert kingdom.current_research is not None or engine.last_completed_research
    assert kingdom.researched
