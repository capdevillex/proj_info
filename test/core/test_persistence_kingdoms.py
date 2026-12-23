"""Tests de la persistance des royaumes : cités-états et découvertes des IA."""
import json
from unittest.mock import patch

from ai_helpers import make_grid_map, make_state
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from world.kingdom import Kingdom
from world.unit import UnitType


def _saved_game(tmp_path):
    map_ = make_grid_map(4, 1)
    map_.serialize = lambda: {"width": 1, "height": 1, "seed": 1, "avg_cells_per_tile": 1}
    state = make_state(map_, ai_kingdoms=1)
    state.add_kingdom(Kingdom(2, "Cité", (1, 2, 3), is_ai=True, is_city_state=True))
    engine = GameEngine(state)
    engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    engine.refresh_discovery(1)
    engine.queue_research(0, "armures")
    path = tmp_path / "partie.json"
    save_game(state, str(path))
    return path


def _load(path):
    with patch("core.game_state.Map", return_value=make_grid_map(4, 1)):
        return load_game(str(path))


def test_round_trip(tmp_path):
    state = _load(_saved_game(tmp_path))
    assert [k.is_city_state for k in state.kingdoms] == [False, False, True]
    assert state.kingdom_discovered == {1: 0b11}
    assert (state.kingdoms[0].current_research, state.kingdoms[0].research_queue) == ("forge", ["armures"])


def test_old_save_without_new_fields(tmp_path):
    path = _saved_game(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["kingdom_discovered"]
    for kingdom in data["kingdoms"]:
        del kingdom["is_city_state"], kingdom["research_queue"]
    path.write_text(json.dumps(data), encoding="utf-8")

    state = _load(path)
    assert not any(k.is_city_state for k in state.kingdoms)
    assert state.kingdom_discovered == {}
    assert state.kingdoms[0].current_research == "forge" and state.kingdoms[0].research_queue == []
