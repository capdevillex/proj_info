"""Tests des événements aléatoires (core/systems/events.py)."""
import json
import random
from unittest.mock import patch

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from core.ai.unrest import calm_revolt
from core.systems.events import GameEvent, visible_events
from core.systems.unrest import appease_cost, revolt_losses
from world.biome import Biome
from world.construction import Road, Scierie
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import UnitType

FOREST = 1  # tuile boisée de la ville du joueur


def _make_map():
    map_ = make_grid_map(6, 6)
    map_.tiles[0].resource = Resource.GOLD3
    map_.tiles[FOREST].biome = Biome.FOREST
    map_.tiles[FOREST].resource = Resource.WOOD3
    map_.tiles[6].resource = Resource.FOOD3
    map_.serialize = lambda: {"width": 1, "height": 1, "seed": 1, "avg_cells_per_tile": 1}
    return map_


@pytest.fixture
def engine():
    """Une ville pour le joueur (or 6, nourriture 4, bois 3) et une pour l'IA 1."""
    engine = GameEngine(make_state(_make_map(), ai_kingdoms=1), random.Random(0))
    add_city(engine.state, 0, 0, tiles=(FOREST, 6))
    add_city(engine.state, 1, 35)
    return engine


@pytest.fixture
def always(monkeypatch):
    """Un événement par royaume et par tour, sans délai de grâce."""
    monkeypatch.setattr(gc, "EVENT_CHANCE", 1.0)
    monkeypatch.setattr(gc, "EVENT_GRACE_TURNS", 0)


@pytest.fixture
def never(monkeypatch):
    monkeypatch.setattr(gc, "EVENT_CHANCE", 0.0)


def _productions(engine, resource, rounds):
    """Production de la ville du joueur à chacun des prochains rounds."""
    values = []
    for _ in range(rounds):
        engine.end_turn()
        values.append(engine.state.cities[0].production[resource])
    return values


# --- Tirage ---


def test_no_event_during_grace_turns(engine, monkeypatch):
    monkeypatch.setattr(gc, "EVENT_CHANCE", 1.0)
    for _ in range(gc.EVENT_GRACE_TURNS):
        engine.end_turn()
        assert engine.last_events == []
    engine.end_turn()
    assert {event.kingdom_id for event in engine.last_events} == {0, 1}


def test_same_seed_gives_the_same_events(always):
    def play():
        engine = GameEngine(make_state(_make_map(), ai_kingdoms=1), random.Random(7))
        add_city(engine.state, 0, 0, tiles=(FOREST, 6))
        add_city(engine.state, 1, 35)
        history = []
        for _ in range(12):
            engine.end_turn()
            history.append([(e.kind, e.kingdom_id) for e in engine.last_events])
        return history

    assert play() == play()


def test_every_kingdom_is_struck_equally_often(monkeypatch):
    """Joueur, IA et cités-états ont la même exposition."""
    monkeypatch.setattr(gc, "EVENT_GRACE_TURNS", 0)
    monkeypatch.setattr(gc, "EVENT_CHANCE", 0.25)
    monkeypatch.setattr(gc, "EVENT_WEIGHTS", {"storm": 1})
    state = make_state(make_grid_map(9, 1), ai_kingdoms=1)
    state.add_kingdom(Kingdom(2, "Cité", (0, 0, 0), is_ai=True, is_city_state=True))
    engine = GameEngine(state, random.Random(1))
    for owner in range(3):
        engine.spawn_unit(UnitType.SOLDIER, owner * 4, owner)
    counts = [0, 0, 0]
    for _ in range(2000):
        for event in engine.events.update(state):
            counts[event.kingdom_id] += 1
    assert all(430 < count < 570 for count in counts), counts


def test_kingdom_without_target_is_spared(always):
    state = make_state(make_grid_map(3, 3), ai_kingdoms=1)
    engine = GameEngine(state, random.Random(0))
    engine.end_turn()
    assert engine.last_events == []


# --- Événements à durée ---


def test_golden_age_is_applied_then_removed(engine, never):
    event = engine.events.trigger(engine.state, "golden_age", 0)
    assert event.level == "success"
    turns = gc.EVENT_DURATIONS["golden_age"]
    boosted = 6 * gc.EVENT_GOLDEN_AGE_FACTOR
    assert _productions(engine, "gold", turns + 1) == [boosted] * turns + [6]
    assert engine.state.active_events == []


def test_famine_only_reduces_food(engine, never):
    engine.events.trigger(engine.state, "famine", 0)
    engine.end_turn()
    assert engine.state.cities[0].production["food"] == 4 * gc.EVENT_FAMINE_FOOD_FACTOR
    assert engine.state.cities[0].production["gold"] == 6


def test_golden_age_does_not_leak_to_other_kingdoms(engine, never):
    engine.events.trigger(engine.state, "golden_age", 0)
    engine.end_turn()
    assert engine.state.cities[1].production["gold"] == 3


def test_revolt_strikes_one_city(engine, never):
    second = add_city(engine.state, 0, 14)
    engine.events.rng = random.Random(0)
    event = engine.events.trigger(engine.state, "revolt", 0)
    engine.end_turn()
    struck = engine.state.get_city_at_tile(event.tile_id)
    spared = next(c for c in (engine.state.cities[0], second) if c is not struck)
    assert struck.production["gold"] == 0 and spared.production["gold"] > 0
    assert struck.production["food"] > 0


def test_revolt_never_removes_the_last_inhabitant(engine):
    city = engine.state.cities[0]
    city.population = 2
    engine.events.trigger(engine.state, "revolt", 0)
    assert city.population == 1
    engine.state.active_events = []
    engine.events.trigger(engine.state, "revolt", 0)
    assert city.population == 1


def test_revolt_ends_when_the_city_is_captured(engine, never):
    engine.events.trigger(engine.state, "revolt", 0)
    engine.capture_city(engine.state.cities[0], 1)
    engine.end_turn()
    assert engine.state.cities[0].production["gold"] == 6
    assert engine.state.active_events == [] and engine.last_events == []


def test_end_of_event_is_announced(engine, never):
    engine.events.trigger(engine.state, "famine", 0)
    for _ in range(gc.EVENT_DURATIONS["famine"]):
        assert engine.last_events == []
        engine.end_turn()
    [event] = engine.last_events
    assert (event.title, event.level) == ("Fin de la famine", "info")


def test_only_one_lasting_event_per_kingdom(engine):
    assert engine.events.trigger(engine.state, "famine", 0)
    assert engine.events.trigger(engine.state, "golden_age", 0) is None
    assert engine.events.trigger(engine.state, "golden_age", 1)


# --- Événements ponctuels ---


def test_storm_wounds_everyone_nearby_without_killing(engine):
    near = engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    enemy = engine.spawn_unit(UnitType.SOLDIER, 2, owner=1)
    far = engine.spawn_unit(UnitType.SOLDIER, 35, owner=1)
    event = engine.events.trigger(engine.state, "storm", 0)
    expected = near.BASE_HP * (1 - gc.EVENT_STORM_DAMAGE_RATIO)
    assert (near.hp, enemy.hp, far.hp) == (expected, expected, far.BASE_HP)
    assert event.affected == {1}
    for _ in range(10):
        engine.events.trigger(engine.state, "storm", 0)
    assert near.hp == gc.EVENT_STORM_MIN_HP
    near.hp = 0.5  # déjà sous le plancher (attrition) : ni tuée, ni soignée
    engine.events.trigger(engine.state, "storm", 0)
    assert near.hp == 0.5


def test_fire_turns_forest_into_plain(engine):
    tile = engine.state.map.tiles[FOREST]
    tile.constructions = [Road(tile), Scierie(tile)]
    event = engine.events.trigger(engine.state, "fire", 0)
    assert event.tile_id == FOREST
    assert (tile.biome, tile.resource) == (Biome.PLAIN, Resource.NONE)
    assert [type(c) for c in tile.constructions] == [Road]
    assert engine.events.trigger(engine.state, "fire", 0) is None  # plus rien à brûler


def test_fire_invalidates_the_rendering(engine, always, monkeypatch):
    monkeypatch.setattr(gc, "EVENT_WEIGHTS", {"fire": 1})
    engine.needs_ui_update = False
    engine.end_turn()
    assert [event.kind for event in engine.last_events] == ["fire"]
    assert engine.needs_ui_update


def test_events_alone_never_destroy_a_kingdom(engine, always):
    engine.spawn_unit(UnitType.COLON, 14, owner=0)
    for _ in range(150):
        engine.end_turn()
    owners = [city.owner for city in engine.state.cities]
    assert owners == [0, 1]
    assert all(city.population >= 1 for city in engine.state.cities)


# --- Visibilité ---


def _event(kingdom_id, tile_id=None, affected=()):
    return GameEvent("storm", "", "", kingdom_id, "danger", tile_id, frozenset(affected))


def test_visible_events(engine):
    state = engine.state
    state.use_ti = state.use_fow = True
    state.discovered, state.visibility = 0b11, 0b01
    own, elsewhere, kingdom_wide = _event(0, 30), _event(1, 30), _event(1)
    seen, in_fog, shared = _event(1, 0), _event(1, 1), _event(1, 30, [0])
    events = [own, elsewhere, kingdom_wide, seen, in_fog, shared]
    assert visible_events(state, events) == [own, seen, shared]


# --- Sauvegarde ---


def test_active_events_survive_reload(engine, never, tmp_path):
    engine.events.trigger(engine.state, "revolt", 0)
    engine.events.trigger(engine.state, "golden_age", 1)
    path = tmp_path / "partie.json"
    data = save_game(engine.state, str(path))
    with patch("core.game_state.Map", return_value=_make_map()):
        loaded = load_game(str(path))
    assert loaded.active_events == engine.state.active_events
    reloaded = GameEngine(loaded)
    assert _productions(reloaded, "gold", 4) == _productions(engine, "gold", 4) == [0, 0, 0, 6]
    assert "active_events" in data


def test_old_save_without_active_events(engine, tmp_path):
    path = tmp_path / "partie.json"
    data = save_game(engine.state, str(path))
    del data["active_events"]
    path.write_text(json.dumps(data), encoding="utf-8")
    with patch("core.game_state.Map", return_value=_make_map()):
        assert load_game(str(path)).active_events == []


# --- Alerte et apaisement d'une révolte ---


@pytest.fixture
def revolts(monkeypatch):
    """Une révolte est tirée à chaque round, sans délai de grâce."""
    monkeypatch.setattr(gc, "EVENT_CHANCE", 1.0)
    monkeypatch.setattr(gc, "EVENT_GRACE_TURNS", 0)
    monkeypatch.setattr(gc, "EVENT_WEIGHTS", {"revolt": 1})


def _kinds(engine, kingdom_id=0):
    return [e.kind for e in engine.last_events if e.kingdom_id == kingdom_id]


def test_drawn_revolt_is_announced_one_turn_before(engine, revolts):
    city = engine.state.cities[0]
    city.population = 3
    engine.end_turn()
    [alert] = [e for e in engine.last_events if e.kingdom_id == 0]
    assert alert.kind == "unrest" and city.name in alert.description
    assert (city.population, city.production["gold"]) == (3, 6)  # rien n'est encore perdu
    engine.end_turn()
    assert _kinds(engine) == ["revolt"]
    assert (city.population, city.production["gold"]) == (2, 6)
    assert _productions(engine, "gold", 4) == [0, 0, 0, 6]


def test_only_the_owner_is_warned(engine):
    state = engine.state
    state.use_ti = state.use_fow = True
    state.discovered = state.visibility = (1 << 36) - 1
    alert = engine.events.trigger(state, "unrest", 1)
    revolt = GameEvent("revolt", "", "", 1, "danger", 35)
    assert visible_events(state, [alert, revolt]) == [revolt]


def test_alert_survives_reload(engine, never, tmp_path):
    engine.events.trigger(engine.state, "unrest", 0)
    path = tmp_path / "partie.json"
    save_game(engine.state, str(path))
    with patch("core.game_state.Map", return_value=_make_map()):
        reloaded = GameEngine(load_game(str(path)))
    reloaded.end_turn()
    assert _kinds(reloaded) == ["revolt"]


def test_captured_city_forgets_the_alert(engine, never):
    engine.events.trigger(engine.state, "unrest", 0)
    engine.capture_city(engine.state.cities[0], 1)
    engine.end_turn()
    assert engine.last_events == [] and engine.state.active_events == []


def test_appeasing_during_the_alert_avoids_everything(engine, never):
    state, city = engine.state, engine.state.cities[0]
    city.population, city.stock["gold"] = 4, 50
    engine.events.trigger(state, "unrest", 0)
    price = 3 * (gc.APPEASE_BASE_GOLD + 4 // gc.APPEASE_INHABITANTS_PER_GOLD)
    assert appease_cost(state, city) == {"gold": price}
    assert engine.appease_city(city, 0)
    assert state.player_resources[0]["gold"] == 50 - price
    engine.end_turn()
    assert engine.last_events == [] and city.population == 4 and city.production["gold"] == 6


def test_appeasing_a_revolt_stops_it_at_once_for_the_turns_left(engine, never):
    state, city = engine.state, engine.state.cities[0]
    engine.events.trigger(state, "revolt", 0)
    full = appease_cost(state, city)["gold"]
    engine.end_turn()
    assert city.production["gold"] == 0
    assert appease_cost(state, city)["gold"] == full * 2 // 3
    city.stock["gold"] = 40
    assert engine.appease_city(city, 0)
    engine.end_turn()
    assert city.production["gold"] == 6


def test_refusals_say_why_and_take_nothing(engine):
    state, city = engine.state, engine.state.cities[0]
    city.stock["gold"] = 5
    assert "calme" in engine.appease_error(city, 0)
    engine.events.trigger(state, "unrest", 0)
    assert "le trésor en a 5" in engine.appease_error(city, 0)
    assert "pas à vous" in engine.appease_error(city, 1)
    assert not engine.appease_city(city, 0)
    assert state.player_resources[0]["gold"] == 5 and len(state.active_events) == 1


def test_losses_are_those_of_the_revolt(engine, never):
    state, city = engine.state, engine.state.cities[0]
    engine.end_turn()
    normal = dict(city.production)
    expected = revolt_losses(state, city)
    assert city.production == normal  # simple lecture
    engine.events.trigger(state, "revolt", 0)
    engine.end_turn()
    lost = {name: normal[name] - city.production[name] for name in normal}
    assert expected == {name: amount for name, amount in lost.items() if amount}


def test_ai_pays_for_a_rich_city_only(engine):
    state = engine.state
    rich, poor = state.cities
    for city in state.cities:
        city.stock["gold"] = 60
    engine.events.trigger(state, "unrest", 0)
    engine.events.trigger(state, "unrest", 1)
    state.map.tiles[1].resource = Resource.GOLD3
    rich.population = 2
    assert calm_revolt(state, engine, 0) and not calm_revolt(state, engine, 0)
    assert not calm_revolt(state, engine, 1)
    assert [event.kingdom_id for event in state.active_events] == [1]


def test_warning_keeps_the_frequency_of_events(monkeypatch):
    """L'alerte retarde les révoltes d'un tour, sans changer combien d'événements surviennent."""
    monkeypatch.setattr(gc, "EVENT_GRACE_TURNS", 0)
    engine = GameEngine(make_state(_make_map(), ai_kingdoms=0), random.Random(5))
    add_city(engine.state, 0, 0)
    engine.spawn_unit(UnitType.SOLDIER, 0, 0)
    rounds, drawn, revolts = 40_000, 0, 0
    for _ in range(rounds):
        events = [e for e in engine.events.update(engine.state) if not e.title.startswith("Fin")]
        drawn += sum(e.kind != "revolt" for e in events)  # la révolte suit son alerte
        revolts += sum(e.kind == "revolt" for e in events)
    assert drawn / rounds == pytest.approx(gc.EVENT_CHANCE, rel=0.06)
    # Une fois sur 9 sans forêt, moins les tirages pendant un autre événement à durée
    assert 0.75 < revolts / (drawn * 2 / 9) < 1.05
