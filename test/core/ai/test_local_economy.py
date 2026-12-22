"""Tests des dépenses locales des IA : routes entre réseaux, marchands, recrutement."""
import pytest

from ai_helpers import add_city, discover_all, make_grid_map, make_state
from core.ai.local_economy import (
    LINK_MAX_ROADS,
    LINK_ROADS_PER_TURN,
    LINK_STOCK_RESERVE,
    NETWORKS_PER_MERCHANT,
    hire_merchant,
    link_cities,
    recruit,
)
from core.game_engine import GameEngine
from core.systems.movement import Movement
from core.systems.networks import city_networks
from world.unit import UnitType

W, H = 24, 3


def make_engine(water=()):
    return GameEngine(make_state(make_grid_map(W, H, water=water), ai_kingdoms=1))


def add_rich_city(engine, center, tiles=(), owner=1):
    city = add_city(engine.state, owner, center, tiles)
    city.stock.update(wood=20, stone=20, iron=20, gold=100)
    return city


def link(engine, known=None, foreign=(), turns=1):
    known = set(engine.state.map.tiles) if known is None else known
    return [link_cities(engine, 1, known, foreign) for _ in range(turns)]


def roads(engine):
    return {t.id for t in engine.state.map.tiles.values() if Movement.has_road(t)}


class TestLinkCities:
    def test_paves_the_gap_between_two_territories(self):
        engine = make_engine()
        add_rich_city(engine, 1, [0, 2])
        add_rich_city(engine, 7, [6, 8])
        assert link(engine, turns=3) == [LINK_ROADS_PER_TURN, 1, 0]
        assert roads(engine) == {2, 3, 4, 5, 6}  # rien de plus que la frontière de chacune
        assert len(city_networks(engine.state, 1)) == 1

    def test_reuses_existing_roads(self):
        engine = make_engine()
        add_rich_city(engine, 0)
        add_rich_city(engine, 7)
        tiles = engine.state.map.tiles
        for tile_id in (W, W + 1, W + 2, W + 3, W + 4, W + 5, W + 6, W + 7):  # la ligne du dessous
            assert engine.build_construction(tiles[tile_id], "Route", 1)
        assert link(engine, turns=2) == [2, 0]
        assert roads(engine) >= {0, 7}

    def test_starts_with_the_closest(self):
        engine = make_engine()
        for center in (0, 9, 14):
            add_rich_city(engine, center)
        link(engine, turns=2)
        assert roads(engine) == set(range(9, 15))

    def test_too_far_or_across_the_sea(self):
        engine = make_engine()
        add_rich_city(engine, 0)
        add_rich_city(engine, LINK_MAX_ROADS)
        assert link(engine) == [0]
        engine = make_engine(water={3, W + 3, 2 * W + 3})
        add_rich_city(engine, 0)
        add_rich_city(engine, 6)
        assert link(engine) == [0]

    def test_uses_only_what_the_kingdom_knows(self):
        engine = make_engine()
        add_rich_city(engine, 0)
        add_rich_city(engine, 6)
        unknown = {3, W + 3, 2 * W + 3}
        assert link(engine, known=set(engine.state.map.tiles) - unknown) == [0]
        assert link(engine, foreign=unknown) == [0]

    def test_goes_around_a_rival(self):
        engine = make_engine()
        add_rich_city(engine, 0)
        add_rich_city(engine, 6)
        rival = add_city(engine.state, 0, 3)
        link(engine, foreign=rival.tile_ids, turns=4)
        assert len(city_networks(engine.state, 1)) == 1 and 3 not in roads(engine)

    def test_leaves_materials_to_the_buildings(self):
        engine = make_engine()
        for center in (0, 6):
            add_rich_city(engine, center).stock.update(wood=LINK_STOCK_RESERVE + 1, stone=20)
        assert link(engine, turns=2) == [2, 0]
        assert all(c.stock["wood"] == LINK_STOCK_RESERVE for c in engine.state.cities)

    @pytest.mark.parametrize("strategy", ["basic", "advanced", "utility"])
    def test_every_ai_links_its_cities(self, strategy):
        import random

        from core.ai.factory import create_ai

        engine = make_engine()
        kingdom = engine.state.get_kingdom(1)
        kingdom.ai_params = {"strategy": strategy}
        engine.register_ai(create_ai(kingdom, random.Random(0)))
        cities = [add_rich_city(engine, 1, [0, 2]), add_rich_city(engine, 7, [6, 8])]
        discover_all(engine)
        for _ in range(6):
            for city in cities:
                city.stock.update(wood=20, stone=20)
            engine.end_turn()
        assert any(set(cities) <= set(n.cities) for n in city_networks(engine.state, 1))


class TestMerchants:
    def test_follow_the_number_of_networks(self):
        engine = make_engine()
        for i in range(NETWORKS_PER_MERCHANT):
            add_rich_city(engine, 5 * i)
        assert hire_merchant(engine, 1, budget=10) is not None
        assert hire_merchant(engine, 1, budget=10) is None

    def test_are_useless_to_linked_cities(self):
        engine = make_engine()
        for i in range(NETWORKS_PER_MERCHANT):
            add_rich_city(engine, 5 * i)
        for tile_id in range(5 * NETWORKS_PER_MERCHANT):
            assert engine.build_construction(engine.state.map.tiles[tile_id], "Route", 1)
        assert hire_merchant(engine, 1, budget=10) is None


def test_recruits_where_the_materials_are():
    engine = make_engine()
    add_city(engine.state, 1, 0, [1])
    add_rich_city(engine, 10, [9])
    assert recruit(engine, 1, UnitType.SOLDIER, 0).tile_id == 9
