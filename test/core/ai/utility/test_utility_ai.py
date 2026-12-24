"""Tests de UtilityAI sur de petites cartes fictives."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.factory import create_ai
from core.ai.utility import UtilityAI
from core.ai.utility.world_view import CityMemory
from core.game_engine import GameEngine
from core.map_size import MapSize
from core.placement import hops_by_land
from world.construction import University
from world.kingdom import Kingdom
from world.resources import Resource
from world.technology import TECH_TREE
from world.unit import UnitType

W, H = 12, 8


def make_game(map_=None, **params):
    """Partie avec un seul royaume IA (id 1) contrôlé par UtilityAI."""
    engine = GameEngine(make_state(map_ or make_grid_map(W, H), ai_kingdoms=1))
    ai = UtilityAI(1, params, rng=random.Random(0))
    engine.register_ai(ai)
    return engine, ai


def set_gold(engine, gold):
    engine.state.player_resources[1]["gold"] = gold


def cities(engine, owner=1):
    return engine.state.get_cities_by_owner(owner)


class TestKnowledge:
    def test_only_sees_around_its_units(self):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        near = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
        engine.spawn_unit(UnitType.SOLDIER, W * H - 1, owner=0)
        add_city(engine.state, 0, W * H - 2)
        ai.view.begin_turn(engine.state, engine)
        assert ai.view.enemies == {1: near}
        assert ai.view.foreign_cities == {}
        assert ai.view.known == {0, 1, W}

    def test_vision_matches_the_engine(self):
        engine, ai = make_game()
        engine.state.get_kingdom(1).researched |= {"cartographie", "navigation"}
        engine.spawn_unit(UnitType.ARCHER, 3 * W + 4, owner=1)
        engine.spawn_unit(UnitType.SOLDIER, 8, owner=1)
        add_city(engine.state, 1, 5 * W, [5 * W + 1])
        ai.view.begin_turn(engine.state, engine)
        assert ai.view.visible == engine.state.get_kingdom_visibility(1)

    def test_remembers_cities_but_not_unseen_changes(self):
        engine, ai = make_game()
        scout = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        city = add_city(engine.state, 0, 1, [2])
        ai.view.begin_turn(engine.state, engine)
        assert ai.view.foreign_cities[1].defended is False
        engine.move_unit(scout, 3 * W)
        engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
        city.tile_ids.add(3)
        ai.view.refresh()
        assert ai.view.foreign_cities[1].defended is False
        assert ai.view.foreign_land == {1}


class TestEconomy:
    def test_founds_its_first_city_near_food(self):
        map_ = make_grid_map(W, H)
        for tile_id in (3, 4, 5, W + 4):
            map_.tiles[tile_id].resource = Resource.FOOD3
        engine, ai = make_game(map_)
        engine.spawn_unit(UnitType.COLON, W + 3, owner=1)
        for _ in range(6):
            engine.end_turn()
        [city] = cities(engine)
        assert any(
            map_.tiles[n].resource == Resource.FOOD3
            for n in {city.center_tile_id} | map_.tiles[city.center_tile_id].neighbors
        )

    def test_never_founds_a_city_at_sea_nor_on_a_territory(self):
        engine, ai = make_game(spacing=2)  # la règle du moteur prime sur un poids trop faible
        add_city(engine.state, 1, 0)
        for _ in range(40):
            set_gold(engine, 40)
            engine.end_turn()
        owned = cities(engine)
        assert len(owned) > 3
        for a in owned:
            for b in owned:
                assert a is b or (
                    b.center_tile_id
                    not in hops_by_land(engine.state.map, [a.center_tile_id], gc.CITY_MIN_SPACING - 1)
                )

    def test_gives_up_a_refused_site(self, monkeypatch):
        """Une ville encore inconnue peut interdire un site : le colon en cherche un autre."""
        engine, ai = make_game()
        engine.spawn_unit(UnitType.COLON, 3 * W + 5, owner=1)
        refused = []
        monkeypatch.setattr(engine, "found_city", lambda unit: refused.append(unit.tile_id) or False)
        for _ in range(12):
            engine.end_turn()
        assert len(refused) == len(set(refused)) > 1

    def test_spacing_is_respected(self):
        engine, ai = make_game(spacing=4)
        add_city(engine.state, 1, 0)
        for _ in range(30):
            set_gold(engine, 40)
            engine.end_turn()
        first, second = cities(engine)[:2]
        assert engine.state.map.dist(first.center_tile_id, second.center_tile_id) >= 4

    def test_saves_gold_rather_than_enlisting_when_poor(self):
        engine, ai = make_game()
        add_city(engine.state, 1, 0)
        for _ in range(8):
            engine.end_turn()
        assert not [u for u in engine.state.units if u.owner == 1]

    def test_builds_a_farm_and_a_gold_mine(self):
        map_ = make_grid_map(W, H)
        map_.tiles[1].resource, map_.tiles[2].resource = Resource.FOOD2, Resource.GOLD1
        engine, ai = make_game(map_)
        add_city(engine.state, 1, 0, [1, 2])
        engine.state.player_resources[1].update(wood=8, stone=2)
        engine.end_turn()
        assert [c.name for c in map_.tiles[1].constructions] == ["Ferme"]
        assert [c.name for c in map_.tiles[2].constructions] == ["Mine"]

    def test_universities_stay_within_budget(self):
        engine, ai = make_game(science_share=0.5, science_floor=0)
        for center in (0, 5, 40, 45):
            add_city(engine.state, 1, center, [center + 1, center + W])
        engine.state.player_resources[1].update(wood=500, stone=500)
        for _ in range(3):
            engine.end_turn()
        built = [c for t in engine.state.map.tiles.values() for c in t.constructions if c.name == "Université"]
        assert 1 <= len(built)
        assert len(built) * University.UPKEEP <= 0.5 * ai.economy.income

    def test_growth_comes_before_science(self):
        """Sous le revenu plancher, l'or va à la croissance."""
        for floor, expected in ((0, True), (100, False)):
            engine, ai = make_game(science_share=1.0, science_floor=floor)
            for center in (0, 5, 40, 45):
                add_city(engine.state, 1, center, [center + 1, center + W])
            engine.state.player_resources[1].update(wood=500, stone=500)
            engine.end_turn()
            built = {c.name for t in engine.state.map.tiles.values() for c in t.constructions}
            assert ("Université" in built) is expected

    def test_universities_never_empty_the_treasury(self):
        """Un trésor vide les fermerait toutes, quelle que soit la part voulue pour la science."""
        engine, ai = make_game(science_share=1.0, army_share=0.0, scouts=0)
        for center in (0, 5, 40, 45):
            add_city(engine.state, 1, center, [center + 1, center + W])
        for tile_id in (90, 91, 92):
            engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=1)
        engine.state.player_resources[1].update(wood=500, stone=500)
        engine.end_turn()
        assert ai.economy.upkeep() <= ai.economy.income

    @pytest.mark.parametrize("gold, saving", [(0, False), (900, True)])
    def test_hoards_when_victory_by_wealth_is_near(self, monkeypatch, gold, saving):
        monkeypatch.setattr(gc, "VICTORY_WEALTH_GOLD", 1000, raising=False)
        monkeypatch.setattr(gc, "VICTORY_WEALTH_TURNS", 5, raising=False)
        monkeypatch.setattr(gc, "CITY_GOLD_STORAGE", 1000)
        engine, ai = make_game()
        for center in range(0, 40, 4):
            add_city(engine.state, 1, center)
        set_gold(engine, gold)
        engine.end_turn()
        assert ai.economy.saving is saving
        assert not saving or engine.state.player_resources[1]["gold"] > gold

    def test_technology_value_depends_on_the_fleet(self):
        engine, ai = make_game(make_grid_map(W, H, water={1}))
        add_city(engine.state, 1, 0)
        ai.view.begin_turn(engine.state, engine)
        ai.economy.begin_turn()
        ai.economy.plan_research()
        value = ai.economy.tech_value
        navigation, supply = TECH_TREE["navigation"], TECH_TREE["intendance"]
        before = value(navigation), value(supply)
        engine.spawn_unit(UnitType.SOLDIER, W, owner=1)
        ai.view.refresh()
        assert value(navigation) == before[0]
        assert value(supply) > before[1]
        engine.spawn_unit(UnitType.BOAT, 1, owner=1)
        ai.view.refresh()
        assert value(navigation) > before[0]

    def test_researches_the_whole_tree(self):
        engine, ai = make_game()
        add_city(engine.state, 1, 0)
        kingdom = engine.state.get_kingdom(1)
        for _ in range(len(TECH_TREE) + 1):
            engine.end_turn()
            kingdom.research_progress = max(tech.cost for tech in TECH_TREE.values())
        assert kingdom.researched == set(TECH_TREE)


class TestArmy:
    def test_takes_an_undefended_city(self):
        engine, ai = make_game()
        add_city(engine.state, 0, 5)
        add_city(engine.state, 1, 4 * W)
        engine.spawn_unit(UnitType.SOLDIER, 4, owner=1)
        engine.end_turn()
        engine.end_turn()  # la ville occupée tombe au tour suivant
        assert not cities(engine, 0)

    def test_raises_a_garrison_when_threatened(self):
        engine, ai = make_game()
        city = add_city(engine.state, 1, 0, [1, 2])
        engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
        engine.state.player_resources[1].update(engine.unit_cost(UnitType.SOLDIER))
        engine.end_turn()
        [guard] = engine.state.map.tiles[city.center_tile_id].units
        assert guard.owner == 1

    def test_garrison_stays_on_its_city(self):
        engine, ai = make_game(garrison=1.0)
        add_city(engine.state, 1, 0)
        guard = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        enemy = engine.spawn_unit(UnitType.ARCHER, 2, owner=0)
        for _ in range(3):
            enemy.hp = 60
            engine.end_turn()
        assert guard.tile_id == 0

    def test_a_lone_unit_does_not_besiege_but_a_group_does(self):
        for size, besieging in ((1, False), (5, True)):
            engine, ai = make_game(garrison=0.0, scouts=0, raid_turns=0)
            add_city(engine.state, 1, 0)
            add_city(engine.state, 0, 10)
            engine.spawn_unit(UnitType.SOLDIER, 10, owner=0)
            for tile_id in range(2, 2 + size):
                engine.spawn_unit(UnitType.ARCHER, tile_id, owner=1)
            scout = engine.spawn_unit(UnitType.SOLDIER, 9, owner=1)
            ai.view.begin_turn(engine.state, engine)
            engine.remove_unit(scout)
            set_gold(engine, 0)
            engine.end_turn()
            assert bool(ai.military.sieges) is besieging

    @pytest.mark.parametrize("radius, garrison, fort", [(8, True, True), (8, False, False), (0, True, False)])
    def test_fortifies_a_garrisoned_city_near_the_enemy(self, radius, garrison, fort):
        engine, ai = make_game(fort_radius=radius)
        for center in (0, W * (H - 1)):  # la seconde est trop loin de l'ennemi
            add_city(engine.state, 1, center).stock.update(wood=20, stone=20)
        if garrison:
            engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        engine.spawn_unit(UnitType.SOLDIER, W * (H - 1), owner=1)
        ai.view.begin_turn(engine.state, engine)
        ai.view.foreign_cities[6] = CityMemory(0, True)
        ai.military.assess()
        ai.military.fortify()
        forts = [t for t, tile in engine.state.map.tiles.items() if tile.building is not None]
        assert forts == ([0] if fort else [])

    @pytest.mark.parametrize("dimensions, limit", [(MapSize.LARGE, 3), (MapSize.MEDIUM, 2)])
    def test_the_army_limit_follows_the_map_size(self, monkeypatch, dimensions, limit):
        monkeypatch.setattr(gc, "AI_MAX_ARMY_LARGE", 3)
        monkeypatch.setattr(gc, "AI_MAX_ARMY_MEDIUM", 2)
        monkeypatch.setattr(gc, "AI_ARMY_CAP_BELLIGERENCE", 0.0)
        map_ = make_grid_map(W, H)
        map_.width, map_.height = dimensions.dimensions
        engine, ai = make_game(map_, army_share=0.9)
        city = add_city(engine.state, 1, 0, range(1, W))
        city.stock.update(wood=20, iron=20)
        set_gold(engine, 1000)
        ai.view.begin_turn(engine.state, engine)
        ai.military.assess()
        ai.military.rivals_met = True
        ai.economy.income = 100
        while (purchase := ai.military.recruit()) is not None:
            city.stock.update(wood=20, iron=20)
            assert purchase.buy()
        assert len(ai.view.army()) == limit

    def test_a_city_taken_on_the_way_is_not_besieged(self, monkeypatch):
        engine, ai = make_game(garrison=0.0, scouts=0, raid_turns=0)
        add_city(engine.state, 1, 0)
        near, far = add_city(engine.state, 0, 4), add_city(engine.state, 0, 9)
        for tile_id in (4, 9):
            engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=0)
        for tile_id in (1, 8):
            engine.spawn_unit(UnitType.SOLDIER, tile_id, owner=1)
        besieged = []

        def take_both(center, free):
            besieged.append(center)
            for city in (near, far):
                engine.capture_city(city, 1)
            ai.view.refresh()

        monkeypatch.setattr(ai.military, "_besiege", take_both)
        ai.view.begin_turn(engine.state, engine)
        ai.view.known.update(engine.state.map.tiles)
        ai.view.foreign_cities.update({4: CityMemory(0, True), 9: CityMemory(0, True)})
        ai.military.assess()
        ai.military._campaign({u.id: u for u in ai.view.army()})
        assert besieged == [4]

    @staticmethod
    def wanted(foes=(), army=(), **shares):
        engine, ai = make_game(garrison=0.0, **shares)
        add_city(engine.state, 1, 0, range(1, 6))
        engine.state.player_resources[1].update(wood=100, iron=100)
        for i, foe in enumerate(foes):
            engine.spawn_unit(foe, W + i, owner=0)
        for i, unit_type in enumerate(army):
            engine.spawn_unit(unit_type, 1 + i, owner=1)
        ai.view.begin_turn(engine.state, engine)
        ai.military.assess()
        ai.military.threatened.clear()
        return ai.military._wanted_type(ai.view.army())

    def test_recruits_archers_without_iron(self):
        engine, ai = make_game()
        add_city(engine.state, 1, 0)
        ai.view.begin_turn(engine.state, engine)
        ai.military.assess()
        assert ai.military._wanted_type([]) is None
        engine.state.player_resources[1]["wood"] = 10
        assert ai.military._wanted_type([]) is UnitType.ARCHER

    def test_recruits_fill_the_missing_share(self):
        shares = dict(archer_share=0.4, cavalry_share=0.0, artillery_share=0.4)
        archers = [UnitType.ARCHER] * 2
        assert self.wanted(army=archers, **shares) == UnitType.ARTILLERY
        assert self.wanted(army=archers + [UnitType.ARTILLERY] * 2, **shares) == UnitType.SOLDIER

    def test_recruits_counter_the_enemies_in_sight(self):
        shares = dict(archer_share=0.3, cavalry_share=0.35, artillery_share=0.0)
        assert self.wanted([UnitType.ARCHER] * 3, **shares) == UnitType.CAVALRY
        assert self.wanted([UnitType.CAVALRY] * 3, **shares) == UnitType.SOLDIER


class TestWholeGame:
    @staticmethod
    def run(turns=25):
        random.seed(1)
        map_ = make_grid_map(W, H)
        for tile_id, resource in ((2, Resource.FOOD2), (W, Resource.WOOD2), (30, Resource.GOLD1)):
            map_.tiles[tile_id].resource = resource
        engine = GameEngine(make_state(map_, ai_kingdoms=2))
        engine.spawn_unit(UnitType.COLON, 0, owner=1)
        engine.spawn_unit(UnitType.COLON, W * H - 1, owner=2)
        for kid in (1, 2):
            engine.register_ai(UtilityAI(kid, {}, rng=random.Random(kid)))
        for _ in range(turns):
            engine.end_turn()
        return engine

    def test_plays_without_error_and_deterministically(self, capfd):
        summaries = []
        for _ in range(2):
            engine = self.run()
            first = min((c.id for c in engine.state.cities), default=0)
            summaries.append((
                engine.state.player_resources,
                [(c.owner, c.center_tile_id, c.id - first, sorted(c.tile_ids)) for c in engine.state.cities],
                [(u.owner, u.tile_id, u.hp) for u in engine.state.units],
            ))
        assert summaries[0] == summaries[1]
        assert cities(engine, 1) and cities(engine, 2)
        assert "Traceback" not in capfd.readouterr().err


def test_factory_builds_the_requested_profile():
    kingdom = Kingdom(1, "IA", (0, 0, 0), is_ai=True, ai_params={"strategy": "utility", "profile": "agressif"})
    ai = create_ai(kingdom)
    assert isinstance(ai, UtilityAI)
    assert ai.weights["army_share"] == 0.6
