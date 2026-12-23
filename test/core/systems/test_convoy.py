"""Tests de l'horaire commun d'un groupe : ce qui est annoncé est ce qui se passe."""
import random

import pytest

from core.systems import movement
from core.systems.deployment import finish
from core.systems.routes import Pathfinder
from test_orders import at, block, make_engine, open_sea, play_until_done, spawn
from world.biome import Biome
from world.construction import Road
from world.unit import UnitType

KINDS = (UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARTILLERY, UnitType.PLANE)


@pytest.mark.parametrize("seed", range(40))
def test_announced_duration_is_the_real_one(seed, open_sea):
    """Eau, montagnes et unités de toutes sortes, tassées ou non, dont certaines ont déjà bougé."""
    rng = random.Random(seed)
    tiles = [at(x, y) for x in range(12) for y in range(4)]
    water = set(rng.sample(tiles, rng.randrange(0, 16)))
    engine = make_engine(height=4, water=water)
    land = [t for t in tiles if t not in water]
    spots = rng.sample(land, 9)
    units = [spawn(engine, t, rng.choice(KINDS)) for t in spots[:rng.randint(2, 8)]]
    open_sea(*units)
    late = [unit for unit in units if rng.random() < 0.3]
    for unit in late:
        unit.has_moved = True
    plan = engine.orders.give(units, spots[8])
    assert not plan.left_out
    ends = {unit: route.legs[-1][-1] if route.legs else unit.tile_id
            for unit, route in plan.routes.items()}
    for turn in range(1, plan.turns + 1):
        assert any(route.turns >= turn for route in plan.routes.values())
        for unit, route in plan.routes.items():  # chacun est exactement où l'horaire le met
            if route.turns >= turn:
                assert unit.tile_id == route.legs[turn - 1][-1]
        engine.end_turn()  # clôt le tour où cette étape a été jouée…
        if turn < plan.turns:
            engine.orders.end_turn(0)  # …et joue la suivante
    assert not engine.state.orders
    assert all(unit.tile_id == tile_id for unit, tile_id in ends.items())


def test_a_second_group_goes_around_the_schedule_of_the_first():
    engine = make_engine()
    units = block(engine, 10)
    first = engine.orders.give(units[5:], at(9, 2))
    second = engine.orders.give(units[:5], at(6, 2))
    arrivals = {}
    for turn in range(20):  # au tour 0, chacun a déjà joué sa première étape
        for unit in units:
            if unit.id not in engine.state.orders:
                arrivals.setdefault(unit, max(1, turn))
        engine.end_turn()
    assert len({unit.tile_id for unit in units}) == 10
    for plan in (first, second):  # la première étape s'est jouée une fin de tour plus tôt
        assert max(arrivals[unit] for unit in plan.routes) == plan.turns


def test_nobody_waits_when_the_way_is_free():
    engine = make_engine()
    units = [spawn(engine, at(0, y)) for y in range(5)]
    plan = engine.orders.plan(units, at(9, 2))
    alone = max(engine.orders.plan([u], route.legs[-1][-1]).turns for u, route in plan.routes.items())
    assert plan.turns == alone
    assert all(len(leg) > 1 for route in plan.routes.values() for leg in route.legs)


def test_a_place_that_will_be_left_can_be_ordered():
    engine = make_engine(height=2)
    first, second = spawn(engine, at(0)), spawn(engine, at(1))
    engine.orders.give([first], at(6))
    assert first.tile_id == at(3)
    assert "promise" in engine.orders.give([second], at(6)).error
    assert not engine.orders.give([second], at(3)).error  # occupée, mais plus pour longtemps
    play_until_done(engine)
    assert first.tile_id == at(6) and second.tile_id == at(3)


def test_two_units_never_wait_for_each_other():
    """Échanger leurs places d'un coup est impossible : l'une des deux s'écarte d'abord."""
    engine = make_engine(height=2)
    left, right = spawn(engine, at(4)), spawn(engine, at(5))
    marching = engine.orders
    legs = finish(marching._scheduling({left: at(5), right: at(4)},
                                       Pathfinder(engine.state, 0), {left, right}))
    assert sorted(map(len, legs.values())) == [1, 2]


def test_schedule_is_redone_when_something_better_appears():
    """Une route construite en chemin raccourcit la marche."""
    engine = make_engine(height=1)
    soldier = spawn(engine, at(0))
    assert engine.orders.give([soldier], at(11)).turns == 4
    for x in range(12):
        tile = engine.state.map.tiles[at(x)]
        tile.constructions.append(Road(tile))
    engine.end_turn()
    engine.end_turn()
    assert soldier.tile_id == at(9)
    engine.end_turn()
    assert soldier.tile_id == at(11) and not engine.state.orders


def test_preparing_ahead_changes_nothing_but_the_moment():
    results = []
    for ahead in (False, True):
        engine = make_engine()
        units = block(engine, 8)
        engine.orders.give(units, at(9, 2))
        engine.end_turn()
        for x in range(12):
            tile = engine.state.map.tiles[at(x, 1)]
            tile.constructions.append(Road(tile))
        if ahead:
            finish(engine.orders.preparing(0))
        engine.end_turn()
        results.append([(u.tile_id, engine.orders.route(u)) for u in units])
    assert results[0] == results[1]


def test_units_that_stay_behind_are_obstacles(monkeypatch):
    """Un colon enfermé par des soldats qui ne prennent pas la mer reste avec eux, et on le dit."""
    monkeypatch.setitem(movement.Movement.TERRAIN_COSTS, Biome.WATER, float("inf"))
    movement._terrain_costs.cache_clear()
    engine = make_engine(height=1, water={at(x) for x in range(3, 6)})
    colon, *guards = [spawn(engine, at(0), UnitType.COLON), spawn(engine, at(1)), spawn(engine, at(2))]
    free = spawn(engine, at(6), UnitType.COLON)
    colon.max_distance = 1
    for guard in guards:
        guard.water_affinity = False
    plan = engine.orders.give([colon, *guards, free], at(9))
    movement._terrain_costs.cache_clear()
    assert set(plan.left_out) == {colon, *guards} and list(plan.routes) == [free]


def test_a_discovery_during_the_turn_only_moves_those_it_blocks():
    """Un ennemi surgit sur la route : le groupe le contourne sans se mélanger, et tous arrivent."""
    engine = make_engine()
    units = block(engine, 10)
    engine.orders.give(units, at(10, 2))
    engine.end_turn()
    engine.state.use_fow = True
    foe = spawn(engine, at(7, 2), UnitType.COLON, owner=1)  # sans arme : ni halte ni zone
    for _ in range(12):
        engine.end_turn()
        spots = [unit.tile_id for unit in units]
        assert len(set(spots)) == 10 and foe.tile_id not in spots
    assert not engine.state.orders
