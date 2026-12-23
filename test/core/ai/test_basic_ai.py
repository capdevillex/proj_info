"""Tests de BasicAI sur de petites cartes fictives."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.basic_ai import CITY_SPACING, BasicAI
from core.game_engine import GameEngine
from core.occupation import occupier
from world.resources import Resource
from world.unit import UnitType

W, H = 12, 8


def make_game(map_=None, **params):
    """Partie avec un seul royaume IA (id 1) contrôlé par BasicAI."""
    engine = GameEngine(make_state(map_ or make_grid_map(W, H), ai_kingdoms=1))
    ai = BasicAI(1, params, rng=random.Random(0))
    engine.register_ai(ai)
    return engine, ai


def play(engine, ai):
    ai.play_turn(engine.state, engine)


def set_gold(engine, gold):
    engine.state.player_resources[1]["gold"] = gold


class TestKnowledge:
    def test_only_sees_around_its_units(self):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        near = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
        engine.spawn_unit(UnitType.SOLDIER, W * H - 1, owner=0)
        add_city(engine.state, 0, W * H - 2)
        ai.state, ai.engine = engine.state, engine
        ai.observe()
        assert ai.visible_enemies() == [near]
        assert ai.enemy_city_centers() == []
        assert ai.known == {0, 1, W}

    def test_remembers_cities_but_not_unseen_changes(self):
        engine, ai = make_game()
        scout = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        city = add_city(engine.state, 0, 1)
        ai.state, ai.engine = engine.state, engine
        ai.observe()
        engine.move_unit(scout, 3 * W)
        engine.capture_city(city, 1)
        engine.state.cities[0].tile_ids.clear()  # la ville capturée ne donne plus de vision
        ai.observe()
        assert ai.enemy_city_centers() == [1]

    def test_params_are_completed_with_defaults(self):
        assert set(BasicAI(1, {"aggression": 1}).params) == {
            "aggression", "exploration", "expansion", "defense",
        }


class TestColon:
    def test_founds_a_city(self):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.COLON, 4 * W + 5, owner=1)
        for _ in range(12):
            engine.end_turn()
        assert len(engine.state.get_cities_by_owner(1)) == 1

    def test_keeps_distance_from_known_cities(self):
        engine, ai = make_game()
        add_city(engine.state, 1, 0)
        engine.spawn_unit(UnitType.COLON, 1, owner=1)
        for _ in range(40):
            engine.end_turn()
        first, second = engine.state.get_cities_by_owner(1)[:2]
        assert engine.state.map.dist(first.center_tile_id, second.center_tile_id) >= CITY_SPACING

    def test_gives_up_a_refused_site(self, monkeypatch):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.COLON, 3 * W + 5, owner=1)
        refused = []
        monkeypatch.setattr(engine, "found_city", lambda unit: refused.append(unit.tile_id) or False)
        for _ in range(12):
            engine.end_turn()
        assert len(refused) == len(set(refused)) > 1

    def test_does_not_found_at_sea(self):
        water = set(range(W * H)) - {0, 1, W, W + 1}
        engine, ai = make_game(make_grid_map(W, H, water=water))
        engine.spawn_unit(UnitType.COLON, 3, owner=1)
        for _ in range(10):
            engine.end_turn()
        (city,) = engine.state.get_cities_by_owner(1)
        assert not engine.state.map.tiles[city.center_tile_id].is_water()


class TestMilitary:
    def test_attacks_enemy_in_range(self):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
        enemy = engine.spawn_unit(UnitType.ARCHER, 1, owner=0)
        play(engine, ai)
        assert enemy.hp < enemy.BASE_HP

    def test_advances_towards_visible_enemy(self):
        engine, ai = make_game()
        archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
        soldier = engine.spawn_unit(UnitType.SOLDIER, 6 * W, owner=1)
        engine.spawn_unit(UnitType.COLON, 2, owner=0)
        before = engine.state.map.dist(soldier.tile_id, 2)
        # Les tuiles entre les deux unités doivent être connues
        engine.state.kingdom_discovered[1] = (1 << W * H) - 1
        play(engine, ai)
        assert engine.state.map.dist(soldier.tile_id, 2) < before
        assert archer.has_attacked

    def test_explores_when_nothing_is_visible(self):
        engine, ai = make_game(exploration=1.0)
        engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        play(engine, ai)
        known = len(ai.known)
        for _ in range(10):
            engine.end_turn()
        assert len(ai.known) > known + 10

    def test_captures_undefended_city(self):
        engine, ai = make_game()
        engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
        city = add_city(engine.state, 0, 1)
        play(engine, ai)
        assert occupier(engine.state, city) is not None  # prise au tour suivant

    def test_garrisons_threatened_city(self):
        engine, ai = make_game(defense=0.0)
        city = add_city(engine.state, 1, 0, tiles=[1, 2, W])
        guard = engine.spawn_unit(UnitType.SOLDIER, 2, owner=1)
        engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
        play(engine, ai)
        assert guard.tile_id == city.center_tile_id

    def test_survives_unit_killed_by_riposte(self):
        """La riposte (autre système) peut tuer l'attaquant pendant son propre tour."""
        engine, ai = make_game()
        archer = engine.spawn_unit(UnitType.ARCHER, 0, owner=1)
        engine.spawn_unit(UnitType.ARCHER, 1, owner=0)
        original = engine.attack_unit

        def deadly(unit, tile_id):
            result = original(unit, tile_id)
            engine.remove_unit(unit)
            return result

        engine.attack_unit = deadly
        play(engine, ai)
        assert archer not in engine.state.units


class TestPurchases:
    def test_buys_defender_for_threatened_empty_city(self):
        engine, ai = make_game()
        city = add_city(engine.state, 1, 0, tiles=[1])
        engine.spawn_unit(UnitType.SOLDIER, 2, owner=0)
        engine.state.player_resources[1].update(engine.unit_cost(UnitType.SOLDIER))
        play(engine, ai)
        assert [u.owner for u in engine.state.map.tiles[city.center_tile_id].units] == [1]

    def test_buys_gold_tile(self):
        engine, ai = make_game(expansion=1.0, aggression=0.0, defense=0.0)
        engine.state.map.tiles[1].resource = Resource.GOLD1
        city = add_city(engine.state, 1, 0)
        set_gold(engine, gc.TILE_BUY_COST["gold"])
        play(engine, ai)
        assert 1 in city.tile_ids

    def test_buys_colon_when_site_is_known(self):
        engine, ai = make_game(expansion=1.0, aggression=0.0, defense=0.0)
        add_city(engine.state, 1, 0)
        engine.state.kingdom_discovered[1] = (1 << W * H) - 1
        set_gold(engine, 100)
        play(engine, ai)
        assert UnitType.COLON in [u.unit_type for u in engine.state.units]

    def test_never_spends_more_than_it_has(self):
        engine, ai = make_game()
        add_city(engine.state, 1, 0, tiles=[1, 2])
        set_gold(engine, 30)
        for _ in range(20):
            engine.end_turn()
            assert all(v >= 0 for v in engine.state.player_resources[1].values())

    def test_builds_matching_construction(self):
        engine, ai = make_game()
        engine.state.map.tiles[0].resource = Resource.FOOD2
        add_city(engine.state, 1, 0)
        engine.state.player_resources[1]["wood"] = 5
        play(engine, ai)
        assert [c.name for c in engine.state.map.tiles[0].constructions] == ["Ferme"]


def test_same_seed_same_game():
    def run():
        random.seed(3)  # le moteur tire l'extension naturelle des villes dans random
        engine, _ = make_game()
        engine.spawn_unit(UnitType.COLON, 0, owner=1)
        for _ in range(30):
            engine.end_turn()
        return [(u.unit_type, u.tile_id) for u in engine.state.units], [
            (c.center_tile_id, sorted(c.tile_ids)) for c in engine.state.cities
        ]

    assert run() == run()


@pytest.mark.parametrize("owner_has_city", [True, False])
def test_kingdom_without_units_plays_safely(owner_has_city):
    engine, ai = make_game()
    if owner_has_city:
        add_city(engine.state, 1, 0)
    play(engine, ai)
