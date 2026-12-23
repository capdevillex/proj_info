"""Tests de la conduite de la guerre d'AdvancedAI."""
from ai_helpers import add_city, discover_all, make_advanced_game, make_grid_map
from core.systems.movement import Movement
from core.occupation import occupier
from world.unit import UnitType

W, H = 20, 5
ROW = 2 * W  # rangée du milieu
TARGET = ROW + 9


def make_war(water=(), **params):
    """Un royaume IA à gauche, une ville ennemie à droite, toute la carte découverte."""
    engine, ai = make_advanced_game(make_grid_map(W, H, water=water), **params)
    add_city(engine.state, 1, ROW, tiles=[ROW + 1, ROW + 2, ROW - W, ROW + W])
    enemy_city = add_city(engine.state, 0, TARGET, tiles=[TARGET - 1])
    discover_all(engine)
    ai.known_cities = {TARGET: 0}
    return engine, ai, enemy_city


def play(engine, ai):
    ai.play_turn(engine.state, engine)


def test_targets_a_city_reachable_by_land():
    engine, ai, _ = make_war()
    play(engine, ai)
    assert ai.objective == TARGET


def test_targets_a_city_across_the_sea():
    engine, ai, _ = make_war(water={x + y * W for y in range(H) for x in (4, 5)})
    play(engine, ai)
    assert ai.objective == TARGET


def test_enters_an_empty_city():
    engine, ai, city = make_war()
    engine.spawn_unit(UnitType.SOLDIER, TARGET - 1, owner=1)
    play(engine, ai)
    assert occupier(engine.state, city) is not None


def test_kills_the_garrison_then_enters_the_same_turn():
    engine, ai, city = make_war(aggression=1.0)
    garrison = engine.spawn_unit(UnitType.SOLDIER, TARGET, owner=0)
    garrison.hp = 3
    engine.spawn_unit(UnitType.ARCHER, TARGET - 2, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, TARGET - 3, owner=1)
    play(engine, ai)
    assert garrison not in engine.state.units
    assert occupier(engine.state, city) is not None


def test_gathers_before_attacking():
    engine, ai, _ = make_war(aggression=0.5)
    for i in range(3):
        engine.spawn_unit(UnitType.SOLDIER, TARGET + i * W - W, owner=0)
    soldiers = [engine.spawn_unit(UnitType.SOLDIER, ROW + 1 + i, owner=1) for i in range(2)]
    for _ in range(3):
        play(engine, ai)
        for unit in soldiers:
            unit.reset_turn()
    assert ai._assaulting is None
    assert all(engine.state.map.dist(u.tile_id, TARGET) > 3 for u in soldiers)


def test_road_brings_supply_to_the_front():
    engine, ai, _ = make_war()
    engine.state.player_resources[1].update(wood=200, stone=200)
    for _ in range(4):
        play(engine, ai)
    assert all(Movement.has_road(engine.state.map.tiles[t]) for t in range(ROW, TARGET - 1))
    assert TARGET in ai.supplied


def test_wounded_unit_retreats():
    engine, ai, _ = make_war()
    wounded = engine.spawn_unit(UnitType.SOLDIER, ROW + 4, owner=1)
    guard = engine.spawn_unit(UnitType.SOLDIER, ROW, owner=1)
    wounded.hp = 10
    engine.spawn_unit(UnitType.CAVALRY, ROW + 6, owner=0)
    play(engine, ai)
    assert wounded.tile_id < ROW + 4 or wounded.tile_id % W < 4
    assert guard in engine.state.units


def test_threatened_city_is_garrisoned():
    engine, ai, _ = make_war()
    guard = engine.spawn_unit(UnitType.SOLDIER, ROW + 1, owner=1)
    engine.spawn_unit(UnitType.ARCHER, ROW + 3, owner=0)
    play(engine, ai)
    assert guard.tile_id == ROW


def test_artillery_stays_behind():
    engine, ai, _ = make_war(aggression=1.0)
    engine.spawn_unit(UnitType.SOLDIER, TARGET, owner=0)
    artillery = engine.spawn_unit(UnitType.ARTILLERY, TARGET - 4, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, TARGET - 1, owner=1)  # observe le tir
    play(engine, ai)
    assert artillery.has_attacked
    assert engine.state.map.dist(artillery.tile_id, TARGET) >= 2
