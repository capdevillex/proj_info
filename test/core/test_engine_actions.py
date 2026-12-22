"""Tests des actions annoncées par le moteur à son abonné (core/actions.py)."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.actions import CityFounded, UnitAttacked, UnitMoved, UnitRemoved, UnitSpawned
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.systems.movement import Movement
from world.city import City
from world.unit import Unit, UnitType


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(6, 1), ai_kingdoms=1))


@pytest.fixture
def actions(engine):
    """Actions annoncées, dans l'ordre."""
    received = []
    engine.on_action = received.append
    return received


def test_spawn_and_move(engine, actions):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    assert engine.move_unit(soldier, 2)
    assert not engine.move_unit(soldier, 1)  # refusé : rien à annoncer
    assert actions == [UnitSpawned(soldier), UnitMoved(soldier, 0, False)]


def test_capture_is_reported_with_the_move(engine, actions):
    add_city(engine.state, 1, 1)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    engine.move_unit(soldier, 1)
    assert actions[-1] == UnitMoved(soldier, 3, captured=True)


def test_attack_is_announced_before_the_dead_are_removed(engine, actions):
    attacker = engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    victim = engine.spawn_unit(UnitType.SOLDIER, 1, owner=1)
    victim.hp = 1
    present = []
    engine.on_action = lambda action: (actions.append(action), present.append(victim in engine.state.units))
    assert not engine.attack_unit(attacker, 5)["success"]
    engine.attack_unit(attacker, 1)
    assert [type(action) for action in actions[2:]] == [UnitAttacked, UnitRemoved]
    assert present == [True, True] and victim not in engine.state.units
    assert actions[2].defender is victim and actions[2].counter_damage == 0


def test_founding_a_city(engine, actions):
    colon = engine.spawn_unit(UnitType.COLON, 2, owner=0)
    assert engine.found_city(colon)
    assert actions[1:] == [CityFounded(colon), UnitRemoved(colon)]


def test_merchants_moving_by_themselves_are_announced(engine, actions):
    west = add_city(engine.state, 0, 0, [1])
    add_city(engine.state, 0, 5, [4])
    west.stock["wood"] = 20
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, owner=0)
    engine.end_turn()
    assert actions[1:] == [UnitMoved(merchant, 1)] and merchant.tile_id != 1


def test_failing_listener_does_not_stop_the_game(engine):
    def fail(action):
        raise RuntimeError

    engine.on_action = fail
    assert engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    assert engine.on_action is None


def test_path_of_a_unit_that_has_already_moved(engine):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    engine.move_unit(soldier, 3)
    map_ = engine.state.map
    assert Movement.get_path_between(map_, soldier, 0, 3) == [0, 1, 2, 3]
    assert Movement.get_path_between(map_, soldier, 0, 3, max_movement=2) == []


def test_listening_does_not_change_the_game():
    """Avec ou sans abonné, la même partie d'IA se déroule à l'identique, hasard compris."""
    outcomes = []
    for listening in (False, True):
        random.seed(5)
        Unit._unit_counter = City._next_id = 0
        engine = GameEngine(make_state(make_grid_map(9, 9), ai_kingdoms=2), random.Random(5))
        engine.setup_start_units()
        register_controllers(engine, random.Random(5))
        received = []
        if listening:
            engine.on_action = received.append
        for _ in range(25):
            engine.end_turn()
        assert bool(received) is listening
        state = engine.state
        outcomes.append((
            [vars(unit) for unit in state.units],
            [(city.name, city.owner, city.tile_ids, city.stock) for city in state.cities],
            random.getstate(),
        ))
    assert outcomes[0] == outcomes[1]
