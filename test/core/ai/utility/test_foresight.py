"""Tests de la simulation d'ouverture."""
from config import GameConfig as gc
from core.ai.utility.foresight import TileYield, city_outlook, tile_yield
from helpers import make_tile
from world.biome import Biome
from world.resources import Resource

BARREN = TileYield(stone=1)
FERTILE = TileYield(food=3, built_food=3)
GOLD = TileYield(gold=2, built_gold=2)


def test_barren_city_only_earns_its_base_income():
    assert city_outlook(BARREN, [BARREN] * 6, 30) == 30 * gc.CITY_BASE_PRODUCTION["gold"]


def test_starting_stock_speeds_up_the_opening():
    ruined = city_outlook(FERTILE, [GOLD] * 6, 30, stock={})
    assert city_outlook(FERTILE, [GOLD] * 6, 30) > ruined
    assert city_outlook(FERTILE, [GOLD] * 6, 30, stock={"gold": 200, "wood": 50, "stone": 50}) > ruined


def test_food_and_gold_beat_a_barren_site():
    barren = city_outlook(BARREN, [BARREN] * 6, 30)
    assert city_outlook(BARREN, [FERTILE] * 6, 30) > barren
    assert city_outlook(BARREN, [GOLD] * 6, 30) > barren


def test_wood_speeds_up_a_fertile_site():
    wood, poor = TileYield(wood=3), TileYield(food=1, built_food=1)
    # Sans le stock de départ, qui suffit aux premières fermes ; 60 tours pour voir naître les impôts
    assert city_outlook(wood, [poor] * 5, 60, {}) > city_outlook(BARREN, [poor] * 5, 60, {})


def test_waiting_costs():
    assert city_outlook(FERTILE, [FERTILE] * 6, 25) < city_outlook(FERTILE, [FERTILE] * 6, 30)


def test_yield_of_a_tile():
    farm = tile_yield(make_tile(0, biome=Biome.PLAIN, resource=Resource.FOOD2))
    assert (farm.food, farm.built_food) == (2, 2)
    desert = tile_yield(make_tile(0, biome=Biome.DESERT, resource=Resource.FOOD2))
    assert (desert.food, desert.built_food) == (2, 0)
    assert tile_yield(make_tile(0, resource=Resource.NONE)) == TileYield()
