"""Tests des prévisions d'inventaire : elles doivent annoncer ce que fera l'économie."""
import copy

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.systems.economy import Economy
from core.systems.forecast import FAMINE_HORIZON, forecast, kingdom_forecast, warehouse_plan
from core.systems.networks import city_networks, network_of
from core.treasury import MATERIALS
from world.construction import Road


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(7, 1), ai_kingdoms=1))


@pytest.fixture
def cities(engine):
    """Deux villes reliées, puis une troisième à l'écart."""
    tiles = engine.state.map.tiles
    pair = [add_city(engine.state, 0, 0), add_city(engine.state, 0, 2)]
    for tile_id in (0, 1, 2):
        tiles[tile_id].constructions.append(Road(tiles[tile_id]))
    cities = [*pair, add_city(engine.state, 0, 6)]
    for city in cities:
        city.calculate_production(engine.state.map)
        for resource in ("wood", "stone", "iron"):
            city.production[resource] = max(1, city.production[resource])
    return cities


@pytest.mark.parametrize("stock, reserve, population", [
    (0, None, 1), (20, None, 1), (20, None, 4), (20, 5, 3), (7, 0, 2), (20, 0, 9),
])
def test_forecast_matches_the_next_turn(engine, cities, stock, reserve, population):
    state = engine.state
    for city in cities:
        city.stock.update(dict.fromkeys(MATERIALS, stock), gold=stock * 5)
        city.population = population
        if reserve is not None:
            city.reserves = dict.fromkeys(MATERIALS, reserve)
    before = kingdom_forecast(state, 0)
    expected = [
        {
            name: max(0, dict(f.network)[name] + f.change[name])
            - f.converted[name] - f.lost.get(name, 0)
            for name in MATERIALS
        }
        for f in before.networks
    ]
    gold = max(0, before.gold + before.gold_change) + before.gold_converted - before.gold_lost
    famines = [f.famine_in == 1 for f in before.networks]
    populations = [sum(c.population for c in f.network.cities) for f in before.networks]

    Economy().update(state)
    after = city_networks(state, 0)
    assert [{name: n[name] for name in MATERIALS} for n in after] == expected
    assert after[0]["gold"] == gold
    if population > 1:  # le dernier habitant ne meurt jamais
        shrunk = [sum(c.population for c in n.cities) < p for n, p in zip(after, populations)]
        assert shrunk == famines


def test_forecast_changes_nothing(engine, cities):
    cities[0].stock.update(food=20, wood=20, gold=99)
    before = [copy.deepcopy((c.stock, c.reserves, c.converted)) for c in cities]
    kingdom_forecast(engine.state, 0)
    warehouse_plan(engine.state, 0)
    assert [(c.stock, c.reserves, c.converted) for c in cities] == before


def test_famine_is_announced_when_the_stock_runs_out(engine, cities):
    lone = cities[2]
    lone.production["food"], lone.population = 1, 4  # 3 de moins par tour
    network = network_of(engine.state, lone)
    for food, turns in ((0, 1), (3, 2), (8, 3)):
        lone.stock["food"] = food
        assert forecast(network).famine_in == turns
    lone.production["food"], lone.stock["food"] = 3, FAMINE_HORIZON
    assert forecast(network).famine_in is None
    lone.reserves["food"] = 0  # la conversion en or vide le stock plus vite
    assert forecast(network).famine_in < FAMINE_HORIZON


def test_full_stock_is_lost_only_beyond_the_conversion(engine, cities):
    lone = cities[2]
    limit = gc.CITY_CONVERSION_PER_INHABITANT
    lone.stock["wood"], lone.production["wood"] = gc.CITY_STORAGE, limit
    assert forecast(network_of(engine.state, lone)).lost == {}
    lone.production["wood"] = limit + 3
    assert forecast(network_of(engine.state, lone)).lost == {"wood": 3}


def test_kingdom_without_city(engine):
    empty = kingdom_forecast(engine.state, 0)
    assert empty.networks == [] and empty.gold_lost == empty.gold_unpaid == 0
    assert warehouse_plan(engine.state, 0) == ([], {})


def test_same_share_is_kept_everywhere(engine, cities):
    rival = add_city(engine.state, 1, 4)
    cities[0].warehouse = 1
    assert engine.set_all_reserves("wood", 0.5, 0)
    assert [n.reserve("wood") for n in city_networks(engine.state, 0)] == [25, 10]
    assert engine.set_all_reserves("wood", 0, 0)
    assert [n.reserve("wood") for n in city_networks(engine.state, 0)] == [0, 0]
    assert engine.set_all_reserves("wood", 1, 0)
    assert all(city.reserves == {} for city in cities) and rival.reserves == {}
    assert not engine.set_all_reserves("gold", 0, 0)


def test_every_affordable_warehouse_is_upgraded_once(engine, cities):
    first, second, lone = cities
    first.stock.update(wood=30, stone=20)
    second.stock.update(wood=10, stone=20)
    lone.stock.update(wood=15, stone=14)  # un de trop peu, et personne ne l'aide
    chosen, cost = warehouse_plan(engine.state, 0)
    assert (chosen, cost) == ([first, second], {"wood": 30, "stone": 30})
    assert engine.upgrade_all_warehouses(0) == 2
    assert [city.warehouse for city in cities] == [1, 1, 0]
    network = network_of(engine.state, first)
    assert (network["wood"], network["stone"]) == (10, 10)
    assert engine.upgrade_all_warehouses(0) == 0


def test_smallest_warehouses_come_first_and_share_the_gold(engine, cities):
    first, second, lone = cities
    first.warehouse = second.warehouse = lone.warehouse = 2
    first.stock.update(wood=70, stone=70, iron=40, gold=60)
    lone.stock.update(wood=35, stone=35, iron=20)
    chosen, cost = warehouse_plan(engine.state, 0)
    assert chosen == [first] and cost["gold"] == 50  # l'or ne suffit que pour un
    lone.warehouse = 1
    chosen, _ = warehouse_plan(engine.state, 0)
    assert chosen == [lone, first]
