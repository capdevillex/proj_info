"""Tests de la conversion des surplus d'une ville en or."""
import pytest

from config import GameConfig as gc
from world.city import City

PER_TURN, RATE = gc.CITY_CONVERSION_PER_INHABITANT, gc.CITY_CONVERSION_RATE


@pytest.fixture
def city():
    city = City("X", 0, 0, None)
    city.population = 5
    return city


def test_only_the_overflow_is_converted_by_default(city):
    city.stock.update(wood=gc.CITY_STORAGE)
    assert city.convert_surplus() == 0 and city.stock["wood"] == gc.CITY_STORAGE
    city.stock.update(wood=gc.CITY_STORAGE + 3)
    city.convert_surplus()
    assert (city.stock["wood"], city.converted) == (gc.CITY_STORAGE, 3)


def test_conversion_stops_at_the_reserve(city):
    city.set_reserve("wood", 15)
    city.stock.update(wood=20, stone=20)
    for _ in range(10):
        city.convert_surplus()
    assert (city.stock["wood"], city.stock["stone"]) == (15, 20)


def test_quantity_follows_the_population(city):
    city.set_reserve("wood", 0)
    for population in (1, 5):
        city.population = population
        city.stock["wood"] = 20
        city.convert_surplus()
        assert city.stock["wood"] == 20 - PER_TURN * population


def test_nothing_is_lost_below_one_coin(city):
    city.population = 1
    city.set_reserve("wood", 0)
    city.stock["wood"] = RATE
    for _ in range(RATE // PER_TURN):
        city.convert_surplus()
    assert (city.stock["wood"], city.stock["gold"], city.converted) == (0, 1, 0)


def test_the_most_abundant_goes_first(city):
    city.population = 1
    city.set_reserve("wood", 0)
    city.set_reserve("iron", 0)
    city.stock.update(wood=18, iron=4)
    city.convert_surplus()
    assert (city.stock["wood"], city.stock["iron"]) == (18 - PER_TURN, 4)


def test_gold_is_never_converted(city):
    city.stock["gold"] = 1000
    assert city.convert_surplus() == 0 and city.stock["gold"] == 1000


def test_default_reserve_follows_the_warehouse(city):
    city.set_reserve("wood", city.capacity("wood"))
    city.set_reserve("stone", 12)
    city.warehouse = 2
    assert (city.reserve("wood"), city.reserve("stone")) == (city.capacity("wood"), 12)
