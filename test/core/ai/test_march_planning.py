"""Tests des routes, des trajets et du ravitaillement d'AdvancedAI."""
import random

import pytest

from ai_helpers import add_city, discover_all, make_advanced_game, make_grid_map
from config import GameConfig as gc
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from world.unit import UnitType

W, H = 24, 3


def start_turn(engine, ai):
    """Prépare l'IA à décider, sans la faire jouer."""
    ai.state, ai.engine = engine.state, engine
    ai._begin_turn()
    ai.observe()


def test_reach_is_limited_to_what_can_be_resupplied():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    discover_all(engine)
    supply_edge = Logistics.SUPPLY_RANGE
    soldier = engine.spawn_unit(UnitType.SOLDIER, supply_edge, owner=1)
    start_turn(engine, ai)
    assert supply_edge + 3 in ai.reachable(soldier)

    soldier.turns_without_supply = Logistics.GRACE_TURNS
    start_turn(engine, ai)
    assert ai.reachable(soldier) <= ai.supplied


def test_unit_returns_before_the_end_of_grace():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    discover_all(engine)
    soldier = engine.spawn_unit(UnitType.SOLDIER, Logistics.SUPPLY_RANGE + 3, owner=1)
    soldier.turns_without_supply = Logistics.GRACE_TURNS
    start_turn(engine, ai)
    assert ai.resupply(soldier)
    assert Logistics.is_supplied(engine.state, soldier)


def test_unit_without_way_back_is_not_paralysed():
    water = {x + y * W for y in range(H) for x in (10, 11)}
    engine, ai = make_advanced_game(make_grid_map(W, H, water=water))
    add_city(engine.state, 1, 0)
    discover_all(engine)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 20, owner=1)
    start_turn(engine, ai)
    assert ai.reachable(soldier)
    assert not ai.resupply(soldier)


# Un colon ou une autre unité occupait la seule place ravitaillée à portée d'un soldat avec les
# graines 6, 11, 12, 16 et 26 ; les autres ont piégé des corrections incomplètes
@pytest.mark.parametrize("seed", [0, 1, 2, 3, 6, 8, 11, 12, 16, 26, 51, 99])
def test_nobody_dies_of_attrition(monkeypatch, seed):
    # Extension et nom des villes sont tirés au sort : ce hasard-là est propre au test
    chance = random.Random(seed)
    monkeypatch.setattr("world.city.random", chance)
    monkeypatch.setattr("core.game_engine.random", chance)
    # Une tempête ou une solde impayée blesseraient aussi les soldats
    monkeypatch.setattr(gc, "EVENT_CHANCE", 0)
    monkeypatch.setattr("core.systems.economy.UNPAID_DAMAGE_RATIO", 0)
    engine, ai = make_advanced_game(make_grid_map(W, H), exploration=1.0)
    add_city(engine.state, 1, 0, tiles=[1, W, W + 1])
    soldiers = [engine.spawn_unit(UnitType.SOLDIER, t, owner=1) for t in (0, 1, W)]
    engine.state.player_resources[1]["gold"] = 10_000
    for _ in range(40):
        engine.end_turn()
    assert all(s in engine.state.units and s.hp == s.BASE_HP for s in soldiers)


def test_links_its_cities_by_road():
    engine, ai = make_advanced_game(make_grid_map(W, H))
    owned = [add_city(engine.state, 1, center) for center in (0, 7)]
    discover_all(engine)
    for _ in range(4):
        for city in owned:
            city.stock.update(wood=20, stone=20)
        engine.end_turn()
    assert all(Movement.has_road(engine.state.map.tiles[t]) for t in range(8))


def test_roads_leave_materials_for_buildings():
    from core.ai.march_planning import ROAD_STOCK_RESERVE

    engine, ai = make_advanced_game(make_grid_map(W, H))
    add_city(engine.state, 1, 0)
    add_city(engine.state, 1, 7)
    discover_all(engine)
    engine.state.player_resources[1].update(wood=ROAD_STOCK_RESERVE, stone=100)
    start_turn(engine, ai)
    ai.manage_roads()
    assert not any(t.constructions for t in engine.state.map.tiles.values())
