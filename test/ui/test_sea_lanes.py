"""Tests du tracé des routes maritimes et de la place des ports."""
import pytest

from ai_helpers import make_grid_map
from helpers import MockGameState
from ui.sea_lanes import port_place, sea_lanes
from world.city import City
from world.construction import Port


@pytest.fixture
def state():
    """Couloir de 7 tuiles : ports du joueur en 1 et 5, eau de 2 à 4."""
    state = MockGameState(make_grid_map(7, 1, water={2, 3, 4}))
    for tile_id in (1, 5):
        state.cities.append(City(f"V{tile_id}", 0, tile_id, state))
        tile = state.map.tiles[tile_id]
        tile.constructions.append(Port(tile))
    return state


def lanes(state):
    return sea_lanes(state, lambda tile: port_place(state.map.tiles, tile))


def test_lane_goes_through_every_water_tile(state):
    [lane] = lanes(state)
    assert lane == tuple(state.map.tiles[i].center for i in range(1, 6))


def test_port_faces_the_water(state):
    tiles = state.map.tiles
    assert port_place(tiles, tiles[1])[1] == port_place(tiles, tiles[5])[1] == "est"
    tiles[5].cells = [(5, 0), (6, 0)]
    tiles[5].center = (6.0, 0.5)
    assert port_place(tiles, tiles[5]) == ((5.5, 0.5), "ouest")


def test_unlinked_ports_have_no_lane(state):
    state.cities[1].owner = 1
    assert lanes(state) == []


def test_only_ones_own_lanes_cross_unknown_waters(state):
    state.use_ti, state.discovered = True, 0b0100110
    assert len(lanes(state)) == 1
    state.current_player = 1
    assert lanes(state) == []
    state.discovered = 0b0111110
    assert len(lanes(state)) == 1
