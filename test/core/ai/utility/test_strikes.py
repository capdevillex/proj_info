"""Tests de la recherche tactique à un coup."""
from ai_helpers import make_grid_map, make_state
from core.ai.utility.strikes import best_strike, exposure, ghost
from core.game_engine import GameEngine
from world.construction import Fort
from world.unit import UnitType

W = 7


def make_engine():
    return GameEngine(make_state(make_grid_map(W, W), ai_kingdoms=1))


def search(engine, unit, positions, caution=0.7, bonus=None):
    enemies = {u.tile_id: u for u in engine.state.units if u.owner != unit.owner}
    return best_strike(engine.state, unit, set(positions), enemies, caution, bonus)


def test_archer_shoots_from_beyond_the_riposte():
    engine = make_engine()
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    strike = search(engine, archer, [0, 1, 2])
    assert (strike.tile_id, strike.target_id) == (1, 3)


def test_prefers_the_target_it_can_kill():
    engine = make_engine()
    soldier = engine.spawn_unit(UnitType.SOLDIER, W, owner=1)
    engine.spawn_unit(UnitType.ARCHER, 0, owner=0)
    wounded = engine.spawn_unit(UnitType.ARCHER, W + 1, owner=0)
    wounded.hp = 2
    assert search(engine, soldier, [W]).target_id == W + 1


def test_bonus_changes_the_target():
    engine = make_engine()
    archer = engine.spawn_unit(UnitType.ARCHER, W, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, W + 2, owner=0)
    engine.spawn_unit(UnitType.SOLDIER, 3 * W, owner=0)
    assert search(engine, archer, [W], bonus=lambda e: 5.0 * (e.tile_id == 3 * W)).target_id == 3 * W
    assert search(engine, archer, [W], bonus=lambda e: 5.0 * (e.tile_id == W + 2)).target_id == W + 2


def test_caution_refuses_a_losing_fight():
    engine = make_engine()
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    archer.hp = 5
    fort_tile = engine.state.map.tiles[1]
    fort_tile.constructions.append(Fort(fort_tile))
    engine.spawn_unit(UnitType.CAVALRY, 1, owner=0)
    assert search(engine, archer, [0], caution=2.0) is None
    assert search(engine, archer, [0], caution=0.0) is not None


def test_no_target_in_range():
    engine = make_engine()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, 5, owner=0)
    assert search(engine, soldier, [0, 1]) is None


def test_search_leaves_the_state_untouched():
    engine = make_engine()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    enemy = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    search(engine, soldier, [0, 1, 2])
    assert (soldier.tile_id, soldier.hp, enemy.hp, soldier.has_attacked) == (0, 100, 100, False)
    assert ghost(soldier, 2).tile_id == 2 and soldier.tile_id == 0


def test_exposure_counts_only_enemies_in_range():
    engine = make_engine()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    near = engine.spawn_unit(UnitType.ARCHER, 2, owner=0)
    far = engine.spawn_unit(UnitType.ARCHER, 5, owner=0)
    assert exposure(engine.state, soldier, [near, far]) == exposure(engine.state, soldier, [near]) > 0
    assert exposure(engine.state, soldier, [far]) == 0


def test_artillery_aims_where_the_blast_hits_most():
    engine = make_engine()
    gun = engine.spawn_unit(UnitType.ARTILLERY, 3 * W, owner=1)
    lone, first, second = 2 * W + 2, 3 * W + 3, 3 * W + 4
    for tile_id in (lone, first, second):
        engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=0)
    assert search(engine, gun, [3 * W], caution=0.0).target_id == first
