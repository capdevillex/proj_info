"""Une ville ne se prend qu'après avoir été occupée un tour."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.actions import CityCaptured
from core.ai.advanced_ai import AdvancedAI
from core.ai.basic_ai import BasicAI
from core.ai.utility.utility_ai import UtilityAI
from core.game_engine import GameEngine
from core.game_state import GameState
from core.occupation import occupier
from core.persistence import load_game, save_game
from core.relations import DiplomacyState, Status
from world.kingdom import Kingdom
from world.unit import UnitType


@pytest.fixture
def engine():
    state = make_state(make_grid_map(12, 1), ai_kingdoms=1)
    add_city(state, 0, 10, [9, 11])
    add_city(state, 1, 1, [0, 2])
    return GameEngine(state)


def city_of(engine, owner):
    return next(c for c in engine.state.cities if c.center_tile_id == (10 if owner == 0 else 1))


def occupy(engine, unit_type=UnitType.SOLDIER):
    unit = engine.spawn_unit(unit_type, 3, owner=0)
    assert engine.move_unit(unit, 1)
    return unit, city_of(engine, 1)


def test_entering_only_occupies_the_city(engine):
    unit, city = occupy(engine)
    assert city.owner == 1 and occupier(engine.state, city) is unit


def test_the_city_falls_at_the_start_of_the_next_turn(engine):
    events = []
    unit, city = occupy(engine)
    engine.on_action = events.append
    engine.end_turn()
    assert city.owner == 0 and city.occupation is None
    assert any(isinstance(e, CityCaptured) and e.unit is unit for e in events)
    news = [text for text, _ in engine.diplomacy.pop_news(0)]
    assert any("est à vous" in text for text in news)


def test_the_last_city_gives_the_domination_at_once(engine):
    occupy(engine)
    engine.end_turn()
    assert engine.game_over_pending and engine.state.winner == 0


def test_leaving_ends_the_occupation(engine):
    unit, city = occupy(engine)
    unit.reset_turn()
    assert engine.move_unit(unit, 3)
    assert city.occupation is None and occupier(engine.state, city) is None
    engine.end_turn()
    assert city.owner == 1


def test_dying_ends_the_occupation(engine):
    unit, city = occupy(engine)
    engine.remove_unit(unit)
    assert city.occupation is None
    engine.end_turn()
    assert city.owner == 1


def test_a_peace_ends_it_and_a_new_war_starts_over(engine):
    unit, city = occupy(engine)
    state = engine.state
    state.diplomacy.edit(0, 1).status = Status.TRUCE
    assert occupier(state, city) is None
    relation = state.diplomacy.edit(0, 1)
    relation.status, relation.since = Status.WAR, state.turn
    assert occupier(state, city) is None
    engine.end_turn()  # la guerre a plus d'un tour : l'unité restée là se met à occuper
    assert city.owner == 1 and occupier(state, city) is unit
    engine.end_turn()
    assert city.owner == 0


def test_the_owner_can_free_the_city(engine):
    unit, city = occupy(engine)
    unit.hp = 1
    archer = engine.spawn_unit(UnitType.ARCHER, 2, owner=1)
    assert engine.attack_unit(archer, 1)["defender_killed"]
    assert city.occupation is None
    engine.end_turn()
    assert city.owner == 1


def test_an_ai_frees_its_city(engine):
    unit, city = occupy(engine)
    unit.hp = 1
    engine.spawn_unit(UnitType.ARCHER, 5, owner=1)
    engine.register_ai(BasicAI(1, {"aggression": 0.0, "defense": 0.0, "exploration": 1.0,
                                   "economy": 0.0, "expansion": 0.0}))
    engine.end_turn()
    assert city.owner == 1 and unit not in engine.state.units


def test_an_ai_takes_what_it_occupies_one_turn_later(engine):
    engine.register_ai(BasicAI(1, {"aggression": 1.0, "defense": 0.0, "exploration": 0.0,
                                   "economy": 0.0, "expansion": 0.0}))
    soldier = engine.spawn_unit(UnitType.SOLDIER, 8, owner=1)
    city = city_of(engine, 0)
    for _ in range(3):
        engine.end_turn()
        if city.owner == 1:
            break
        if occupier(engine.state, city) is soldier:
            assert city.owner == 0  # le joueur a la main pour la délivrer
    assert city.owner == 1


def test_an_occupation_survives_a_save(tmp_path):
    state = GameState(60, 40, 7, tile_area=35, log=False)
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    game = GameEngine(state)
    free = [t.id for t in state.map.tiles.values() if not t.is_water()]
    for owner, tile_id in ((0, free[0]), (1, free[-1])):
        game.found_city(game.spawn_unit(UnitType.COLON, tile_id, owner))
    target = state.get_cities_by_owner(1)[0]
    beside = next(n for n in state.map.tiles[target.center_tile_id].neighbors
                  if not state.map.tiles[n].is_water())
    soldier = game.spawn_unit(UnitType.SOLDIER, beside, 0)
    state.diplomacy.edit(0, 1).status = Status.WAR
    state.turn = 2  # la guerre a plus d'un tour
    assert game.move_unit(soldier, target.center_tile_id)
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    loaded = load_game(path)
    city = loaded.get_cities_by_owner(1)[0]
    assert city.owner == 1 and occupier(loaded, city) is not None
    GameEngine(loaded).end_turn()
    assert city.owner == 0


@pytest.mark.parametrize("kind", [BasicAI, AdvancedAI, UtilityAI])
def test_an_ai_strikes_the_occupier_even_at_a_loss(engine, kind):
    city = city_of(engine, 1)
    unit, _ = occupy(engine, UnitType.PHALANX)
    defender = engine.spawn_unit(UnitType.SOLDIER, 3, owner=1)
    engine.register_ai(kind(1, {}))
    engine.end_turn()
    assert unit.hp < unit.BASE_HP and (city.owner == 0 or unit not in engine.state.units)
