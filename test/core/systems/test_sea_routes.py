"""Tests des ports : où les bâtir, et quelles villes la mer relie."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from core.systems.logistics import Logistics
from core.systems.networks import city_networks
from core.systems.sea_routes import sea_routes
from world.construction import Farm, Port, Road
from world.unit import UnitType

LENGTH = 20


def make_engine(*water, height=1):
    return GameEngine(make_state(make_grid_map(LENGTH, height, water=set(water)), ai_kingdoms=1))


def build(engine, cls, *tile_ids):
    for tile_id in tile_ids:
        tile = engine.state.map.tiles[tile_id]
        tile.constructions.append(cls(tile))


def groups(engine, owner=0):
    return [[c.center_tile_id for c in n.cities] for n in city_networks(engine.state, owner)]


@pytest.fixture
def strait():
    """Deux villes du joueur, de territoires 0-2 et 6-8, séparées par les 3 tuiles d'eau 3-5."""
    engine = make_engine(3, 4, 5)
    for center in (1, 7):
        city = add_city(engine.state, 0, center, [center - 1, center + 1])
        city.stock.update(wood=20, stone=20, gold=50)
    return engine


class TestBuilding:
    def can_build(self, engine, tile_id, player=0):
        return engine.build_construction(engine.state.map.tiles[tile_id], "Port", player)

    def test_only_on_the_coast_of_ones_own_territory(self, strait):
        add_city(strait.state, 1, 9)
        assert not self.can_build(strait, 1)  # dans les terres
        assert not self.can_build(strait, 3)  # sur l'eau
        strait.state.cities[1].tile_ids.discard(6)
        assert not self.can_build(strait, 6)  # côte hors de tout territoire
        strait.state.cities[2].tile_ids.add(6)
        assert not self.can_build(strait, 6)  # côte d'un autre royaume
        assert self.can_build(strait, 2)

    def test_is_paid_by_a_city_without_warehouse_and_unique(self, strait):
        city = strait.state.cities[0]
        assert all(amount <= gc.CITY_STORAGE for amount in Port.COST.values())
        assert self.can_build(strait, 2)
        assert (city.stock["wood"], city.stock["stone"]) == (10, 15)
        assert city.get_constructions_upkeep(strait.state.map) == Port.UPKEEP
        assert not self.can_build(strait, 2)

    @pytest.mark.parametrize("order", [("Port", "Route", "Ferme"), ("Ferme", "Route", "Port")])
    def test_shares_its_tile_with_a_road_and_a_building(self, strait, order):
        tile = strait.state.map.tiles[2]
        for name in order:
            assert strait.build_construction(tile, name, 0)
        assert tile.building.name == "Ferme"


class TestLinks:
    def test_three_water_tiles_link_and_share_the_stock(self, strait):
        assert strait.build_construction(strait.state.map.tiles[2], "Port", 0)
        assert groups(strait) == [[1], [7]]  # il faut un port à chaque bout
        assert strait.build_construction(strait.state.map.tiles[6], "Port", 0)
        [network] = city_networks(strait.state, 0)
        assert network["wood"] == 20 and network.capacity("wood") == 2 * gc.CITY_STORAGE
        [route] = sea_routes(strait.state)
        assert route.ports == (2, 6) and route.water == (3, 4, 5)

    def test_four_water_tiles_do_not(self):
        engine = make_engine(3, 4, 5, 6)
        add_city(engine.state, 0, 2)
        add_city(engine.state, 0, 7)
        build(engine, Port, 2, 7)
        assert groups(engine) == [[2], [7]] and sea_routes(engine.state) == []

    def test_the_water_must_be_continuous(self):
        engine = make_engine(3, 5)
        add_city(engine.state, 0, 2)
        add_city(engine.state, 0, 6)
        build(engine, Port, 2, 6)
        assert groups(engine) == [[2], [6]]

    def test_an_island_without_a_port_stays_alone(self, strait):
        build(strait, Port, 2)
        build(strait, Road, 6, 7, 8)
        assert groups(strait) == [[1], [7]]

    def test_roads_and_seas_mix(self):
        """Ville – route – port – mer – port – route – ville, puis une seconde mer."""
        engine = make_engine(5, 6, 12, 13)
        for center in (0, 4, 7, 11, 14):
            add_city(engine.state, 0, center)
        build(engine, Road, 0, 1, 2, 3)
        build(engine, Port, 4, 7)
        assert groups(engine) == [[0, 4, 7], [11], [14]]  # le port prolonge la route
        build(engine, Road, 8, 9, 10, 11)
        build(engine, Port, 11, 14)
        assert groups(engine) == [[0, 4, 7, 11, 14]]
        assert len(sea_routes(engine.state)) == 2

    def test_a_port_links_the_whole_territory(self, strait):
        """Le port d'un bout du territoire prolonge la route qui part de l'autre."""
        add_city(strait.state, 0, 11)
        build(strait, Port, 2, 6)
        build(strait, Road, 8, 9, 10, 11)
        assert groups(strait) == [[1, 7, 11]]


class TestOwnership:
    def test_an_enemy_port_links_nothing(self, strait):
        build(strait, Port, 2, 6)
        strait.state.cities[1].owner = 1
        assert groups(strait) == [[1]] and groups(strait, 1) == [[7]]
        assert sea_routes(strait.state) == []

    def test_capture_gives_the_port_to_the_winner(self, strait):
        build(strait, Port, 2, 6)
        west, east = strait.state.cities
        strait.capture_city(east, 1)
        assert groups(strait) == [[1]]
        strait.capture_city(west, 1)
        assert groups(strait, 1) == [[1, 7]]

    def test_a_port_outside_every_territory_is_nobodys(self, strait):
        build(strait, Port, 2, 6)
        build(strait, Road, 6, 7)
        strait.state.cities[1].tile_ids.discard(6)
        assert groups(strait) == [[1], [7]] and sea_routes(strait.state) == []


def test_changes_neither_movement_nor_supply(strait):
    def supplied():
        return Logistics.get_supplied_tiles(strait.state, 0)

    soldier = strait.spawn_unit(UnitType.SOLDIER, 1, 0)
    tiles_before, reach_before = supplied(), strait.movement.get_reachable_tiles(strait.state, soldier)
    build(strait, Port, 2, 6)
    assert supplied() == tiles_before
    assert strait.movement.get_reachable_tiles(strait.state, soldier) == reach_before


def test_merchants_ignore_cities_linked_by_sea(strait):
    west, east = strait.state.cities
    east.stock.update(wood=0, stone=0)
    merchant = strait.spawn_unit(UnitType.MERCHANT, 0, 0)
    build(strait, Port, 2, 6)
    strait.trade.update(strait.state)
    assert merchant.cargo == {} and merchant.source_id is None and west.stock["wood"] == 20


def test_ports_are_saved(tmp_path):
    from core.game_state import GameState

    state = GameState(60, 40, 7, tile_area=35, log=False)
    tile = next(
        t for t in state.map.tiles.values()
        if not t.is_water() and any(state.map.tiles[n].is_water() for n in t.neighbors)
    )
    add_city(state, 0, tile.id)
    for cls in (Road, Port, Farm):
        tile.constructions.append(cls(tile))
    save_game(state, str(tmp_path / "p.json"))
    loaded = load_game(str(tmp_path / "p.json")).map.tiles[tile.id]
    assert [type(c) for c in loaded.constructions] == [Road, Port, Farm]
