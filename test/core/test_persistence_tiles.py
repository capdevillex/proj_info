"""Tests de la sauvegarde des tuiles modifiées en cours de partie, sur une vraie carte."""
import json

import pytest

from core.game_state import GameState
from core.persistence import load_game, save_game
from world.biome import Biome
from world.resources import Resource


@pytest.fixture
def state():
    return GameState(80, 60, seed=3, tile_area=35, log=False)


def _tiles(state):
    return {t.id: (t.biome, t.resource, t.cells) for t in state.map.tiles.values()}


def test_changed_tile_survives_reload(state, tmp_path):
    tile = next(t for t in state.map.tiles.values() if t.biome == Biome.FOREST)
    state.change_tile(tile.id, Biome.PLAIN, Resource.NONE)
    path = tmp_path / "partie.json"
    save_game(state, str(path))
    loaded = load_game(str(path))

    assert loaded.map.tiles[tile.id].biome == Biome.PLAIN
    assert loaded.map.tiles[tile.id].resource == Resource.NONE
    assert _tiles(loaded) == _tiles(state)
    assert loaded.map.biomes == state.map.biomes
    save_game(loaded, str(path))  # le changement survit aussi à une seconde sauvegarde
    assert _tiles(load_game(str(path))) == _tiles(state)


def test_old_save_without_tile_changes(state, tmp_path):
    path = tmp_path / "partie.json"
    data = save_game(state, str(path))
    del data["tile_changes"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert _tiles(load_game(str(path))) == _tiles(state)
