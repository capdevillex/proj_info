"""Ruines à explorer : placement, fouille, récompenses, mémoire et sauvegarde."""
import json

import pytest

from config import GameConfig as gc
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import GameSettings, add_kingdoms
from core.persistence import load_game, save_game
from core.placement import hop_distances
from core.ruins import EXPLORED, INTACT, Ruin, appearance
from core.systems.ruins import place_ruins
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import UnitType

KINDS = tuple(gc.RUIN_REWARD_WEIGHTS)


def _game(map_size=MapSize.MEDIUM, seed=11):
    settings = GameSettings(map_size=map_size, city_states=2, seed=seed)
    state = GameState(*map_size.dimensions, seed, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    return state, engine


@pytest.mark.parametrize("map_size, count", [(MapSize.MEDIUM, 10), (MapSize.LARGE, 15)])
def test_placement(map_size, count):
    state, engine = _game(map_size)
    starts = [u.tile_id for u in state.units if u.unit_type is UnitType.COLON]
    before = {t.id: (t.biome, t.resource) for t in state.map.tiles.values()}
    engine.setup_ruins()

    assert len(state.ruins) == count
    assert before == {t.id: (t.biome, t.resource) for t in state.map.tiles.values()}
    assert starts == [u.tile_id for u in state.units if u.unit_type is UnitType.COLON]
    distances = [hop_distances(state.map, [s]) for s in starts]
    taken = {t for c in state.cities for t in c.tile_ids}
    shares = [0] * len(starts)
    for tile_id in state.ruins:
        tile = state.map.tiles[tile_id]
        assert not tile.is_water() and tile.resource == Resource.NONE and tile_id not in taken
        near = [d[tile_id] for d in distances]
        assert min(near) >= gc.RUIN_MIN_START_DISTANCE
        shares[near.index(min(near))] += 1
        others = hop_distances(state.map, [tile_id], limit=gc.RUIN_SPACING - 2)
        assert set(state.ruins) & set(others) == {tile_id}
    assert max(shares) - min(shares) <= 1  # aucun royaume avantagé

    again, other = _game(map_size)
    other.setup_ruins()
    assert list(again.ruins) == list(state.ruins)


def test_no_start_no_ruin():
    state, _ = _game()
    assert place_ruins(state.map, [], set()) == {}


# ---------- Fouille ----------


@pytest.fixture
def table():
    """Petite partie avec la ville du joueur, un soldat et deux tuiles libres en ligne."""
    state = GameState(80, 60, seed=3, tile_area=35, log=False)
    state.add_kingdom(Kingdom(1, "Voisins", (200, 0, 0), is_ai=True))
    engine = GameEngine(state)
    engine.setup_start_units()
    assert engine.found_city(state.units[0])
    city = state.cities[0]
    city.stock.update(wood=0, stone=0, iron=0, gold=0)

    def open_land(t):
        tile = state.map.tiles[t]
        return (not tile.is_water() and not tile.has_units()
                and not any(t in c.tile_ids for c in state.cities))

    tiles = state.map.tiles
    for start in sorted(tiles):
        near = next((n for n in sorted(tiles[start].neighbors) if open_land(n)), None)
        far = near is not None and next(
            (n for n in sorted(tiles[near].neighbors)
             if open_land(n) and n != start and n not in tiles[start].neighbors), None)
        if open_land(start) and far:
            break
    soldier = engine.spawn_unit(UnitType.SOLDIER, start, 0)
    return state, engine, city, soldier, near, far


def _force(monkeypatch, kind):
    """Fait passer une sorte de récompense devant les autres."""
    weights = {name: 1 if name != kind else 10**9 for name in KINDS}
    monkeypatch.setattr(gc, "RUIN_REWARD_WEIGHTS", weights)


def test_entering_explores_once(table, monkeypatch):
    state, engine, city, soldier, near, _ = table
    _force(monkeypatch, "gold")
    state.ruins = {near: Ruin()}
    seen = []
    engine.on_action = seen.append
    assert engine.move_unit(soldier, near)

    assert state.ruins[near].explorer == 0
    gold = city.stock["gold"]
    assert gc.RUIN_GOLD[0] <= gold <= gc.RUIN_GOLD[1]
    assert [a.kind for a in seen if type(a).__name__ == "RuinExplored"] == ["gold"]
    assert any("Ruines fouillées" in text for text, _ in engine.diplomacy.pop_news(0))
    assert engine.ruin_error(near, 0) == "Cette ruine a déjà été fouillée"
    engine._explore(near, 0, soldier)
    assert city.stock["gold"] == gold


def test_city_states_leave_ruins_alone(table):
    state, engine, _, soldier, near, _ = table
    state.get_kingdom(1).is_city_state = True
    state.ruins = {near: Ruin()}
    soldier.owner = 1
    assert engine.move_unit(soldier, near)
    assert not state.ruins[near].explored


def test_passing_through_a_march_of_several_turns(table):
    state, engine, _, soldier, _, _ = table
    distances = hop_distances(
        state.map, [soldier.tile_id], passable=lambda t: not state.map.tiles[t].is_water())
    goal = max(distances, key=lambda t: (distances[t], -t))
    plan = engine.orders.give([soldier], goal)
    assert not plan.error and plan.turns > 1
    path = engine.orders.route(soldier).tiles
    passed = list(path)[1]
    state.ruins = {passed: Ruin()}
    for _ in range(plan.turns):
        engine.end_turn()
    assert state.ruins[passed].explorer == 0


def test_full_storage_gives_something_else(table, monkeypatch):
    state, engine, city, soldier, near, _ = table
    _force(monkeypatch, "materials")
    city.stock.update(wood=20, stone=20, iron=20, gold=100)
    state.ruins = {near: Ruin()}
    seen = []
    engine.on_action = seen.append
    engine.move_unit(soldier, near)
    kind = next(a.kind for a in seen if type(a).__name__ == "RuinExplored")
    assert kind not in ("gold", "materials")


def test_science_is_kept_without_research(table, monkeypatch):
    state, engine, _, soldier, near, _ = table
    _force(monkeypatch, "science")
    state.ruins = {near: Ruin()}
    engine.move_unit(soldier, near)
    assert state.get_kingdom(0).research_progress >= gc.RUIN_SCIENCE[0]


def test_map_reveals_without_moving(table, monkeypatch):
    state, engine, _, soldier, near, _ = table
    _force(monkeypatch, "map")
    state.use_ti = state.use_fow = True
    state.update_fow()
    before = state.discovered
    state.ruins = {near: Ruin()}
    engine.move_unit(soldier, near)
    around = hop_distances(state.map, [near], limit=gc.RUIN_MAP_RADIUS)
    assert all(state.discovered >> t & 1 for t in around)
    assert state.discovered != before


@pytest.mark.parametrize("kind", ["recruit", "heal", "collapse"])
def test_unit_rewards(table, monkeypatch, kind):
    state, engine, _, soldier, near, _ = table
    _force(monkeypatch, kind)
    soldier.hp = 5 if kind == "heal" else soldier.BASE_HP
    state.ruins = {near: Ruin()}
    count = len(state.units)
    engine.move_unit(soldier, near)
    if kind == "recruit":
        assert len(state.units) == count + 1
    elif kind == "heal":
        assert soldier.hp == soldier.BASE_HP
    else:
        assert 0 < soldier.hp < soldier.BASE_HP


def test_collapse_never_kills(table, monkeypatch):
    state, engine, _, soldier, near, _ = table
    _force(monkeypatch, "collapse")
    soldier.hp = 2
    state.ruins = {near: Ruin()}
    engine.move_unit(soldier, near)
    assert soldier.hp == 1


def test_building_explores_but_a_road_does_not(table, monkeypatch):
    state, engine, city, _, _, _ = table
    _force(monkeypatch, "gold")
    tile = state.map.tiles[next(
        n for n in sorted(state.map.tiles[city.center_tile_id].neighbors)
        if not state.map.tiles[n].is_water())]
    city.tile_ids.add(tile.id)
    state.ruins = {tile.id: Ruin()}
    city.stock.update(wood=20, stone=20, gold=50)
    assert engine.build_construction(tile, "Route", 0)
    assert not state.ruins[tile.id].explored
    assert engine.build_construction(tile, "Fort", 0)
    assert state.ruins[tile.id].explorer == 0


def test_memory_keeps_what_was_last_seen(table):
    state, engine, _, _, near, _ = table
    state.use_fow = True
    state.ruins = {near: Ruin()}
    state.visibility = 0
    engine._explore(near, 1, None)  # fouillée par un autre, hors de vue
    state.ruins[near].seen.discard(0)
    assert appearance(state, near) == INTACT
    assert near in engine.known_ruins(0, {near})
    engine.observe_ruins(0, 1 << near)
    assert appearance(state, near) == EXPLORED
    state.use_fow = False
    assert appearance(state, near) == EXPLORED


def test_save_and_old_save(table, tmp_path):
    state, _, _, _, near, far = table
    state.ruins = {near: Ruin(1, {1}), far: Ruin()}
    path = tmp_path / "partie.json"
    data = save_game(state, str(path))
    assert load_game(str(path)).ruins == state.ruins

    del data["ruins"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_game(str(path)).ruins == {}


def test_ai_fetches_a_known_ruin():
    state, engine = _game()
    register_controllers(engine)
    for unit in [u for u in state.units if u.unit_type is UnitType.COLON]:
        engine.found_city(unit)
    kingdom_id = next(k.kingdom_id for k in state.kingdoms if k.is_ai and not k.is_city_state)
    home = next(c for c in state.cities if c.owner == kingdom_id)
    around = hop_distances(
        state.map, [home.center_tile_id], limit=2,
        passable=lambda t: not state.map.tiles[t].is_water())
    site = next(t for t, d in around.items() if d == 2 and not state.map.tiles[t].has_units())
    state.ruins = {site: Ruin()}
    free = next(t for t, d in around.items() if d == 1 and not state.map.tiles[t].has_units())
    for tile_id in (home.center_tile_id, free):
        if not state.map.tiles[tile_id].has_units():
            engine.spawn_unit(UnitType.SOLDIER, tile_id, kingdom_id)
    for _ in range(3):
        engine.controller_of(kingdom_id).play_turn(state, engine)
        for unit in state.units:
            unit.reset_turn()
    assert state.ruins[site].explorer == kingdom_id
