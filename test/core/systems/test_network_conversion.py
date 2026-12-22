"""Tests de la conversion en or des surplus d'un réseau de villes."""
import pytest

from config import GameConfig as gc
from core.systems.networks import Network
from world.city import City

PER_TURN, RATE = gc.CITY_CONVERSION_PER_INHABITANT, gc.CITY_CONVERSION_RATE


def make_network(*populations):
    cities = [City("X", 0, i, None) for i in range(len(populations))]
    for city, population in zip(cities, populations):
        city.population = population
    return Network(cities, cities)


def fill(network, **amounts):
    network.cities[0].stock.update(amounts)


@pytest.fixture
def network():
    return make_network(5)


def test_only_the_overflow_is_converted_by_default(network):
    fill(network, wood=gc.CITY_STORAGE)
    assert network.convert_surplus() == 0 and network["wood"] == gc.CITY_STORAGE
    fill(network, wood=gc.CITY_STORAGE + 3)
    network.convert_surplus()
    assert (network["wood"], network.cities[0].converted) == (gc.CITY_STORAGE, 3)


def test_conversion_stops_at_the_reserve(network):
    network.set_reserve("wood", 15)
    fill(network, wood=20, stone=20)
    for _ in range(10):
        network.convert_surplus()
    assert (network["wood"], network["stone"]) == (15, 20)


@pytest.mark.parametrize("populations", [(1,), (5,), (2, 3)])
def test_quantity_follows_the_population(populations):
    network = make_network(*populations)
    network.set_reserve("wood", 0)
    fill(network, wood=20)
    network.convert_surplus()
    assert network["wood"] == 20 - PER_TURN * sum(populations)


def test_nothing_is_lost_below_one_coin():
    network = make_network(1)
    network.set_reserve("wood", 0)
    fill(network, wood=RATE)
    for _ in range(RATE // PER_TURN):
        network.convert_surplus()
    assert (network["wood"], network["gold"], network.cities[0].converted) == (0, 1, 0)


def test_units_already_converted_are_pooled():
    network = make_network(1, 1)
    for city in network.cities:
        city.converted = RATE // 2 + 1
    assert network.convert_surplus() == 1
    assert sum(city.converted for city in network.cities) == 2


def test_the_most_abundant_goes_first():
    network = make_network(1)
    network.set_reserve("wood", 0)
    network.set_reserve("iron", 0)
    fill(network, wood=18, iron=4)
    network.convert_surplus()
    assert (network["wood"], network["iron"]) == (18 - PER_TURN, 4)


def test_gold_is_never_converted(network):
    fill(network, gold=1000)
    assert network.convert_surplus() == 0 and network["gold"] == 1000


def test_default_reserve_follows_the_warehouse(network):
    [city] = network.cities
    network.set_reserve("wood", network.capacity("wood"))
    network.set_reserve("stone", 12)
    city.warehouse = 2
    assert (network.reserve("wood"), network.reserve("stone")) == (network.capacity("wood"), 12)


def test_reserve_of_a_network_is_the_sum_of_its_cities():
    network = make_network(1, 1, 1)
    network.cities[1].warehouse = 1  # 20 + 30 + 20
    assert network.reserve("wood") == 70
    network.set_reserve("wood", 35)
    assert network.reserve("wood") == 35
    assert [city.reserve("wood") for city in network.cities] == [10, 15, 10]
    alone, others = network.cities[:1], network.cities[1:]
    assert Network(alone, network.cities).reserve("wood") == 10
    assert Network(others, network.cities).reserve("wood") == 25
    network.set_reserve("wood", 70)
    assert all(city.reserves == {} for city in network.cities)


def test_a_new_city_keeps_everything_when_it_joins():
    network = make_network(1)
    network.set_reserve("wood", 5)
    newcomer = City("Y", 0, 9, None)
    cities = [*network.cities, newcomer]
    assert Network(cities, cities).reserve("wood") == 5 + gc.CITY_STORAGE
