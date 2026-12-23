"""Tests de la prise de ville."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from world.unit import UnitType


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(5, 1), ai_kingdoms=1))


@pytest.fixture
def city(engine):
    return add_city(engine.state, 1, 1, tiles=[0, 2])


def test_soldier_captures_undefended_city(engine, city):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    assert engine.move_unit(soldier, 1)
    assert city.owner == 1  # occupée seulement (voir test_occupation.py)
    engine.end_turn()
    assert city.owner == 0
    assert engine.state.get_cities_by_owner(1) == []
    assert city.tile_ids == {0, 1, 2}
    assert engine.needs_ui_update


def test_territory_alone_does_not_capture(engine, city):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    assert engine.move_unit(soldier, 2)
    assert city.owner == 1


def test_defended_city_is_not_captured(engine, city):
    engine.spawn_unit(UnitType.SOLDIER, 1, owner=1)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    assert not engine.move_unit(soldier, 1)
    assert city.owner == 1


@pytest.mark.parametrize("unit_type", [UnitType.COLON, UnitType.PLANE])
def test_civilian_or_flying_unit_does_not_capture(engine, city, unit_type):
    unit = engine.spawn_unit(unit_type, 2, owner=0)
    assert engine.move_unit(unit, 1)
    assert city.owner == 1


def test_own_city_is_untouched(engine, city):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=1)
    assert engine.move_unit(soldier, 1)
    assert city.owner == 1
    assert not engine.needs_ui_update
