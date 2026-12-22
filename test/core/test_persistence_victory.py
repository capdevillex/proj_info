"""Tests de la sauvegarde de la fin de partie."""
import json
from unittest.mock import patch

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.persistence import load_game, save_game

NEW_FIELDS = (
    "winner", "victory_type", "victory_turn", "end_acknowledged", "wealth_streaks",
    "settled_kingdoms",
)


def _saved_game(tmp_path):
    map_ = make_grid_map(4, 1)
    map_.serialize = lambda: {"width": 1, "height": 1, "seed": 1, "avg_cells_per_tile": 1}
    engine = GameEngine(make_state(map_, ai_kingdoms=1))
    add_city(engine.state, 0, 0)
    add_city(engine.state, 1, 3)
    engine.end_turn()
    engine.capture_city(engine.state.cities[1], 0)
    engine.end_turn()
    engine.continue_after_end()
    path = tmp_path / "partie.json"
    save_game(engine.state, str(path))
    return path


def _load(path):
    with patch("core.game_state.Map", return_value=make_grid_map(4, 1)):
        return load_game(str(path))


def test_round_trip(tmp_path):
    state = _load(_saved_game(tmp_path))
    assert (state.winner, state.victory_type, state.victory_turn) == (0, "domination", 2)
    assert state.end_acknowledged
    assert state.wealth_streaks == {0: 0, 1: 0}
    assert state.settled_kingdoms == {0, 1}


def test_old_save_without_new_fields(tmp_path):
    path = _saved_game(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for field in NEW_FIELDS:
        del data[field]
    path.write_text(json.dumps(data), encoding="utf-8")
    state = _load(path)
    assert state.winner is None and state.victory_type is None
    GameEngine(state).end_turn()
    assert state.victory_type is None
