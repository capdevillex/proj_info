"""Tests des réseaux de villes : connexité, inventaire commun, or du royaume."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.systems.networks import city_networks, network_of
from core.treasury import shares
from world.construction import Farm, Road

LENGTH = 16


@pytest.fixture
def engine():
    """Couloir de 16 tuiles, sans route."""
    return GameEngine(make_state(make_grid_map(LENGTH, 1), ai_kingdoms=1))


@pytest.fixture
def cities(engine):
    """Trois villes du joueur, de territoires 0-2, 6-8 et 12-14."""
    return [add_city(engine.state, 0, c, [c - 1, c + 1]) for c in (1, 7, 13)]


def pave(engine, *tile_ids):
    for tile_id in tile_ids:
        tile = engine.state.map.tiles[tile_id]
        tile.constructions.append(Road(tile))


def groups(engine, owner=0):
    return [[c.center_tile_id for c in n.cities] for n in city_networks(engine.state, owner)]


def total(engine, resource, owners=(0, 1)):
    return sum(c.stock[resource] for c in engine.state.cities if c.owner in owners)


class TestLinks:
    def test_without_a_road_each_city_is_alone(self, engine, cities):
        assert groups(engine) == [[1], [7], [13]]
        assert groups(engine, 1) == []

    def test_a_road_links_step_by_step(self, engine, cities):
        pave(engine, *range(2, 7))
        assert groups(engine) == [[1, 7], [13]]
        pave(engine, *range(8, 13))  # une autre route, qui ne touche pas la première
        assert groups(engine) == [[1, 7, 13]]

    def test_an_interrupted_road_links_nothing(self, engine, cities):
        pave(engine, 2, 3, 5, 6)
        assert groups(engine) == [[1], [7], [13]]

    def test_the_road_must_enter_both_territories(self, engine, cities):
        pave(engine, *range(3, 7))
        assert groups(engine) == [[1], [7], [13]]
        pave(engine, 2)
        assert groups(engine) == [[1, 7], [13]]

    def test_another_construction_is_not_a_road(self, engine, cities):
        pave(engine, 2, 3, 5, 6)
        tile = engine.state.map.tiles[4]
        tile.constructions.append(Farm(tile))
        assert groups(engine) == [[1], [7], [13]]

    def test_touching_territories_are_not_enough(self, engine):
        add_city(engine.state, 0, 1, [0, 2])
        add_city(engine.state, 0, 4, [3, 5])
        assert groups(engine) == [[1], [4]]
        pave(engine, 2, 3)
        assert groups(engine) == [[1, 4]]

    def test_a_road_through_a_rival_links_nothing(self, engine, cities):
        pave(engine, *range(2, 7))
        rival = add_city(engine.state, 1, 4)
        assert groups(engine) == [[1], [7], [13]]
        engine.capture_city(rival, 0)
        assert [1, 7, 4] in groups(engine)

    def test_a_road_through_a_third_city_links_it_too(self, engine, cities):
        pave(engine, *range(2, 13))
        assert groups(engine) == [[1, 7, 13]]

    def test_every_change_is_seen_at_once(self, engine, cities):
        """Construction, extension, perte de route, fondation et capture."""
        tiles = engine.state.map.tiles
        for city in cities:
            city.stock.update(wood=20, stone=20, gold=100)
        for tile_id in range(3, 7):
            assert engine.build_construction(tiles[tile_id], "Route", 0)
        assert groups(engine) == [[1], [7], [13]]
        assert engine.buy_tile(3, cities[0], 0)
        assert groups(engine) == [[1, 7], [13]]
        tiles[4].constructions.clear()
        assert groups(engine) == [[1], [7], [13]]
        pave(engine, 4)
        add_city(engine.state, 1, 5)
        assert groups(engine) == [[1], [7], [13]]
        engine.state.cities.pop()
        assert groups(engine) == [[1, 7], [13]]
        engine.capture_city(cities[1], 1)
        assert groups(engine) == [[1], [13]] and groups(engine, 1) == [[7]]


class TestSharedStock:
    def test_capacities_add_up(self, engine, cities):
        cities[1].warehouse = 1
        pave(engine, *range(2, 7))
        linked, alone = city_networks(engine.state, 0)
        assert linked.capacity("wood") == 2 * gc.CITY_STORAGE + gc.WAREHOUSE_STORAGE[1]
        assert alone.capacity("wood") == gc.CITY_STORAGE

    def test_gold_is_common_without_any_road(self, engine, cities):
        cities[2].stock["gold"] = 40
        for network in city_networks(engine.state, 0):
            assert network["gold"] == 40
            assert network.capacity("gold") == 3 * gc.CITY_GOLD_STORAGE
        assert engine.buy_tile(3, cities[0], 0)
        assert engine.state.player_resources[0]["gold"] == 40 - gc.TILE_BUY_COST["gold"]

    def test_materials_are_not(self, engine, cities):
        cities[1].stock.update(wood=20)
        farm_tile = engine.state.map.tiles[0]
        assert not engine.build_construction(farm_tile, "Ferme", 0)
        pave(engine, *range(2, 7))
        assert engine.build_construction(farm_tile, "Ferme", 0)
        assert network_of(engine.state, cities[0])["wood"] == 20 - Farm.COST["wood"]

    def test_cities_can_pay_together(self, engine, cities):
        pave(engine, *range(2, 7))
        for city in cities[:2]:
            city.stock.update(wood=10, stone=10)
        assert engine.upgrade_warehouse(cities[0], 0)
        assert network_of(engine.state, cities[1])["wood"] == 5

    def test_the_network_stores_more_than_one_city_could(self, engine, cities):
        """Le trop-plein d'une ville profite de la place des autres, puis se répartit."""
        pave(engine, *range(2, 7))
        cities[0].stock.update(wood=35)
        cities[2].stock.update(wood=35)
        engine.economy.process_storage(engine.state)
        assert [c.stock["wood"] for c in cities] == [17, 18, 20]

    def test_shares(self):
        assert shares(10, [20, 20, 20]) == [3, 3, 4]
        assert shares(0, [20]) == [0]
        for total_ in range(76):
            parts = shares(total_, [20, 30, 25])
            assert sum(parts) == total_ and all(p <= c for p, c in zip(parts, [20, 30, 25]))


class TestMergeAndSplit:
    def fill(self, cities):
        for city, amount in zip(cities, (3, 20, 8)):
            city.stock.update(food=amount, wood=amount, stone=amount, iron=amount, gold=5 * amount)

    def test_nothing_is_created_nor_lost(self, engine, cities):
        self.fill(cities)
        before = {name: total(engine, name) for name in cities[0].stock}
        pave(engine, *range(2, 13))
        for cut in (4, 10):
            engine.economy.process_storage(engine.state)
            assert {name: total(engine, name) for name in before} == before
            engine.state.map.tiles[cut].constructions.clear()
        assert groups(engine) == [[1], [7], [13]]
        engine.economy.process_storage(engine.state)
        assert {name: total(engine, name) for name in before} == before

    def test_a_cut_shares_by_capacity(self, engine, cities):
        cities[1].warehouse = 2  # 40 places contre 20
        pave(engine, *range(2, 7))
        cities[0].stock["wood"] = 30
        engine.economy.process_storage(engine.state)
        engine.state.map.tiles[4].constructions.clear()
        assert [n["wood"] for n in city_networks(engine.state, 0)] == [10, 20, 0]

    def test_capture_takes_the_share_of_the_city(self, engine, cities):
        pave(engine, *range(2, 7))
        cities[0].stock.update(wood=30, gold=90)
        cities[2].stock.update(iron=6)
        engine.capture_city(cities[1], 1)
        loser, winner = (engine.state.player_resources[k] for k in (0, 1))
        assert (winner["wood"], winner["gold"], winner["iron"]) == (15, 30, 0)
        assert (loser["wood"], loser["gold"], loser["iron"]) == (15, 60, 6)

    def test_capture_of_the_last_city_takes_everything(self, engine, cities):
        cities[0].stock.update(wood=12, gold=90)
        for city in cities:
            engine.capture_city(city, 1)
        assert engine.state.player_resources[1]["gold"] == 90
        assert engine.state.player_resources[1]["wood"] == 12
        assert not any(engine.state.player_resources[0].values())

    def test_capture_forgets_the_reserves_of_the_loser(self, engine, cities):
        assert engine.set_reserve(cities[0], "wood", 0, 0)
        engine.capture_city(cities[0], 1)
        assert network_of(engine.state, cities[0]).reserve("wood") == gc.CITY_STORAGE
