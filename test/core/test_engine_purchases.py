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
    state.player_resources[0].update(gold=GOLD, iron=20, wood=20)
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
        before = dict(stock)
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


class TestNearestCityPays:
    @pytest.fixture
    def cities(self, engine):
        """Deux villes du joueur sans route, en 0 et en 5, chacune avec ses matériaux."""
        engine.state.player_resources[0].update(gold=0, iron=0, wood=0)
        west, east = add_city(engine.state, 0, 0, [1, 2]), add_city(engine.state, 0, 5, [3, 4])
        west.stock.update(wood=10, stone=10, gold=0)
        east.stock.update(wood=20, stone=20, gold=50, iron=10)
        return west, east

    def test_construction(self, engine, cities):
        west, east = cities
        tiles = engine.state.map.tiles
        assert engine.build_construction(tiles[1], "Ferme", 0)
        assert (west.stock["wood"], east.stock["wood"]) == (5, 20)
        assert engine.build_construction(tiles[4], "Ferme", 0)
        assert (west.stock["wood"], east.stock["wood"]) == (5, 15)

    def test_a_rich_city_does_not_pay_for_another(self, engine, cities):
        assert engine.buy_unit(UnitType.SOLDIER, 1, 0) is None
        assert engine.buy_unit(UnitType.SOLDIER, 4, 0) is not None
        assert engine.can_afford(0, {"wood": 15}) and not engine.can_afford(0, {"wood": 15}, 1)

    def test_gold_is_paid_by_the_kingdom(self, engine, cities):
        west, east = cities
        assert engine.can_afford(0, {"gold": 50}, 1) and not engine.can_afford(0, {"gold": 51}, 1)
        assert engine.buy_tile(3, west, 0) is False  # à la ville voisine
        west.stock["iron"] = 4
        assert engine.buy_unit(UnitType.SOLDIER, 1, 0) is not None
        assert (west.stock["iron"], east.stock["iron"]) == (0, 10)
        assert gold(engine) == 50 - engine.unit_cost(UnitType.SOLDIER)["gold"]

    def test_distance_prevails_over_ownership(self, engine, cities):
        west, east = cities
        west.tile_ids.add(3)
        east.tile_ids.discard(3)
        assert engine.paying_city(3, 0) is east

    def test_captured_city_keeps_its_stock(self, engine, cities):
        engine.capture_city(cities[1], 1)
        assert engine.state.player_resources[1]["iron"] == 10
        assert engine.state.player_resources[0]["iron"] == 0
