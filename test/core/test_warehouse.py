"""Tests de l'entrepôt des villes : stockage, prix et sauvegarde."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(7, 1), ai_kingdoms=1))


@pytest.fixture
def city(engine):
    return add_city(engine.state, 0, 0)


@pytest.mark.parametrize("level, storage, gold", [(0, 20, 100), (1, 30, 125), (2, 40, 150), (3, 55, 175)])
def test_capacity(city, level, storage, gold):
    city.warehouse = level
    assert {city.capacity(name) for name in ("food", "wood", "stone", "iron")} == {storage}
    assert city.capacity("gold") == gold


def test_every_level_can_be_paid_from_the_previous_one(engine, city):
    for level in range(1, len(gc.WAREHOUSE_STORAGE)):
        for name in city.stock:
            city.stock[name] = city.capacity(name)
        assert engine.upgrade_warehouse(city, 0)
        assert city.warehouse == level
    assert city.warehouse_cost is None
    assert not engine.upgrade_warehouse(city, 0)


def test_refusal_costs_nothing(engine, city):
    city.stock.update(wood=15, stone=14)
    assert not engine.upgrade_warehouse(city, 0)
    city.stock["stone"] = 15
    assert not engine.upgrade_warehouse(city, 1)
    assert (city.warehouse, city.stock["wood"]) == (0, 15)


def test_another_city_does_not_pay(engine, city):
    rich = add_city(engine.state, 0, 6)
    rich.stock.update(wood=20, stone=20)
    assert not engine.upgrade_warehouse(city, 0)
