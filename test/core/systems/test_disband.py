"""Tests de la démobilisation : ce qu'elle rend, et quand elle est refusée."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.actions import UnitDisbanded, UnitRemoved
from core.game_engine import GameEngine
from core.relations import Status
from core.systems.disband import disband_error
from core.systems.economy import Economy
from core.systems.networks import city_networks
from world.unit import UNIT_CLASS_MAP, UnitType


@pytest.fixture
def engine():
    """Ligne de 12 tuiles, ville du joueur sur 0-2, mer en 3."""
    state = make_state(make_grid_map(12, 1, water={3}), ai_kingdoms=1)
    add_city(state, 0, 1, [0, 2])
    return GameEngine(state)


def stock(engine, owner=0):
    return dict(engine.state.player_resources[owner])


def test_saves_the_upkeep_and_returns_half_the_materials(engine):
    archer = engine.spawn_unit(UnitType.ARCHER, 1, 0)
    boat = engine.spawn_unit(UnitType.BOAT, 3, 0)
    before = Economy.upkeep_by_kingdom(engine.state)[0]
    plan = engine.disband_plan([archer, boat], 0)
    assert engine.state.units == [archer, boat] and stock(engine)["wood"] == 0  # simple prévision
    assert (plan.upkeep, plan.materials) == (2, {"wood": 15})
    done = engine.disband_units([archer, boat, archer], 0)
    assert done.units == [archer, boat] and done.materials == plan.materials
    assert stock(engine)["wood"] == 15 and stock(engine)["gold"] == 0
    assert engine.state.units == [] and not engine.state.map.tiles[1].units
    assert before - Economy.upkeep_by_kingdom(engine.state)[0] == plan.upkeep


@pytest.mark.parametrize("unit_type", list(UnitType))
def test_recruiting_to_disband_always_costs(engine, unit_type):
    cost = engine.unit_cost(unit_type)
    unit = engine.spawn_unit(unit_type, 3 if unit_type is UnitType.BOAT else 1, 0)
    back = engine.disband_units([unit], 0).materials
    assert cost["gold"] > 0 and "gold" not in back
    assert all(amount <= cost[name] / 2 for name, amount in back.items())


def test_wounds_and_distance_reduce_what_comes_back(engine):
    hurt = engine.spawn_unit(UnitType.ARTILLERY, 1, 0)
    hurt.hp = hurt.BASE_HP / 2
    far = engine.spawn_unit(UnitType.ARTILLERY, 8, 0)
    assert engine.disband_plan([hurt], 0).materials == {"wood": 5, "iron": 3}
    assert engine.disband_plan([far], 0).materials == {}


def test_refused_after_acting_or_next_to_an_enemy(engine):
    state = engine.state
    soldier = engine.spawn_unit(UnitType.SOLDIER, 6, 0)
    foreign = engine.spawn_unit(UnitType.SOLDIER, 7, 1)
    assert "contact" in disband_error(state, soldier, 0)
    assert "pas à vous" in disband_error(state, foreign, 0)
    state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    assert disband_error(state, soldier, 0) is None
    soldier.has_moved = True
    assert "déjà agi" in disband_error(state, soldier, 0)
    plan = engine.disband_units([soldier, foreign], 0)
    assert not plan.units and len(plan.refused) == 2 and len(state.units) == 2


def test_the_last_hope_of_a_kingdom_stays():
    engine = GameEngine(make_state(make_grid_map(5, 1)))
    colons = [engine.spawn_unit(UnitType.COLON, t, 0) for t in (1, 3)]
    plan = engine.disband_units(colons, 0)
    assert plan.units == colons[:1] and "dernier colon" in plan.refused[colons[1]]


def test_materials_are_spread_so_that_a_cut_network_loses_nothing(engine):
    from world.construction import Road

    state = engine.state
    add_city(state, 0, 5, [4])
    for tile_id in (4, 5):
        state.map.tiles[tile_id].constructions.append(Road(state.map.tiles[tile_id]))
    other = add_city(state, 0, 7, [6])
    for tile_id in (6, 7):
        state.map.tiles[tile_id].constructions.append(Road(state.map.tiles[tile_id]))
    linked = state.cities[1]
    linked.stock["wood"], other.stock["wood"] = 19, 5
    network = city_networks(state, 0)[1]
    network.deposit("wood", 16)
    assert (linked.stock["wood"], other.stock["wood"]) == (20, 20)
    network.deposit("wood", 10)  # plus de place nulle part : le surplus se partage
    assert (linked.stock["wood"], other.stock["wood"]) == (25, 25)


def test_is_announced_before_the_unit_leaves(engine):
    received = []
    engine.on_action = received.append
    unit = engine.spawn_unit(UnitType.SOLDIER, 1, 0)
    engine.disband_units([unit], 0)
    assert received[1:] == [UnitDisbanded(unit), UnitRemoved(unit)]


def test_every_recruit_has_an_upkeep_to_save():
    free = [cls for cls in UNIT_CLASS_MAP.values() if not cls.UPKEEP_COST]
    assert free == [UNIT_CLASS_MAP[UnitType.COLON]]
