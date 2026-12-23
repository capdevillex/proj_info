"""Tests des tracés de route (ui/roads.py)."""
import math

import pytest

from helpers import MockGameState, make_linear_map
from ai_helpers import make_grid_map
from ui.roads import road_paths
from world.construction import Farm, Road


@pytest.fixture
def state():
    return MockGameState(make_linear_map(5))


def build_roads(state, *tile_ids):
    for tile_id in tile_ids:
        tile = state.map.tiles[tile_id]
        tile.constructions.append(Road(tile))


def ends(path):
    return path[0], path[-1]


def heading(start, end):
    return math.atan2(end[1] - start[1], end[0] - start[0])


def test_neighbours_are_linked_once_by_their_centers(state):
    build_roads(state, 0, 1, 2)
    centers = [state.map.tiles[i].center for i in range(3)]
    assert [ends(p) for p in road_paths(state)] == [
        (centers[0], centers[1]), (centers[1], centers[2])]


def test_isolated_road_stays_visible(state):
    build_roads(state, 0, 2)
    assert len(road_paths(state)) == 2
    assert all(start != end for start, end in map(ends, road_paths(state)))


def test_other_constructions_are_not_roads(state):
    tile = state.map.tiles[0]
    tile.constructions.append(Farm(tile))
    assert road_paths(state) == []


def test_unknown_roads_are_not_revealed(state):
    build_roads(state, 0, 1)
    state.use_ti = True
    state.discovered = 0
    assert road_paths(state) == []


def _bent(*centers):
    """Trois tuiles en file dont les centres forment un coude."""
    state = MockGameState(make_linear_map(len(centers)))
    for tile_id, center in enumerate(centers):
        state.map.tiles[tile_id].center = center
    build_roads(state, *range(len(centers)))
    return road_paths(state)


@pytest.mark.parametrize("turn", [20, 60, 90, 150])
def test_a_bend_is_smooth_and_stays_close_to_the_straight_line(turn):
    angle = math.radians(turn)
    first, second = _bent((0, 0), (10, 0), (10 + 10 * math.cos(angle), 10 * math.sin(angle)))
    for path in (first, second):
        (ax, ay), (bx, by) = ends(path)
        for x, y in path:  # ni dépassement ni boucle
            along = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / 100
            assert -0.02 <= along <= 1.02
            assert abs((x - ax) * (by - ay) - (y - ay) * (bx - ax)) / 10 <= 2.5
    if turn <= 90:  # au coude, les deux courbes ont la même direction
        arriving, leaving = heading(first[-2], first[-1]), heading(second[0], second[1])
        assert abs(math.remainder(leaving - arriving, math.tau)) < math.radians(turn) / 3


def test_the_two_facing_roads_cross_a_junction_without_an_angle():
    state = MockGameState(make_grid_map(3, 3))
    state.map.tiles[5].center = (state.map.tiles[5].center[0], state.map.tiles[5].center[1] + 0.4)
    build_roads(state, 3, 4, 5, 1)
    paths = {ends(p): p for p in road_paths(state)}
    center = {i: state.map.tiles[i].center for i in (1, 3, 4, 5)}
    west, east = paths[center[3], center[4]], paths[center[4], center[5]]
    assert math.isclose(heading(west[-2], west[-1]), heading(east[0], east[1]), abs_tol=0.12)


def test_paths_are_the_same_from_one_time_to_the_next(state):
    build_roads(state, 0, 1, 2, 3)
    assert road_paths(state) == road_paths(state)
