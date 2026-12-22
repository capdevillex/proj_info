"""Tests unitaires pour world/construction.py"""
import pytest
from world.biome import Biome
from world.resources import Resource
from world.construction import (
    CONSTRUCTION_CLASSES, Farm, Fort, Mine, Port, Scierie, Road, University,
    available_constructions, is_coastal,
)
from helpers import make_tile


class TestFarm:
    def test_name(self):
        t = make_tile(0)
        assert Farm(t).name == "Ferme"

    def test_cost(self):
        t = make_tile(0)
        assert Farm.COST == {"wood": 5}

    def test_boost_food1(self):
        t = make_tile(0, resource=Resource.FOOD1)
        f = Farm(t)
        assert f.boost["food"] == 1

    def test_boost_food2(self):
        t = make_tile(0, resource=Resource.FOOD2)
        f = Farm(t)
        assert f.boost["food"] == 2

    def test_boost_food3(self):
        t = make_tile(0, resource=Resource.FOOD3)
        f = Farm(t)
        assert f.boost["food"] == 3

    def test_boost_no_food_resource_defaults_to_1(self):
        t = make_tile(0, resource=Resource.NONE)
        f = Farm(t)
        assert f.boost["food"] == 1

    def test_boost_non_food_resource_defaults_to_1(self):
        t = make_tile(0, resource=Resource.WOOD1)
        f = Farm(t)
        assert f.boost["food"] == 1

    def test_repr(self):
        t = make_tile(0)
        assert "Ferme" in repr(Farm(t))


class TestMine:
    def test_name(self):
        t = make_tile(0)
        assert Mine(t).name == "Mine"

    def test_cost(self):
        assert Mine.COST == {"stone": 2, "wood": 3}

    def test_boost_iron1(self):
        t = make_tile(0, resource=Resource.IRON1)
        m = Mine(t)
        assert m.boost["iron"] == 1
        assert m.boost["stone"] == 1

    def test_boost_iron3(self):
        t = make_tile(0, resource=Resource.IRON3)
        m = Mine(t)
        assert m.boost["iron"] == 3

    def test_boost_gold1(self):
        t = make_tile(0, resource=Resource.GOLD1)
        m = Mine(t)
        assert m.boost["gold"] == 1
        assert m.boost["stone"] == 1

    def test_boost_gold2(self):
        t = make_tile(0, resource=Resource.GOLD2)
        m = Mine(t)
        assert m.boost["gold"] == 2

    def test_boost_stone2(self):
        t = make_tile(0, resource=Resource.STONE2)
        m = Mine(t)
        assert m.boost["stone"] == 2

    def test_boost_default_no_resource(self):
        t = make_tile(0, resource=Resource.NONE)
        m = Mine(t)
        assert m.boost["iron"] == 1
        assert m.boost["stone"] == 1
        assert m.boost["gold"] == 0

    def test_boost_default_food_resource(self):
        t = make_tile(0, resource=Resource.FOOD1)
        m = Mine(t)
        assert m.boost["iron"] == 1
        assert m.boost["stone"] == 1


class TestScierie:
    def test_name(self):
        t = make_tile(0)
        assert Scierie(t).name == "Scierie"

    def test_cost(self):
        assert Scierie.COST == {"wood": 5}

    def test_boost_wood1(self):
        t = make_tile(0, resource=Resource.WOOD1)
        s = Scierie(t)
        assert s.boost["wood"] == 1

    def test_boost_wood3(self):
        t = make_tile(0, resource=Resource.WOOD3)
        s = Scierie(t)
        assert s.boost["wood"] == 3

    def test_boost_no_wood_defaults_to_1(self):
        t = make_tile(0, resource=Resource.NONE)
        s = Scierie(t)
        assert s.boost["wood"] == 1

    def test_boost_non_wood_resource_defaults_to_1(self):
        t = make_tile(0, resource=Resource.IRON2)
        s = Scierie(t)
        assert s.boost["wood"] == 1


class TestRoad:
    def test_name(self):
        t = make_tile(0)
        assert Road(t).name == "Route"

    def test_cost(self):
        assert Road.COST == {"stone": 1, "wood": 1}

    def test_boost_movement(self):
        t = make_tile(0)
        r = Road(t)
        assert r.boost["movement"] == 1

    def test_no_resource_boost(self):
        t = make_tile(0)
        r = Road(t)
        assert "food" not in r.boost
        assert "gold" not in r.boost


class TestUniversity:
    def test_name(self):
        assert University(make_tile(0)).name == "Université"

    def test_generates_science_for_gold(self):
        u = University(make_tile(0))
        assert u.boost == {"science": University.SCIENCE}
        assert u.UPKEEP > 0


class TestFort:
    def test_name(self):
        assert Fort(make_tile(0)).name == "Fort"

    def test_no_production(self):
        assert Fort(make_tile(0)).boost == {}


class TestConstructionClasses:
    @pytest.mark.parametrize("name, cls", CONSTRUCTION_CLASSES.items())
    def test_key_is_the_displayed_name(self, name, cls):
        assert cls(make_tile(0)).name == name


class TestAvailableConstructions:
    CITY = object()  # seule la présence d'une ville compte

    @pytest.mark.parametrize("biome, resource, expected", [
        (Biome.PLAIN, Resource.FOOD1, [Road, Farm, University, Fort]),
        (Biome.PLAIN, Resource.STONE2, [Road, Farm, Mine, University, Fort]),
        (Biome.FOREST, Resource.WOOD1, [Road, Farm, Scierie, University, Fort]),
        (Biome.MOUNTAIN, Resource.NONE, [Road, Mine, Fort]),
        (Biome.DESERT, Resource.NONE, [Road, University, Fort]),
        (Biome.WATER, Resource.NONE, []),
    ])
    def test_by_terrain(self, biome, resource, expected):
        t = make_tile(0, biome=biome, resource=resource)
        assert available_constructions(t, self.CITY) == expected

    def test_only_road_outside_territory(self):
        assert available_constructions(make_tile(0), None) == [Road]

    def test_building_leaves_only_road(self):
        t = make_tile(0)
        t.constructions.append(Farm(t))
        assert available_constructions(t, self.CITY) == [Road]

    def test_port_only_on_the_coast_of_a_territory(self):
        t = make_tile(0)
        assert available_constructions(t, None, coastal=True) == [Road]
        assert Port not in available_constructions(t, self.CITY)
        assert available_constructions(t, self.CITY, coastal=True)[:2] == [Road, Port]

    def test_building_leaves_road_and_port(self):
        t = make_tile(0)
        t.constructions.append(Farm(t))
        assert available_constructions(t, self.CITY, coastal=True) == [Road, Port]
        t.constructions.append(Port(t))
        assert available_constructions(t, self.CITY, coastal=True) == [Road]

    def test_coast_is_land_next_to_water(self):
        land, shore, sea = make_tile(0), make_tile(1), make_tile(2, biome=Biome.WATER)
        land.neighbors, shore.neighbors, sea.neighbors = {1}, {0, 2}, {1}
        tiles = {0: land, 1: shore, 2: sea}
        assert [is_coastal(t, tiles) for t in tiles.values()] == [False, True, False]

    def test_road_cannot_be_doubled(self):
        t = make_tile(0)
        t.constructions.append(Road(t))
        assert Road not in available_constructions(t, self.CITY)
        assert Farm in available_constructions(t, self.CITY)
