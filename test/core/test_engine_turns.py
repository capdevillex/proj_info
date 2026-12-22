"""Tests du cycle de tour du moteur : tours IA puis fin de round."""
import pytest

from ai_helpers import make_grid_map, make_state
from core.ai.base_ai import BaseAI
from core.game_engine import GameEngine
from core.game_state import TurnPhase
from world.unit import UnitType


class RecordingAI(BaseAI):
    """IA de test : note l'état observé à chaque tour, et peut lever une exception."""

    def __init__(self, kingdom_id, calls, error=None):
        super().__init__(kingdom_id, {})
        self.calls = calls
        self.error = error

    def play_turn(self, state, engine):
        self.calls.append(
            (self.kingdom_id, state.active_kingdom_id, state.phase, engine.input_locked, state.turn)
        )
        engine.end_turn()  # doit être sans effet
        if self.error:
            raise self.error


@pytest.fixture
def engine():
    return GameEngine(make_state(make_grid_map(4, 4), ai_kingdoms=2))


def test_end_turn_without_ai(engine):
    engine.end_turn()
    assert engine.state.turn == 1
    assert engine.state.phase == TurnPhase.PLAYER_TURN


def test_ais_play_in_turn_order_before_end_of_round(engine):
    calls = []
    engine.register_ai(RecordingAI(1, calls))
    engine.register_ai(RecordingAI(2, calls))
    engine.state.turn_order = [0, 2, 1]
    engine.end_turn()
    assert calls == [
        (2, 2, TurnPhase.AI_TURN, True, 0),
        (1, 1, TurnPhase.AI_TURN, True, 0),
    ]
    assert engine.state.turn == 1
    assert engine.state.current_kingdom_idx == 0
    assert not engine.input_locked


def test_failing_ai_does_not_lock_game(engine):
    calls = []
    engine.register_ai(RecordingAI(1, calls, error=RuntimeError("boum")))
    engine.register_ai(RecordingAI(2, calls))
    engine.end_turn()
    assert [c[0] for c in calls] == [1, 2]
    assert engine.state.turn == 1
    assert not engine.input_locked


def test_failing_end_of_round_does_not_lock_game(engine):
    engine.register_ai(RecordingAI(1, []))
    engine.economy.update = lambda state: 1 / 0
    with pytest.raises(ZeroDivisionError):
        engine.end_turn()
    assert not engine.input_locked


def test_end_round_resets_units(engine):
    unit = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    unit.has_moved = unit.has_attacked = True
    engine.end_turn()
    assert not unit.has_moved and not unit.has_attacked


def test_player_terra_incognita_does_not_block_ai_units(engine):
    engine.state.use_ti = True
    enemy = engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    mine = engine.spawn_unit(UnitType.SOLDIER, 15, owner=0)
    engine.state.discovered = 0
    assert not engine.move_unit(mine, 14)
    assert engine.move_unit(enemy, 1)
