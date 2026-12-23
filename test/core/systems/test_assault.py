"""Tests de l'attaque de groupe : ordre des coups, prévision, arrêt."""
import random

import pytest

from core.systems.assault import forecast, strike
from test_orders import at, make_engine, spawn
from world.unit import UnitType

KINDS = (UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARCHER, UnitType.ARTILLERY, UnitType.COLON)


def attack(engine, units, tile_id):
    return list(strike(engine, units, tile_id))


def ring(engine, *kinds):
    """Une cible au centre, et une unité de chaque sorte sur une tuile voisine."""
    foe = spawn(engine, at(5, 2), owner=1)
    return foe, [spawn(engine, t, k) for t, k in zip((at(4, 2), at(6, 2), at(5, 1), at(5, 3)), kinds)]


def test_those_out_of_reach_of_the_reply_strike_first():
    engine = make_engine()
    foe, (soldier, cavalry) = ring(engine, UnitType.SOLDIER, UnitType.CAVALRY)
    archer = spawn(engine, at(3, 2), UnitType.ARCHER)
    plan = forecast(engine.state, [cavalry, soldier, archer], foe.tile_id)
    assert [blow.attacker for blow in plan.blows] == [archer, soldier, cavalry]
    assert plan.blows[0].counter == 0 < plan.blows[1].counter
    assert not plan.losses and plan.remaining > 0


def test_strikes_stop_when_the_target_falls():
    engine = make_engine()
    foe, units = ring(engine, *[UnitType.SOLDIER] * 4)
    behind = spawn(engine, at(5, 4), owner=1)
    foe.hp = 40
    plan = forecast(engine.state, units, foe.tile_id)
    assert len(plan.blows) == 2 and len(plan.spared) == 2 and plan.remaining == 0
    results = attack(engine, units, foe.tile_id)
    assert foe not in engine.state.units and len(results) == 2
    assert sum(unit.unit_can_attack() for unit in units) == 2 and behind.hp == behind.BASE_HP


def test_only_those_in_reach_strike_and_nobody_moves():
    engine = make_engine()
    foe, (soldier, colon) = ring(engine, UnitType.SOLDIER, UnitType.COLON)
    far, spent = spawn(engine, at(0)), spawn(engine, at(5, 1))
    spent.has_attacked = True
    group = [soldier, colon, far, spent]
    before = [unit.tile_id for unit in group]
    plan = forecast(engine.state, group, foe.tile_id)
    assert (plan.far, plan.spent, plan.unarmed) == ((far,), (spent,), (colon,))
    assert [unit for unit, _, _ in attack(engine, group, foe.tile_id)] == [soldier]
    assert before == [unit.tile_id for unit in group]
    assert not forecast(engine.state, [far, colon], foe.tile_id).blows
    assert not attack(engine, [far, colon], foe.tile_id)


def test_a_doomed_unit_strikes_last_and_is_announced():
    engine = make_engine()
    foe, (weak, strong) = ring(engine, UnitType.SOLDIER, UnitType.SOLDIER)
    weak.hp = 1
    plan = forecast(engine.state, [weak, strong], foe.tile_id)
    assert [blow.attacker for blow in plan.blows] == [strong, weak] and plan.losses == [weak]
    attack(engine, [weak, strong], foe.tile_id)
    assert weak not in engine.state.units and strong in engine.state.units
    # Si les autres suffisent, elle n'a pas à frapper
    foe.hp, strong.has_attacked, strong.hp = 1, False, 100
    weak = spawn(engine, at(5, 1))
    weak.hp = 1
    assert not forecast(engine.state, [weak, strong], foe.tile_id).losses


def test_orders_follow_the_rule_of_single_attacks():
    """Qui frappe perd son ordre de marche ; qui ne frappe pas le garde."""
    engine = make_engine()
    foe, (soldier, other) = ring(engine, UnitType.SOLDIER, UnitType.SOLDIER)
    for unit, goal in ((soldier, at(0, 0)), (other, at(11, 0))):
        unit.has_moved = True
        assert not engine.orders.give([unit], goal).error
    foe.hp = 1
    [(attacker, _, _)] = attack(engine, [soldier, other], foe.tile_id)
    spared = other if attacker is soldier else soldier
    assert engine.orders.get(attacker) is None and engine.orders.get(spared) is not None


def test_a_target_lost_from_sight_is_left_alone():
    engine = make_engine()
    foe, units = ring(engine, UnitType.ARCHER, UnitType.ARCHER)
    engine.state.use_fow = True
    engine.state.visibility = 0
    assert not attack(engine, units, foe.tile_id) and foe.hp == foe.BASE_HP


@pytest.mark.parametrize("seed", range(40))
def test_forecast_is_what_happens(seed):
    rng = random.Random(seed)
    engine = make_engine()
    spots = rng.sample(range(60), rng.randint(3, 14))
    foe = spawn(engine, spots[0], rng.choice(KINDS), owner=1)
    units = [spawn(engine, t, rng.choice(KINDS)) for t in spots[1:]]
    for unit in (foe, *units):
        unit.hp = unit.BASE_HP * rng.choice((0.05, 0.3, 1))
    plan = forecast(engine.state, units, foe.tile_id)
    before = {unit: unit.hp for unit in units}
    results = attack(engine, rng.sample(units, len(units)), foe.tile_id)
    assert [unit for unit, _, _ in results] == [blow.attacker for blow in plan.blows]
    for (_, _, result), blow in zip(results, plan.blows):
        assert result["damage"] == pytest.approx(blow.damage)
        assert result["counter_damage"] == pytest.approx(blow.counter)
    assert max(0, foe.hp) == pytest.approx(plan.remaining)
    assert [u for u in units if u not in engine.state.units] == sorted(plan.losses, key=units.index)
    struck = {blow.attacker for blow in plan.blows}
    assert all(unit.hp == hp for unit, hp in before.items() if unit not in struck)
