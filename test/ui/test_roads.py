"""Tests des segments de route à tracer."""
import pytest

from helpers import MockGameState, make_linear_map
from ui.roads import road_segments
from world.construction import Farm, Road


@pytest.fixture
def state():
    return MockGameState(make_linear_map(5))


def build_roads(state, *tile_ids):
    for tile_id in tile_ids:
        tile = state.map.tiles[tile_id]
        tile.constructions.append(Road(tile))


def test_neighbours_are_linked_once_by_their_centers(state):
    build_roads(state, 0, 1, 2)
    centers = [state.map.tiles[i].center for i in range(3)]
    assert road_segments(state) == [(centers[0], centers[1]), (centers[1], centers[2])]


def test_isolated_road_stays_visible(state):
    build_roads(state, 0, 2)
    assert len(road_segments(state)) == 2
    assert all(start != end for start, end in road_segments(state))


def test_other_constructions_are_not_roads(state):
    tile = state.map.tiles[0]
    tile.constructions.append(Farm(tile))
    assert road_segments(state) == []


def test_unknown_roads_are_not_revealed(state):
    build_roads(state, 0, 1)
    state.use_ti = True
    state.discovered = 0
    assert road_segments(state) == []
