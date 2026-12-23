"""Tests des itinéraires de plusieurs tours, dont une comparaison à une recherche exhaustive."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.relations import Status
from core.systems import movement
from core.systems.control_zone import ControlZone
from core.systems.movement import Movement
from core.systems.routes import Pathfinder
from helpers import make_tile
from world.biome import Biome
from world.construction import Fort, Road
from world.unit import UnitType

GROUND = (UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARCHER, UnitType.ARTILLERY, UnitType.COLON)


def open_the_sea(monkeypatch, *units):
    """Les troupes embarquent pour 2 points, quelle que soit la règle en vigueur."""
    monkeypatch.setitem(Movement.TERRAIN_COSTS, Biome.WATER, 2.0)
    movement._terrain_costs.cache_clear()
    for unit in units:
        unit.water_affinity = True


@pytest.fixture(autouse=True)
def forget_costs():
    yield
    movement._terrain_costs.cache_clear()


def random_engine(rng, size=6):
    """Petite carte tirée au sort : terrains, routes, unités des deux camps, fort, ville en paix."""
    state = make_state(make_grid_map(size, size), ai_kingdoms=2)
    tiles = state.map.tiles
    for tile in tiles.values():
        tile.biome = rng.choice([Biome.PLAIN] * 4 + [Biome.FOREST, Biome.MOUNTAIN, Biome.DESERT]
                                + [Biome.WATER] * 2)
        if not tile.is_water() and rng.random() < 0.2:
            tile.constructions.append(Road(tile))
    state.diplomacy.edit(0, 2).status = Status.NEUTRAL
    land = [t for t in sorted(tiles) if not tiles[t].is_water()]
    rng.shuffle(land)
    fort, peaceful, own, *land = land
    tiles[fort].constructions.append(Fort(tiles[fort]))
    add_city(state, 1, fort)
    add_city(state, 2, peaceful)
    add_city(state, 0, own)
    engine = GameEngine(state)
    for owner in (0, 0, 0, 1, 1, 2):
        engine.spawn_unit(UnitType.SOLDIER, land.pop(), owner)
    return engine, land


def exhaustive(engine, unit, finder):
    """Meilleur (tours, risque, coût) de chaque tuile, en essayant tous les arrêts de chaque tour."""
    state, start = engine.state, unit.tile_id
    centers = {c.center_tile_id for c in state.cities if c.owner != unit.owner}
    best = {start: (0, 0, 0.0)}
    todo = {start}
    while todo:
        origin = min(todo, key=lambda t: (best[t], t))
        todo.remove(origin)
        if origin in centers and origin != start:
            continue
        unit.tile_id = origin
        zone = ControlZone(state, unit.owner)
        costs, _ = Movement._spread(state, unit, zone)
        turns, risk, cost = best[origin]
        if origin != start:
            risk += finder.stop_risks(unit)(origin)
        for t in Movement.get_reachable_tiles(state, unit, zone):
            found = turns + 1, risk, cost + costs[t]
            if t != start and (t not in best or found[:2] < best[t][:2]
                               or found[:2] == best[t][:2] and found[2] < best[t][2] - 1e-9):
                best[t] = found
                todo.add(t)
    unit.tile_id = start
    return best


@pytest.mark.parametrize("at_sea", [False, True])
@pytest.mark.parametrize("seed", range(60))
def test_same_as_an_exhaustive_search(seed, at_sea, monkeypatch):
    rng = random.Random(seed)
    engine, land = random_engine(rng)
    unit = engine.spawn_unit(rng.choice(GROUND), land.pop(), 0)
    if at_sea:
        open_the_sea(monkeypatch, unit)
    if rng.random() < 0.5:
        engine.state.get_kingdom(0).researched.add("equitation")
    finder = Pathfinder(engine.state, 0)
    field = finder.field(unit)
    expected = exhaustive(engine, unit, finder)
    for tile_id in engine.state.map.tiles:
        route = field.route(tile_id)
        if tile_id not in expected:
            assert route is None
            continue
        assert (route.turns, route.risk) == expected[tile_id][:2], tile_id
        assert route.cost == pytest.approx(expected[tile_id][2])
        # Chaque tour du trajet est un déplacement que les règles acceptent
        start = unit.tile_id
        for leg in route.legs:
            assert leg[0] == unit.tile_id
            assert leg[-1] in Movement.get_reachable_tiles(engine.state, unit)
            assert all(b in engine.state.map.tiles[a].neighbors for a, b in zip(leg, leg[1:]))
            unit.tile_id = leg[-1]
        unit.tile_id = start


def corridor(*biomes, unit_type=UnitType.SOLDIER):
    """Une ligne de tuiles et une unité au bout."""
    state = make_state(make_grid_map(len(biomes), 1), ai_kingdoms=1)
    for tile, biome in zip(state.map.tiles.values(), biomes):
        tile.biome = biome
    engine = GameEngine(state)
    return engine, engine.spawn_unit(unit_type, 0, 0)


def route_of(engine, unit, tile_id):
    return Pathfinder(engine.state, unit.owner).field(unit).route(tile_id)


def test_turns_are_not_the_cost_divided_by_the_points():
    """Archer : 2 points. Deux forêts coûtent 3 points, mais une seule tient dans un tour."""
    engine, archer = corridor(
        Biome.PLAIN, Biome.FOREST, Biome.FOREST, Biome.FOREST, Biome.FOREST, unit_type=UnitType.ARCHER
    )
    route = route_of(engine, archer, 4)
    assert route.cost == 6 and route.turns == 4
    assert route.tiles == [0, 1, 2, 3, 4]


def test_unknown_land_is_never_crossed():
    engine, soldier = corridor(*[Biome.PLAIN] * 6)
    state = engine.state
    state.use_ti, state.discovered = True, 0b111011
    assert route_of(engine, soldier, 4) is None and route_of(engine, soldier, 2) is None
    assert route_of(engine, soldier, 1).turns == 1


def test_plans_do_not_betray_the_fog():
    engine, soldier = corridor(*[Biome.PLAIN] * 9)
    engine.spawn_unit(UnitType.SOLDIER, 5, 1)
    engine.state.use_fow = True
    engine.state.update_fow()
    assert route_of(engine, soldier, 8).turns == 3
    engine.state.use_fow = False
    assert route_of(engine, soldier, 8) is None


def test_no_stop_on_a_foreign_city_unless_it_is_the_goal():
    engine, soldier = corridor(*[Biome.PLAIN] * 7)
    add_city(engine.state, 1, 3)
    assert [leg[-1] for leg in route_of(engine, soldier, 6).legs] == [2, 5, 6]
    assert route_of(engine, soldier, 3).turns == 1


def test_equal_turns_avoid_a_stop_at_sea(monkeypatch):
    """Traverser tout de suite ferait dormir en mer ; attendre sur la côte ne coûte pas de tour."""
    engine, soldier = corridor(Biome.PLAIN, Biome.PLAIN, Biome.WATER, Biome.PLAIN)
    open_the_sea(monkeypatch, soldier)
    route = route_of(engine, soldier, 3)
    assert route.turns == 2 and route.risk == 0
    assert route.legs[0][-1] == 1


def test_equal_turns_prefer_supplied_stops():
    engine, _ = corridor(*[Biome.PLAIN] * 9)
    archer = engine.spawn_unit(UnitType.CAVALRY, 1, 0)
    add_city(engine.state, 0, 0)  # ravitaille jusqu'à la tuile 3
    route = route_of(engine, archer, 8)
    assert route.turns == 2 and route.legs[0][-1] == 3 and route.risk == 0


def test_plane_flies_straight_over_known_land():
    """Le vol compte ses points à vol d'oiseau, et contourne ce qui est inconnu."""
    state = make_state(make_grid_map(1, 1))
    tiles = {
        y * 5 + x: make_tile(y * 5 + x, [(x * 20 + i, y * 20 + j) for i in range(20) for j in range(20)])
        for y in range(3) for x in range(5)
    }
    state.map.tiles = tiles
    state.map.grid = [[y // 20 * 5 + x // 20 for x in range(100)] for y in range(60)]
    for t, tile in tiles.items():
        tile.neighbors = {n for n in (t - 5, t + 5, t - 1, t + 1) if n in tiles
                          and (abs(n - t) == 5 or n // 5 == t // 5)}
    engine = GameEngine(state)
    plane = engine.spawn_unit(UnitType.PLANE, 0, 0)
    assert route_of(engine, plane, 3).legs == ((0, 3),)  # 60 cellules : dix points
    assert route_of(engine, plane, 4).turns == 2
    state.use_ti = True
    state.discovered = sum(1 << t for t in tiles if t != 1)
    route = route_of(engine, plane, 3)
    assert route.turns == 2 and route.legs[0][-1] in (5, 6, 7, 8, 10, 11)
    assert route_of(engine, plane, 1) is None


def test_result_does_not_depend_on_the_order_of_questions():
    engine, land = random_engine(random.Random(5), size=8)
    unit = engine.spawn_unit(UnitType.CAVALRY, land.pop(), 0)
    forward, backward = (Pathfinder(engine.state, 0).field(unit) for _ in range(2))
    tiles = sorted(engine.state.map.tiles)
    for t in reversed(tiles):
        backward.route(t)
    assert [forward.route(t) for t in tiles] == [backward.route(t) for t in tiles]
