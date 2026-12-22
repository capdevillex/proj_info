"""Tests des choix tactiques d'une unité."""
import pytest

from ai_helpers import make_grid_map, make_state
from core.ai.tactics import Tactics, power, worth
from core.game_engine import GameEngine
from core.placement import hop_distances
from world.biome import Biome
from world.unit import UnitType

W, H = 9, 5


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(W, H), ai_kingdoms=1))


def tactics_for(engine):
    tactics = Tactics(engine.state, lambda t: hop_distances(engine.state.map, [t], 6))
    tactics.watch(u for u in engine.state.units if u.owner == 0 and u.BASE_ATTACK > 0)
    return tactics


def best_attack(engine, unit, positions=None, aggression=0.5):
    enemies = [u for u in engine.state.units if u.owner == 0]
    positions = {unit.tile_id} if positions is None else positions
    return tactics_for(engine).best_attack(unit, positions, enemies, aggression)


def test_refuses_a_losing_exchange(engine):
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    archer.hp = 3
    engine.spawn_unit(UnitType.CAVALRY, 1, owner=0)
    assert best_attack(engine, archer) is None


def test_prefers_the_target_it_counters(engine):
    cavalry = engine.spawn_unit(UnitType.CAVALRY, 1, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    engine.spawn_unit(UnitType.ARCHER, 2, owner=0)
    assert best_attack(engine, cavalry, aggression=1.0).target == 2


def test_archer_shoots_from_out_of_reach(engine):
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    attack = best_attack(engine, archer, positions={1, 2})
    assert attack.position == 1  # deux tuiles : le soldat ne riposte pas


def test_archer_uses_high_ground(engine):
    engine.state.map.tiles[1].biome = Biome.MOUNTAIN
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    assert best_attack(engine, archer, positions={1, W + 2}).position == 1


def test_danger_decreases_with_distance_and_cover(engine):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    engine.spawn_unit(UnitType.CAVALRY, 4, owner=0)
    engine.state.map.tiles[W + 4].biome = Biome.MOUNTAIN
    tactics = tactics_for(engine)
    assert tactics.danger(soldier, 3) > tactics.danger(soldier, 2) > 0
    assert tactics.danger(soldier, W + 4) < tactics.danger(soldier, 3)


def test_evaluation_changes_nothing(engine):
    archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
    enemy = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    best_attack(engine, archer, positions={1, 2})
    assert (archer.tile_id, archer.hp, enemy.hp) == (0, archer.BASE_HP, enemy.BASE_HP)


def test_power_and_worth(engine):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0)
    full = power(soldier)
    soldier.hp /= 2
    assert power(soldier) == full / 2
    assert worth(engine.spawn_unit(UnitType.ARTILLERY, 1)) > worth(soldier) > 0
