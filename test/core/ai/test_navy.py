"""Tests de la marine des IA : lever un blocus, en poser un, garder ses routes."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.ai.advanced_ai import AdvancedAI
from core.ai.navy import play_navy
from core.ai.utility.world_view import WorldView
from core.game_engine import GameEngine
from core.systems.sea_routes import cut_routes
from world.construction import Port
from world.unit import UnitType

ALL = set(range(40))


@pytest.fixture
def engine():
    """Ports du royaume 1 en 2 et 6, golfe de 3 à 5, ouvert en 4 sur la pleine mer (20 à 39)."""
    state = make_state(make_grid_map(20, 2, water={3, 4, 5} | set(range(20, 40))), ai_kingdoms=2)
    for center, port in ((1, 2), (7, 6)):
        city = add_city(state, 1, center, [center - 1, center + 1])
        city.stock.update(wood=20, food=20, gold=40)
        tile = state.map.tiles[port]
        tile.constructions.append(Port(tile))
    # Un seul passage : la ligne du bas ne touche pas le golfe
    for t in (3, 4, 5):
        for n in list(state.map.tiles[t].neighbors):
            if n >= 20 and t != 4:
                state.map.tiles[t].neighbors.discard(n)
                state.map.tiles[n].neighbors.discard(t)
    return GameEngine(state)


def boats(engine, owner):
    return [u for u in engine.state.units if u.owner == owner and u.is_boat]


def cut(engine):
    return [r for r in cut_routes(engine.state) if r.cities[0].owner == 1]


def test_builds_no_boat_without_a_task(engine):
    play_navy(engine, 1, ALL, 10)
    assert boats(engine, 1) == []


def test_breaks_a_blockade(engine):
    enemy = engine.spawn_unit(UnitType.BOAT, 4, 2)
    assert cut(engine)
    for _ in range(12):
        play_navy(engine, 1, ALL, 10)
        for unit in engine.state.units:
            unit.reset_turn()
        for city in engine.state.cities:
            city.stock.update(wood=20, gold=40)
    assert enemy not in engine.state.units and boats(engine, 1) and not cut(engine)


def test_does_not_go_broke_for_it(engine):
    engine.spawn_unit(UnitType.BOAT, 4, 2)
    play_navy(engine, 1, ALL, 0)
    assert boats(engine, 1) == []


def raider(engine, known, gold):
    city = add_city(engine.state, 2, 13, [12, 14])
    city.stock.update(wood=20, gold=gold)
    engine.remember(2, sum(1 << tile_id for tile_id in known))  # les ports, vus un jour
    for _ in range(8):
        play_navy(engine, 2, known, 10)
        for unit in engine.state.units:
            unit.reset_turn()


def test_a_rich_kingdom_blockades_the_routes_it_knows(engine):
    raider(engine, ALL, 100)
    assert len(boats(engine, 2)) == 1 and cut(engine)


@pytest.mark.parametrize("known, gold", [(ALL - {5}, 100), (ALL, 50)])
def test_no_raid_blindly_or_without_means(engine, known, gold):
    raider(engine, known, gold)
    assert boats(engine, 2) == []


def test_boats_do_not_count_as_troops(engine):
    engine.spawn_unit(UnitType.BOAT, 30, 1)
    ai = AdvancedAI(1, {}, random.Random(0))
    ai.state = engine.state
    view = WorldView(1)
    view.begin_turn(engine.state, engine)
    assert ai.own_military() == [] and view.army() == []


def test_no_raid_on_ports_it_never_saw(engine):
    city = add_city(engine.state, 2, 13, [12, 14])
    city.stock.update(wood=20, gold=100)
    play_navy(engine, 2, ALL, 10)  # toutes les tuiles sont découvertes, aucun port n'a été vu
    assert boats(engine, 2) == []
