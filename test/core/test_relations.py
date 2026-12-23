"""Relations entre royaumes : hostilité partagée par le combat, le déplacement et la capture."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.occupation import occupier
from core.relations import (
    DiplomacyState, Proposal, Status, are_allied, are_hostile, can_capture, closed_centers, friends_of,
)
from core.systems.combat import Combat
from core.systems.movement import Movement
from helpers import MockGameState, make_linear_map
from world.unit import UnitType


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(7, 1), ai_kingdoms=2))


def set_status(state, a, b, status, since=0):
    relation = state.diplomacy.edit(a, b)
    relation.status, relation.since = status, since


def test_everyone_is_hostile_by_default(engine):
    assert are_hostile(engine.state, 0, 1) and are_hostile(engine.state, 1, 2)
    assert not are_hostile(engine.state, 1, 1)
    assert friends_of(engine.state, 0) == frozenset()
    assert are_hostile(MockGameState(make_linear_map(2)), 0, 1)  # sans diplomatie


@pytest.mark.parametrize("status", [Status.NEUTRAL, Status.ALLIANCE])
def test_peace_is_mutual_and_concerns_one_pair(engine, status):
    state = engine.state
    set_status(state, 1, 0, status)
    assert not are_hostile(state, 0, 1) and not are_hostile(state, 1, 0)
    assert are_hostile(state, 0, 2)
    assert friends_of(state, 0) == {1} and friends_of(state, 2) == frozenset()
    assert are_allied(state, 0, 1) == (status is Status.ALLIANCE)


def test_units_in_peace_let_each_other_through_without_fighting(engine):
    state = engine.state
    mine = engine.spawn_unit(UnitType.SOLDIER, 0, 0)
    engine.spawn_unit(UnitType.SOLDIER, 1, 1)
    assert 2 not in Movement.get_reachable_tiles(state, mine)
    set_status(state, 0, 1, Status.NEUTRAL)
    assert Movement.get_reachable_tiles(state, mine) >= {2}
    assert 1 not in Movement.get_reachable_tiles(state, mine)
    assert not engine.attack_unit(mine, 1)["success"]


def test_splash_spares_a_kingdom_in_peace(engine):
    state = engine.state
    gun = engine.spawn_unit(UnitType.ARTILLERY, 0, 0)
    target = engine.spawn_unit(UnitType.SOLDIER, 2, 1)
    bystander = engine.spawn_unit(UnitType.SOLDIER, 3, 2)
    assert [unit for unit, _ in Combat.compute_splash(state, gun, target)] == [bystander]
    set_status(state, 0, 2, Status.NEUTRAL)
    assert Combat.compute_splash(state, gun, target) == []


def test_a_city_is_only_entered_during_an_older_war(engine):
    state = engine.state
    add_city(state, 1, 1)
    unit = engine.spawn_unit(UnitType.SOLDIER, 0, 0)
    set_status(state, 0, 1, Status.NEUTRAL)
    assert closed_centers(state, 0) == {1} and closed_centers(state, 1) == set()
    assert not engine.move_unit(unit, 1)
    set_status(state, 0, 1, Status.WAR, since=state.turn)
    assert not can_capture(state, 0, 1) and not engine.move_unit(unit, 1)
    state.turn += 1
    assert engine.move_unit(unit, 1)
    assert occupier(state, state.cities[0]) is unit


def test_serialization_keeps_everything():
    diplomacy = DiplomacyState()
    relation = diplomacy.edit(2, 1)
    relation.status, relation.trade, relation.truce_until = Status.ALLIANCE, True, 12
    diplomacy.met = {0: {1, 2}}
    diplomacy.reputation[1] = -20
    diplomacy.influence[0, 3] = 40
    diplomacy.gifts[0, 3] = 5
    diplomacy.proposals.append(Proposal("exchange", 0, 1, 3, 5, "wood", True))
    diplomacy.refusals[0, 1, "peace"] = 4
    diplomacy.news[0] = [("Paix", "success")]
    import json

    assert DiplomacyState.deserialize(json.loads(json.dumps(diplomacy.serialize()))) == diplomacy
    assert DiplomacyState.deserialize(None) == DiplomacyState(default=Status.WAR)
