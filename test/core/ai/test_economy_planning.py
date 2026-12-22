"""Tests de la gestion économique d'AdvancedAI."""
import pytest

from ai_helpers import add_city, discover_all, make_advanced_game, make_grid_map
from config import GameConfig as gc
from core.systems.economy import Economy
from world.biome import Biome
from world.construction import University
from world.resources import Resource
from world.unit import UnitType

W, H = 12, 8
CENTER = 4 * W + 5


@pytest.fixture
def game():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, CENTER, tiles=engine.state.map.tiles[CENTER].neighbors)
    return engine, ai


def play(engine, ai):
    ai.play_turn(engine.state, engine)


def buildings(engine):
    return [c.name for t in engine.state.map.tiles.values() for c in t.constructions if c.name != "Route"]


def set_income(engine, gold):
    """Fixe les revenus lus par l'IA, sans attendre la fin du tour."""
    engine.state.cities[0].production["gold"] = gold


def test_yield_counts_the_building_to_come(game):
    engine, ai = game
    tiles = engine.state.map.tiles
    play(engine, ai)
    ai._yields.clear()
    tiles[0].resource, tiles[1].resource = Resource.GOLD1, Resource.FOOD1
    tiles[2].biome = Biome.WATER
    assert ai.tile_yield(tiles[0]) > ai.tile_yield(tiles[1]) > ai.tile_yield(tiles[3]) > 0
    assert ai.tile_yield(tiles[2]) == 0


def test_buildings_follow_needs(game):
    engine, ai = game
    forest = engine.state.map.tiles[0]
    forest.biome, forest.resource = Biome.FOREST, Resource.WOOD1
    play(engine, ai)
    engine.state.player_resources[1]["wood"] = 0
    assert ai.choose_construction(forest) == "Scierie"
    engine.state.player_resources[1]["wood"] = 500
    assert ai.choose_construction(forest) == "Ferme"


def test_builds_universities_only_when_affordable(game):
    engine, ai = game
    engine.state.player_resources[1].update(University.COST)
    set_income(engine, 1)
    play(engine, ai)
    assert "Université" not in buildings(engine)

    engine.state.player_resources[1].update(University.COST)
    engine.state.map.tiles[CENTER].constructions.clear()
    set_income(engine, 15 * University.UPKEEP)
    play(engine, ai)
    assert "Université" in buildings(engine)


def test_fortifies_a_threatened_city(game):
    engine, ai = game
    engine.state.player_resources[1].update(wood=5, stone=15)
    engine.spawn_unit(UnitType.SOLDIER, CENTER + 2, owner=0)
    play(engine, ai)
    assert [c.name for c in engine.state.map.tiles[CENTER].constructions] == ["Fort"]


def test_upkeep_never_ruins_the_kingdom():
    engine, ai = make_advanced_game(make_grid_map(W, H), aggression=1.0, defense=1.0)
    for tile in engine.state.map.tiles.values():
        tile.resource = Resource.FOOD1
    add_city(engine.state, 1, CENTER, tiles=engine.state.map.tiles[CENTER].neighbors)
    engine.state.player_resources[1].update(gold=60, wood=50, stone=50)
    for _ in range(60):
        engine.end_turn()
    income, upkeep = ai.gold_income(), ai.upkeep()
    assert upkeep <= income or engine.state.player_resources[1]["gold"] > 0


def test_invests_in_a_tile_to_afford_a_colon_sooner(game):
    engine, ai = game
    discover_all(engine)
    engine.state.map.tiles[CENTER + 2].resource = Resource.GOLD1
    engine.state.player_resources[1]["gold"] = gc.TILE_BUY_COST["gold"]
    play(engine, ai)
    assert CENTER + 2 in engine.state.cities[0].tile_ids


def test_reserved_site_does_not_block_the_opposite_shore():
    engine, ai = make_advanced_game(make_grid_map(7, 1, water={2}))
    ai.state, ai.engine = engine.state, engine
    ai.known = set(engine.state.map.tiles)
    ai._claimed_sites = {10: 0}
    assert 1 in ai._tiles_near_cities()
    assert 3 not in ai._tiles_near_cities()


def test_sends_colons_to_distinct_sites():
    engine, ai = make_advanced_game(make_grid_map(30, 8), expansion=1.0)
    for center in (0, 60, 120):
        add_city(engine.state, 1, center, tiles=[center + 1, center + 2])
    discover_all(engine)
    engine.state.player_resources[1]["gold"] = 500
    play(engine, ai)
    sites = list(ai._claimed_sites.values())
    assert len(sites) >= 2
    dist = engine.state.map.dist
    assert all(dist(a, b) >= 5 for i, a in enumerate(sites) for b in sites[:i])


def test_recruits_a_mixed_army(game):
    engine, ai = game
    set_income(engine, 100)
    ai.state, ai.engine = engine.state, engine
    ai._begin_turn()
    ai.observe()
    engine.state.player_resources[1].update(gold=1000, wood=100, iron=100)
    assert ai.choose_unit_type() is UnitType.SOLDIER
    for tile_id in (0, 1, 2):
        engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=1)
    assert ai.choose_unit_type() is not UnitType.SOLDIER


def test_economy_update_accepts_the_result(game):
    engine, ai = game
    engine.state.player_resources[1].update(gold=200, wood=200, stone=200)
    play(engine, ai)
    Economy().update(engine.state)
    assert all(v >= 0 for v in engine.state.player_resources[1].values())
