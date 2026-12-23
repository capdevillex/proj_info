"""Tests des phalanges des IA : quand elles en forment, et ce qu'elles pensent de celles d'en face."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.ai.factory import create_ai
from core.ai.formation import form_phalanxes, headcount
from core.ai.tactics import power
from core.game_engine import GameEngine
from world.unit import UnitType

W = 9
CENTER, FAR = 40, 43  # le milieu, et l'autre rive d'un bras de mer, trois tuiles plus à l'est
SEA = set(range(6, W * W, W))


@pytest.fixture
def engine():
    state = make_state(make_grid_map(W, W, water=SEA), ai_kingdoms=1)
    state.get_kingdom(1).researched |= {"forge", "phalange", "cartographie", "navigation"}
    return GameEngine(state)


def trio(engine, *tiles):
    return [engine.spawn_unit(UnitType.SOLDIER, t, 1) for t in tiles or (CENTER, CENTER - 1, CENTER - W)]


def riders(engine):
    return [engine.spawn_unit(UnitType.CAVALRY, t, 0) for t in (FAR, FAR + W)]


def formed(engine, units, foes):
    gone = form_phalanxes(engine, 1, units, foes)
    return [u for u in engine.state.units if u.unit_type is UnitType.PHALANX], gone


def test_gathers_in_front_of_the_enemy(engine):
    units = trio(engine)
    foes = riders(engine)
    phalanxes, gone = formed(engine, units, foes)
    assert len(phalanxes) == 1 and set(gone) == set(units)
    assert headcount(phalanxes) == 3


@pytest.mark.parametrize("foes", [(), (UnitType.CAVALRY,), (UnitType.ARTILLERY, UnitType.ARCHER)])
def test_not_without_enough_enemies_nor_against_its_counters(engine, foes):
    units = trio(engine)
    foes = [engine.spawn_unit(kind, FAR + i * W, 0) for i, kind in enumerate(foes)]
    assert formed(engine, units, foes) == ([], [])


def test_not_with_exhausted_soldiers_nor_without_the_technology(engine):
    units = trio(engine)
    foes = riders(engine)
    for unit in units:
        unit.hp = 40
    assert formed(engine, units, foes) == ([], [])
    for unit in units:
        unit.hp = unit.BASE_HP
    engine.state.get_kingdom(1).researched.remove("phalange")
    assert formed(engine, units, foes) == ([], [])


def test_a_garrison_becomes_the_phalanx_and_never_leaves(engine):
    units = trio(engine)
    add_city(engine.state, 1, units[1].tile_id)
    foes = riders(engine)
    phalanxes, _ = formed(engine, units, foes)
    # Le soldat de la ville ne touche qu'un des deux autres : mieux vaut attendre
    assert not phalanxes
    engine.state.cities.clear()
    add_city(engine.state, 1, CENTER)
    phalanxes, _ = formed(engine, units, foes)
    assert [u.tile_id for u in phalanxes] == [CENTER]


def test_an_enemy_phalanx_counts_as_its_soldiers(engine):
    units = trio(engine)
    before = sum(map(power, units))
    assert power(engine.form_phalanx(units, 1)) == pytest.approx(before)


@pytest.mark.parametrize("kind", ["basic", "advanced", "utility", "city_state"])
def test_every_ai_forms_one_to_hold_a_threatened_city(engine, kind):
    """Une phalange attend sur l'autre rive : la garnison se resserre."""
    state = engine.state
    city = add_city(state, 1, CENTER, [CENTER - 1, CENTER - W, CENTER + 1])
    city.stock.update(food=50)
    trio(engine)
    engine.spawn_unit(UnitType.PHALANX, FAR, 0)
    state.get_kingdom(1).ai_params["strategy"] = kind
    ai = create_ai(state.get_kingdom(1), random.Random(0))
    state.current_player = 1
    ai.play_turn(state, engine)
    phalanx, = [u for u in state.units if u.owner == 1 and u.unit_type is UnitType.PHALANX]
    assert phalanx.tile_id == CENTER
