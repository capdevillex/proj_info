"""Tests du placement initial des royaumes et des cités-états."""
import pytest

from ai_helpers import make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.placement import hop_distances, land_masses, viable_start_tiles
from world.unit import UnitType

SIZE = 24


def make_continent(size):
    """Continent carré bordé d'eau, avec un îlot isolé dans le coin haut gauche."""
    water = {
        y * size + x
        for y in range(size)
        for x in range(size)
        if not (3 <= x < size - 3 and 3 <= y < size - 3)
    } - {0}
    return make_grid_map(size, size, water=water)


@pytest.fixture
def continent_map():
    return make_continent(SIZE)


def test_hop_distances_multi_source_and_limit():
    map_ = make_grid_map(7, 1)
    assert hop_distances(map_, [0, 6]) == {0: 0, 6: 0, 1: 1, 5: 1, 2: 2, 4: 2, 3: 3}
    assert hop_distances(map_, [0], limit=1) == {0: 0, 1: 1}
    assert hop_distances(map_, []) == {}


def test_land_masses_sorted_by_size(continent_map):
    assert [len(m) for m in land_masses(continent_map)] == [(SIZE - 6) ** 2, 1]


def test_viable_tiles_exclude_islet(continent_map):
    viable = viable_start_tiles(continent_map)
    assert viable and 0 not in viable


def test_viable_tiles_fall_back_on_largest_mass():
    assert set(viable_start_tiles(make_grid_map(4, 1, water={1}))) == {2, 3}


def test_start_units_on_viable_spaced_land():
    continent_map = make_continent(gc.START_MIN_SPACING + 12)
    state = make_state(continent_map, ai_kingdoms=3)
    GameEngine(state).setup_start_units()
    assert [u.owner for u in state.units] == [0, 1, 2, 3]
    viable = set(viable_start_tiles(continent_map))
    for unit in state.units:
        assert unit.unit_type == UnitType.COLON
        assert unit.tile_id in viable
        assert unit.upkeep_cost == 0
        for other in state.units:
            if other is not unit:
                assert continent_map.dist(unit.tile_id, other.tile_id) >= gc.START_MIN_SPACING


def test_starts_share_a_continent_rather_than_an_island():
    """Une île viable mais petite n'isole pas un royaume dès le premier tour."""
    size = 40
    channel = {y * size + 30 for y in range(size)}
    map_ = make_grid_map(size, size, water=channel)
    island, continent = sorted(land_masses(map_), key=len)
    assert len(continent) >= gc.START_MIN_LANDMASS
    small = {t for t in island if t // size >= 20}
    map_ = make_grid_map(size, size, water=channel | small)
    assert len(land_masses(map_)[1]) < gc.START_MIN_LANDMASS
    state = make_state(map_, ai_kingdoms=2)
    GameEngine(state).setup_start_units()
    assert {u.tile_id for u in state.units} <= continent


def test_crowded_start_units_stay_as_far_apart_as_possible():
    """Sans place pour l'écart voulu, un départ ne se colle pas pour autant à un autre."""
    state = make_state(make_grid_map(9, 1), ai_kingdoms=2)
    GameEngine(state).setup_start_units()
    assert sorted(u.tile_id for u in state.units) == [0, 4, 8]


def test_only_great_kingdoms_get_the_starting_stock(continent_map):
    state = make_state(continent_map, ai_kingdoms=1)
    engine = GameEngine(state)
    engine.setup_start_units()
    [city_state] = engine.setup_city_states(1)
    for kingdom_id in (0, 1):
        assert gc.START_RESOURCES.items() <= state.player_resources[kingdom_id].items()
    assert set(state.player_resources[city_state.kingdom_id].values()) == {0}


def test_start_units_on_cramped_map():
    state = make_state(make_grid_map(3, 1), ai_kingdoms=1)
    GameEngine(state).setup_start_units()
    assert len({u.tile_id for u in state.units}) == 2


def test_city_states_are_founded_far_from_starts(continent_map):
    state = make_state(continent_map, ai_kingdoms=1)
    engine = GameEngine(state)
    engine.setup_start_units()
    starts = [u.tile_id for u in state.units]
    created = engine.setup_city_states(2)

    assert [k.kingdom_id for k in created] == [2, 3]
    for kingdom in created:
        assert kingdom.is_ai and kingdom.is_city_state
        (city,) = state.get_cities_by_owner(kingdom.kingdom_id)
        assert city.name == kingdom.name
        garrison = state.map.tiles[city.center_tile_id].units
        assert [u.owner for u in garrison] == [kingdom.kingdom_id]
        assert all(
            continent_map.dist(city.center_tile_id, s) >= gc.CITY_STATE_MIN_DISTANCE for s in starts
        )


def test_city_states_get_no_start_colon(continent_map):
    state = make_state(continent_map)
    engine = GameEngine(state)
    engine.setup_city_states(1)
    engine.setup_start_units()
    assert [u.owner for u in state.units if u.unit_type == UnitType.COLON] == [0]


def test_city_states_stop_when_map_is_full():
    engine = GameEngine(make_state(make_grid_map(2, 1)))
    assert len(engine.setup_city_states(5)) == 2
