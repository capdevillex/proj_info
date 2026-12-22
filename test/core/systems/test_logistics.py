"""Tests unitaires pour core/systems/logistics.py"""
import pytest
from world.city import City
from world.construction import Farm, Road
from world.unit import Soldier, Plane, Boat, Colon
from core.systems.logistics import Logistics
from helpers import make_linear_map, MockGameState

RANGE = Logistics.SUPPLY_RANGE


@pytest.fixture
def state():
    """Vingt tuiles en ligne, une ville du royaume 0 sur la tuile 0."""
    state = MockGameState(make_linear_map(20))
    add_city(state, 0, owner=0)
    return state


def add_city(state, tile_id, owner):
    city = City("Ville", owner, tile_id, state)
    state.cities.append(city)
    return city


def add_unit(state, cls, tile_id, owner=0):
    unit = cls(tile_id=tile_id, owner=owner)
    state.map.tiles[tile_id].add_unit(unit)
    state.units.append(unit)
    return unit


def build(state, cls, *tile_ids):
    for tile_id in tile_ids:
        tile = state.map.tiles[tile_id]
        tile.constructions.append(cls(tile))


class TestSuppliedTiles:
    def test_range_around_city(self, state):
        assert Logistics.get_supplied_tiles(state, 0) == set(range(RANGE + 1))

    def test_starts_from_whole_city_territory(self, state):
        state.cities[0].tile_ids.add(1)
        assert Logistics.get_supplied_tiles(state, 0) == set(range(RANGE + 2))

    def test_extended_by_connected_road(self, state):
        build(state, Road, 1, 2, 3, 4)
        assert Logistics.get_supplied_tiles(state, 0) == set(range(4 + RANGE + 1))

    def test_road_with_a_gap_stops_supply(self, state):
        build(state, Road, 1, 3, 4)
        assert Logistics.get_supplied_tiles(state, 0) == set(range(1 + RANGE + 1))

    def test_other_constructions_do_not_extend(self, state):
        build(state, Farm, 1, 2)
        assert Logistics.get_supplied_tiles(state, 0) == set(range(RANGE + 1))

    def test_other_kingdom_cities_do_not_supply(self, state):
        assert Logistics.get_supplied_tiles(state, 1) == set()

    def test_does_not_modify_city_territory(self, state):
        build(state, Road, 1)
        Logistics.get_supplied_tiles(state, 0)
        assert state.cities[0].tile_ids == {0}


class TestIsSupplied:
    def test_inside_and_outside_range(self, state):
        assert Logistics.is_supplied(state, Soldier(tile_id=RANGE)) is True
        assert Logistics.is_supplied(state, Soldier(tile_id=RANGE + 1)) is False

    def test_flying_unit_always_supplied(self, state):
        assert Logistics.is_supplied(state, Plane(tile_id=19)) is True

    def test_kingdom_without_city_always_supplied(self, state):
        assert Logistics.is_supplied(state, Soldier(tile_id=19, owner=1)) is True


class TestUpdate:
    def run(self, state, turns):
        return [Logistics.update(state) for _ in range(turns)]

    @pytest.mark.parametrize("cls", [Soldier, Boat])
    def test_grace_period_then_damage(self, state, cls):
        u = add_unit(state, cls, 19)
        self.run(state, Logistics.GRACE_TURNS)
        assert u.hp == cls.BASE_HP
        self.run(state, 2)
        assert u.hp == pytest.approx(cls.BASE_HP * (1 - 2 * Logistics.ATTRITION_RATIO))

    def test_supplied_unit_is_untouched(self, state):
        u = add_unit(state, Soldier, 1)
        self.run(state, 20)
        assert u.hp == Soldier.BASE_HP
        assert u.turns_without_supply == 0

    def test_return_to_supply_resets_counter_without_healing(self, state):
        u = add_unit(state, Soldier, 19)
        self.run(state, Logistics.GRACE_TURNS + 1)
        hp = u.hp
        u.tile_id = 1
        self.run(state, 1)
        assert u.turns_without_supply == 0
        assert u.hp == hp < Soldier.BASE_HP

    def test_exempt_units_do_not_suffer(self, state):
        plane = add_unit(state, Plane, 19)
        homeless = add_unit(state, Soldier, 18, owner=1)
        self.run(state, 20)
        assert plane.hp == Plane.BASE_HP
        assert homeless.hp == Soldier.BASE_HP

    def test_colon_can_settle_far_from_an_existing_city(self, state):
        colon = add_unit(state, Colon, 19)
        assert colon.tile_id not in Logistics.get_supplied_tiles(state, colon.owner)
        assert Logistics.is_supplied(state, colon)
        self.run(state, 20)
        assert colon.hp == Colon.BASE_HP
        assert colon.turns_without_supply == 0

    def test_returns_dead_units(self, state):
        u = add_unit(state, Soldier, 19)
        add_unit(state, Soldier, 1)
        u.hp = 1
        results = self.run(state, Logistics.GRACE_TURNS + 1)
        assert results == [[]] * Logistics.GRACE_TURNS + [[u]]
