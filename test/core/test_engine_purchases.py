"""Tests des achats d'unités et de tuiles par le moteur."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from world.unit import UnitType

GOLD = 100


@pytest.fixture
def engine():
    # Ligne de 7 tuiles : ville du joueur au centre 0, mer en 6
    state = make_state(make_grid_map(7, 1, water={6}), ai_kingdoms=1)
    state.player_resources[0].update(gold=GOLD, iron=20, wood=25)
    state.player_resources[1]["gold"] = GOLD
    return GameEngine(state)


@pytest.fixture
def city(engine):
    return add_city(engine.state, 0, 0, tiles=[1])


def gold(engine, owner=0):
    return engine.state.player_resources[owner]["gold"]


class TestBuyUnit:
    def test_success_pays_and_places(self, engine, city):
        unit = engine.buy_unit(UnitType.SOLDIER, 1, 0)
        assert unit.owner == 0 and engine.state.map.tiles[1].units == [unit]
        assert gold(engine) == GOLD - engine.unit_cost(UnitType.SOLDIER)["gold"]
        assert engine.state.player_resources[0]["iron"] == 16

    @pytest.mark.parametrize("missing", ["wood", "iron"])
    def test_artillery_missing_material_costs_nothing(self, engine, city, missing):
        stock = engine.state.player_resources[0]
        stock[missing] = 0
        before = stock.copy()
        assert engine.buy_unit(UnitType.ARTILLERY, 1, 0) is None
        assert stock == before

    def test_occupied_tile_costs_nothing(self, engine, city):
        engine.spawn_unit(UnitType.SOLDIER, 1, 0)
        assert engine.buy_unit(UnitType.SOLDIER, 1, 0) is None
        assert gold(engine) == GOLD

    def test_outside_own_territory(self, engine, city):
        assert engine.buy_unit(UnitType.SOLDIER, 3, 0) is None
        assert engine.buy_unit(UnitType.SOLDIER, 1, 1) is None
        assert engine.state.units == []

    def test_boat_is_launched_from_the_coast_only(self, engine, city):
        assert engine.buy_unit(UnitType.BOAT, 6, 0) is None  # mer trop loin du territoire
        city.tile_ids.add(5)
        assert engine.buy_unit(UnitType.SOLDIER, 6, 0) is None
        assert engine.buy_unit(UnitType.BOAT, 6, 0).tile_id == 6

    def test_insufficient_gold(self, engine, city):
        engine.state.player_resources[0]["gold"] = 0
        assert engine.buy_unit(UnitType.SOLDIER, 1, 0) is None
        assert gold(engine) == 0


class TestBuyTile:
    def test_success(self, engine, city):
        assert engine.buy_tile(2, city, 0)
        assert 2 in city.tile_ids
        assert gold(engine) == GOLD - gc.TILE_BUY_COST["gold"]

    def test_wrong_owner(self, engine, city):
        assert not engine.buy_tile(2, city, 1)

    def test_not_adjacent(self, engine, city):
        assert not engine.buy_tile(3, city, 0)

    def test_already_owned(self, engine, city):
        add_city(engine.state, 1, 4, tiles=[2])
        assert not engine.buy_tile(1, city, 0)
        assert not engine.buy_tile(2, city, 0)

    def test_beyond_radius(self, engine, city):
        city.tile_ids.update(range(gc.CITY_EXTENSION_RADIUS + 1))
        assert not engine.buy_tile(gc.CITY_EXTENSION_RADIUS + 1, city, 0)

    def test_water(self, engine):
        coastal = add_city(engine.state, 0, 5)
        assert not engine.buy_tile(6, coastal, 0)

    def test_insufficient_gold_or_unknown_tile(self, engine, city):
        assert not engine.buy_tile(999, city, 0)
        engine.state.player_resources[0]["gold"] = 0
        assert not engine.buy_tile(2, city, 0)
        assert city.tile_ids == {0, 1}
