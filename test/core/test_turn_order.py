"""Ce qui se passe à la fin d'un tour quand marches, soins, blocus et sauvegardes se croisent."""
import json

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core import game_engine
from core.game_engine import GameEngine
from core.game_state import GameState
from core.new_game import GameSettings, add_kingdoms
from core.persistence import load_game, save_game, serialize
from core.systems.assault import strike
from core.systems.events import ActiveEvent
from core.systems.healing import planned_healing
from core.systems.networks import city_networks
from core.systems.orders import next_stop
from world.construction import Port
from world.unit import UnitType

RATE = gc.HEALING_RATIO


@pytest.fixture
def engine():
    """Ligne de 24 tuiles : ville du joueur sur 0-2 ; ports de l'ennemi en 11 et 15, mer entre eux."""
    state = make_state(make_grid_map(24, 2, water={12, 13, 14, *range(33, 42)}), ai_kingdoms=1)
    add_city(state, 0, 1, [0, 2])
    for center, port in ((10, 11), (16, 15)):
        add_city(state, 1, center, [center - 1, center + 1])
        tile = state.map.tiles[port]
        tile.constructions.append(Port(tile))
    for city in state.cities:
        city.stock.update(food=20, gold=50)
    return GameEngine(state)


def test_a_wounded_unit_is_healed_where_its_march_leads(engine):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 8, 0)
    soldier.hp = 0.5 * soldier.BASE_HP
    engine.orders.give([soldier], 1)  # arrive à 5, puis à 2, puis à 1
    engine.end_turn()
    assert soldier.tile_id == 5 and soldier.hp == 0.5 * soldier.BASE_HP
    assert next_stop(engine.state, soldier) == 2
    here = planned_healing(engine.state, soldier)
    there = planned_healing(engine.state, soldier, tile_id=2)
    assert not here.sheltered and there.amount == RATE * soldier.BASE_HP
    engine.end_turn()
    assert soldier.tile_id == 2 and soldier.hp == (0.5 + RATE) * soldier.BASE_HP
    assert engine.orders.is_marching(soldier)  # les soins n'arrêtent pas la marche


def test_a_boat_blockades_as_soon_as_it_gets_there(engine, monkeypatch):
    calls = []
    update = game_engine.update_blockades
    monkeypatch.setattr(game_engine, "update_blockades",
                        lambda *args: calls.append(1) or update(*args))
    boat = engine.spawn_unit(UnitType.BOAT, 41, 0)
    assert len(city_networks(engine.state, 1)) == 1
    plan = engine.orders.give([boat], 13)
    assert plan.turns > 1 and not plan.error
    turns = 0
    while boat.tile_id != 13:
        calls.clear()
        engine._march(0)
        assert len(calls) == 1  # une seule annonce, une fois toutes les marches faites
        if boat.tile_id == 13:
            break
        engine.end_turn()
        turns += 1
        assert turns < 9
    assert len(city_networks(engine.state, 1)) == 2
    assert any("Votre blocus" in text for text, _ in engine.diplomacy.pop_news(0))
    engine.end_turn()
    assert not any("locus" in text for text, _ in engine.diplomacy.pop_news(0))
    engine.orders.give([boat], 41)
    assert len(city_networks(engine.state, 1)) == 1


def test_an_embarked_troop_on_the_march_never_blockades(engine):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 22, 0)
    assert engine.orders.give([soldier], 13).error == ""
    for _ in range(12):
        engine.end_turn()
        assert len(city_networks(engine.state, 1)) == 1
    assert soldier.tile_id == 13


def test_a_group_attack_forbids_healing(engine):
    group = [engine.spawn_unit(UnitType.SOLDIER, t, 0) for t in (0, 2)]
    foe = engine.spawn_unit(UnitType.SOLDIER, 1, 1)
    for unit in group:
        unit.hp = 0.9 * unit.BASE_HP
    assert len(list(strike(engine, group, 1))) == 2 and foe.has_fought
    before = [unit.hp for unit in group]
    engine.end_turn()
    assert [unit.hp for unit in group] == before
    engine.remove_unit(foe)
    engine.end_turn()
    assert all(unit.hp > hp for unit, hp in zip(group, before))


def test_a_group_goes_on_without_a_disbanded_unit(engine):
    group = [engine.spawn_unit(UnitType.SOLDIER, t, 0) for t in (0, 1, 2)]
    engine.orders.give(group, 8)
    engine.end_turn()
    others = [unit for unit in group if engine.orders.get(unit)]
    gone = others.pop()
    engine.disband_units([gone], 0)
    assert gone.id not in engine.state.orders
    assert others and all(engine.orders.get(unit).outlook == 0 for unit in others)
    places = [engine.orders.get(unit).target for unit in others]
    for _ in range(5):
        engine.end_turn()
    assert not engine.state.orders
    assert [unit.tile_id for unit in others] == places


NEW_FIELDS = ("orders", "blockades", "history", "diplomacy")


def _busy_game():
    """Une vraie carte, avec un peu de tout ce que les règles récentes ont à retenir."""
    state = GameState(24, 16, 5, tile_area=8, log=False)
    add_kingdoms(state, GameSettings())
    engine = GameEngine(state)
    engine.setup_start_units()
    colon = next(u for u in state.units if u.owner == 0)
    assert engine.found_city(colon)
    return engine


def test_every_rule_survives_a_save(tmp_path):
    engine = _busy_game()
    state = engine.state
    state.use_ti = state.use_fow = False
    for _ in range(2):
        engine.end_turn()
    city = state.get_cities_by_owner(0)[0]
    free = [t for t in city.tile_ids if not state.map.tiles[t].units]
    soldier = engine.spawn_unit(UnitType.SOLDIER, free[0], 0)
    goal = max((t.id for t in state.map.tiles.values() if not t.is_water() and not t.units),
               key=lambda t: state.map.dist(soldier.tile_id, t))
    engine.orders.give([soldier], goal)
    engine.queue_research(0, "tactique")
    state.active_events.append(ActiveEvent("unrest", 0, 3, city.id))
    state.blockades[3, 7] = [0, 1]
    state.diplomacy.edit(0, 1).trade = True
    data = serialize(state)
    assert data["orders"] and data["history"] and data["active_events"] and data["blockades"]
    assert state.get_kingdom(0).research_queue

    path = tmp_path / "partie.json"
    save_game(state, str(path))
    loaded = load_game(str(path))
    assert json.dumps(serialize(loaded)) == json.dumps(data)
    again = GameEngine(loaded)
    tiles = [soldier.tile_id for _ in range(3) if engine.end_turn() is None]
    moved = next(u for u in loaded.units if u.id == soldier.id)
    assert tiles == [moved.tile_id for _ in range(3) if again.end_turn() is None]  # même marche

    # Une sauvegarde d'avant ces règles
    for field in NEW_FIELDS:
        del data[field]
    for kingdom in data["kingdoms"]:
        kingdom.pop("research_queue", None)
    for unit in data["units"]:
        unit.pop("has_fought")
    path.write_text(json.dumps(data), encoding="utf-8")
    old = GameEngine(load_game(str(path)))
    assert not old.state.orders and not old.state.blockades
    assert not old.state.get_kingdom(0).research_queue
    old.end_turn()
    assert old.state.history.curves[0].start == data["turn"]
