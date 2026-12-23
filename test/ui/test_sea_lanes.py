"""Tests du tracé des routes maritimes et de la place des ports."""
import pytest

from ai_helpers import make_grid_map
from helpers import MockGameState
from core import memory
from ui.sea_lanes import known_routes, port_place, sea_lanes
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
    opened, cut = sea_lanes(state, lambda tile: port_place(state.map.tiles, tile))
    assert not cut
    return opened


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


def test_a_foreign_lane_looks_open_while_the_blocker_is_hidden(state):
    """Le joueur sait que la sienne est coupée ; celle d'un autre, seulement s'il voit le navire."""
    from world.unit import Boat

    boat = Boat(3, owner=1)
    state.map.tiles[3].add_unit(boat)
    state.use_fow, state.visibility = True, 0

    def kinds():
        return [len(lanes) for lanes in sea_lanes(state, lambda tile: ((0, 0), "est"))]

    assert kinds() == [0, 1]
    [(route, cut)] = known_routes(state)
    assert cut and not route.blockers  # coupée, par un navire inconnu
    state.current_player = 2
    assert kinds() == [0, 0]  # des ports jamais vus
    memory.observe(state, 2, 1 << 1 | 1 << 5)
    assert kinds() == [1, 0]
    state.visibility = 1 << 3
    assert kinds() == [0, 1] and known_routes(state)[0][0].blockers == (boat,)
