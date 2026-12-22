"""Tests des calculs de trajets, comparés aux règles du moteur."""
import random

import pytest

from ai_helpers import make_grid_map, make_state
from core.ai.paths import tiles_within, travel_costs, turns_to_reach
from core.game_engine import GameEngine
from core.systems.movement import Movement
from world.biome import Biome
from world.construction import Road
from world.unit import UnitType

W, H = 9, 7


def random_map(seed):
    """Grille aux biomes et aux routes aléatoires."""
    rng = random.Random(seed)
    map_ = make_grid_map(W, H)
    for tile in map_.tiles.values():
        tile.biome = rng.choice([Biome.PLAIN, Biome.FOREST, Biome.MOUNTAIN, Biome.WATER, Biome.DESERT])
        if not tile.is_water() and rng.random() < 0.3:
            tile.constructions.append(Road(tile))
    map_.tiles[0].biome = Biome.PLAIN
    return map_


def entry_costs(map_, unit_type):
    costs = {t: Movement.get_tile_cost(tile, unit_type) for t, tile in map_.tiles.items()}
    return {t: cost for t, cost in costs.items() if cost != float("inf")}


@pytest.mark.parametrize("seed", range(10))
def test_tiles_within_matches_the_engine(seed):
    map_ = random_map(seed)
    engine = GameEngine(make_state(map_, ai_kingdoms=1))
    unit = engine.spawn_unit(UnitType.CAVALRY, 0, owner=1)
    rng = random.Random(seed)
    for tile_id in rng.sample(range(1, W * H), 12):
        if not map_.tiles[tile_id].is_water():
            engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=rng.choice([0, 1]))
    blocked = {u.tile_id for u in engine.state.units if u.owner == 0}
    occupied = {u.tile_id for u in engine.state.units}

    reach = tiles_within(map_.tiles, 0, entry_costs(map_, UnitType.CAVALRY), unit.max_distance, blocked)
    assert reach - occupied == Movement.get_reachable_tiles(engine.state, unit)


def test_travel_costs_reads_the_trip_towards_the_source():
    map_ = make_grid_map(3, 1)
    map_.tiles[2].biome = Biome.MOUNTAIN
    costs = entry_costs(map_, UnitType.SOLDIER)
    # Aller de 2 à 0 coûte l'entrée sur 1 puis sur 0, pas celle de la montagne quittée
    assert travel_costs(map_.tiles, [0], costs) == {0: 0, 1: 1, 2: 2}
    assert travel_costs(map_.tiles, [2], costs) == {2: 0, 1: 2, 0: 3}
    assert travel_costs(map_.tiles, [0], costs, limit=1) == {0: 0, 1: 1}


@pytest.mark.parametrize("seed", range(5))
def test_turns_to_reach_matches_turn_by_turn_moves(seed):
    map_ = random_map(seed)
    costs = entry_costs(map_, UnitType.SOLDIER)
    turns = turns_to_reach(map_.tiles, [0], costs, movement=3, max_turns=4)

    def brute_force(start):
        reached = {start}
        for turn in range(5):
            if 0 in reached:
                return turn
            reached |= {t for r in reached for t in tiles_within(map_.tiles, r, costs, 3, ())}
        return None

    assert {t: turns.get(t) for t in costs} == {t: brute_force(t) for t in costs}
