"""Tests de la mémoire de la partie (core/history.py)."""
import json
from unittest.mock import patch

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.history import (
    CAPTURE, ELIMINATION, METRICS, WAR, Curve, History, Moment, _pack, _unpack,
)
from core.persistence import load_game, save_game
from world.unit import UnitType


def _engine():
    map_ = make_grid_map(6, 1)
    map_.serialize = lambda: {"width": 1, "height": 1, "seed": 1, "avg_cells_per_tile": 1}
    engine = GameEngine(make_state(map_, ai_kingdoms=1))
    add_city(engine.state, 0, 0, tiles=[1])
    add_city(engine.state, 1, 4)
    return engine


def _load(path):
    with patch("core.game_state.Map", return_value=make_grid_map(6, 1)):
        return load_game(str(path))


def test_one_value_per_turn_from_the_start():
    engine = _engine()
    first = engine.state.turn
    engine.end_turn()
    engine.end_turn()
    for curve in engine.state.history.curves.values():
        assert (curve.start, curve.last_turn) == (first, first + 2)
        assert all(len(curve.values[name]) == 3 for name in METRICS)
        assert curve.at("cities", first) == 1
        assert curve.at("gold", first - 1) is None and curve.at("gold", first + 3) is None
    assert engine.state.history.curves[0].at("land", first) == len(engine.state.cities[0].tile_ids)


def test_army_counts_attack_and_health():
    engine = _engine()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
    soldier.hp = soldier.BASE_HP / 2
    engine.state.history.record(engine.state)
    assert engine.state.history.curves[0].at("army", engine.state.turn) == round(soldier.BASE_ATTACK / 2)


def test_same_turn_is_recorded_once():
    engine = _engine()
    history = engine.state.history
    history.record(engine.state)
    history.record(engine.state)
    assert len(history.curves[0].values["gold"]) == 1


def test_war_capture_and_elimination_are_remembered():
    engine = _engine()
    state = engine.state
    engine.end_turn()
    city = state.cities[1]
    turn = state.turn
    engine.capture_city(city, 0)
    engine.diplomacy._open_war(1, 0)
    engine.end_turn()
    assert Moment(turn, CAPTURE, 0, 1, city.name) in state.history.moments
    assert Moment(turn, WAR, 1, 0) in state.history.moments
    ends = [m for m in state.history.moments if m.kind == ELIMINATION]
    assert ends == [Moment(state.turn, ELIMINATION, 1)]
    engine.end_turn()
    assert [m for m in state.history.moments if m.kind == ELIMINATION] == ends


def test_packing_round_trip():
    values = [3] * 12 + [0, 5, 5, 1200]
    assert _pack(values) == "3x12 0 5x2 1200"
    assert _unpack(_pack(values)) == values and _unpack("") == []


def test_saved_with_the_game(tmp_path):
    engine = _engine()
    engine.end_turn()
    engine.capture_city(engine.state.cities[1], 0)
    engine.end_turn()
    path = tmp_path / "partie.json"
    save_game(engine.state, str(path))
    assert engine.state.history.moments
    assert _load(path).history == engine.state.history


def test_old_save_starts_its_curves_when_loaded(tmp_path):
    engine = _engine()
    engine.end_turn()
    engine.capture_city(engine.state.cities[1], 0)
    engine.end_turn()
    path = tmp_path / "partie.json"
    save_game(engine.state, str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["history"]
    path.write_text(json.dumps(data), encoding="utf-8")
    state = _load(path)
    assert state.history == History()
    turn = state.turn
    GameEngine(state).end_turn()
    assert state.history.curves[0].start == turn
    assert state.history.curves[0].last_turn == turn + 1
    assert not state.history.moments  # date d'une élimination déjà faite inconnue
    assert state.history.gone == {1}


def test_empty_curve_has_no_value():
    assert Curve(4).last_turn == 3 and Curve(4).at("gold", 4) is None
