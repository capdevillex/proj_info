"""Hors de vue, un royaume garde le dernier état vu (core/memory.py)."""
import pytest

from core.game_engine import GameEngine
from core.game_state import GameState
from core.memory import Memory, known_cities, known_state
from core.persistence import load_game, save_game
from core.systems.movement import Movement
from world.city import City
from world.construction import Farm, Fort, Road
from world.kingdom import Kingdom
from world.unit import UnitType


@pytest.fixture
def game():
    """Partie à deux royaumes sous brouillard ; le joueur ne voit rien au loin."""
    state = GameState(60, 40, 7, tile_area=35, log=False)
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    state.use_fow = state.use_ti = True
    return GameEngine(state)


def far_land(engine):
    """Une tuile terrestre et ses voisines terrestres."""
    tiles = engine.state.map.tiles
    tile = next(t for t in tiles.values()
                if not t.is_water() and any(not tiles[n].is_water() for n in t.neighbors))
    return tile.id, sorted(n for n in tile.neighbors if not tiles[n].is_water())


def look(engine, *tile_ids):
    """Le joueur voit ces tuiles, puis les perd de vue."""
    state = engine.state
    state.visibility = sum(1 << t for t in tile_ids)
    state.discovered |= state.visibility
    state.memories.setdefault(0, Memory()).observe(state, state.visibility)
    state.visibility = 0


def found(engine, tile_id, around=()):
    city = City("Bourg", 1, tile_id, engine.state)
    city.tile_ids |= set(around)
    engine.state.add_city(city)
    return city


def test_a_city_founded_out_of_sight_stays_unknown(game):
    center, around = far_land(game)
    look(game, center, *around)
    found(game, center, around)
    assert known_cities(game.state) == []
    assert known_state(game.state).cities == []


def test_the_last_seen_state_is_kept(game):
    center, around = far_land(game)
    city = found(game, center, around)
    tile = game.state.map.tiles[center]
    tile.constructions.append(Farm(tile))
    look(game, center, *around)
    city.population += 3
    tile.constructions.append(Road(tile))
    city.name = "Autre"
    [seen] = known_cities(game.state)
    assert (seen.name, seen.population) == ("Bourg", city.population - 3)
    view = known_state(game.state)
    assert [c.name for c in view.map.tiles[center].constructions] == ["Ferme"]
    assert view.cities[0].tile_ids == {center, *around}
    assert [c.name for c in tile.constructions] == ["Ferme", "Route"]  # la vraie tuile n'a pas changé
    game.state.visibility = 1 << center
    assert known_cities(game.state) == [city]
    assert known_state(game.state).map.tiles[center] is tile


def test_a_bought_map_shows_terrain_only(game):
    center, around = far_land(game)
    found(game, center, around)
    game.state.discovered |= 1 << center
    assert known_cities(game.state) == [] and known_state(game.state).cities == []


def test_without_fog_everything_is_live(game):
    center, around = far_land(game)
    found(game, center, around)
    game.state.use_fow = False
    assert known_state(game.state) is game.state
    assert known_cities(game.state) is game.state.cities


def test_losing_a_city_is_known(game):
    center, around = far_land(game)
    city = found(game, center, around)
    city.owner = 0
    look(game, center, *around)
    game.capture_city(city, 1)
    game.state.visibility = 0
    [seen] = known_cities(game.state)
    assert seen.owner == 1


def test_a_fort_or_road_out_of_sight_does_not_change_the_plans(game):
    center, around = far_land(game)
    look(game, center, *around)
    city = found(game, center, around)
    game.state.discovered |= sum(1 << t for t in around)
    knight = game.spawn_unit(UnitType.CAVALRY, around[0], 0)
    game.state.visibility = 1 << around[0]
    before = Movement.get_reachable_tiles(game.state, knight)
    for tile_id in city.tile_ids - {around[0]}:
        tile = game.state.map.tiles[tile_id]
        tile.constructions += [Fort(tile), Road(tile)]
    assert Movement.get_reachable_tiles(game.state, knight) == before


def test_memory_is_saved(game, tmp_path):
    center, around = far_land(game)
    city = found(game, center, around)
    look(game, center, *around)
    city.name = "Autre"
    path = str(tmp_path / "partie.json")
    save_game(game.state, path)
    loaded = load_game(path)
    memory = game.state.memories[0]
    assert loaded.memories[0].tiles == memory.tiles
    assert loaded.memories[0].cities == memory.cities


def test_old_save_keeps_what_was_discovered(game, tmp_path):
    """Une ancienne partie montrait en direct les tuiles découvertes : elle les garde."""
    center, around = far_land(game)
    found(game, center, around)
    game.state.discovered = sum(1 << t for t in (center, *around))
    path = str(tmp_path / "partie.json")
    save_game(game.state, path)
    import json
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    del data["memory"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)
    loaded = load_game(path)
    loaded.visibility = 0
    assert [c.name for c in known_cities(loaded)] == ["Bourg"]
