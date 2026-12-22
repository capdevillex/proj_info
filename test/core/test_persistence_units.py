"""Tests de sauvegarde des unités dans core/persistence.py"""
import json

import pytest
from core.game_state import GameState
from core.persistence import save_game, load_game
from world.unit import Artillery


@pytest.fixture
def saved_unit(tmp_path):
    """Sauvegarde une petite partie avec une artillerie mal ravitaillée."""
    state = GameState(60, 40, seed=1, tile_area=35, log=False)
    tile_id = next(iter(state.map.tiles))
    unit = Artillery(tile_id=tile_id, owner=0)
    unit.turns_without_supply = 2
    state.map.tiles[tile_id].add_unit(unit)
    state.units.append(unit)
    path = tmp_path / "partie.json"
    save_game(state, str(path))
    return path


def test_supply_counter_survives_reload(saved_unit):
    [unit] = load_game(str(saved_unit)).units
    assert isinstance(unit, Artillery)
    assert unit.turns_without_supply == 2


def test_old_save_without_counter_still_loads(saved_unit):
    data = json.loads(saved_unit.read_text(encoding="utf-8"))
    for unit_data in data["units"]:
        del unit_data["turns_without_supply"]
    saved_unit.write_text(json.dumps(data), encoding="utf-8")
    [unit] = load_game(str(saved_unit)).units
    assert unit.turns_without_supply == 0


def test_old_colon_supply_warning_is_cleared_on_load(saved_unit):
    data = json.loads(saved_unit.read_text(encoding="utf-8"))
    data["units"][0]["type"] = "COLON"
    saved_unit.write_text(json.dumps(data), encoding="utf-8")
    [colon] = load_game(str(saved_unit)).units
    assert colon.turns_without_supply == 0
