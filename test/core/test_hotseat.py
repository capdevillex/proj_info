"""Tests du multijoueur local : plusieurs humains jouent à tour de rôle sur le même moteur."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.ai.base_ai import BaseAI
from core.game_engine import GameEngine
from core.game_state import TurnPhase
from world.kingdom import Kingdom
from world.unit import UnitType


class SpyAI(BaseAI):
    """IA qui note le round pendant lequel elle joue."""

    def __init__(self, kingdom_id, calls):
        super().__init__(kingdom_id, {})
        self.calls = calls

    def play_turn(self, state, engine):
        self.calls.append((state.turn, state.phase))


def make_engine(humans: int = 2, ai: int = 1) -> GameEngine:
    """Humains (ids 0, 1...) puis IA, chacun avec une ville sur sa ligne de la grille."""
    state = make_state(make_grid_map(6, 12))
    for kid in range(1, humans + ai):
        state.add_kingdom(Kingdom(kid, f"R{kid}", (0, 0, 0), is_ai=kid >= humans))
    for kid in range(humans + ai):
        add_city(state, kid, kid * 12)
        state.settled_kingdoms.add(kid)
    engine = GameEngine(state)
    state.update_fow()
    return engine


def raze(state, owner):
    state.cities = [c for c in state.cities if c.owner != owner]


def test_humans_play_in_order_then_ais_close_the_round():
    engine, calls = make_engine(humans=3), []
    engine.register_ai(SpyAI(3, calls))
    state = engine.state
    seen = []
    for _ in range(4):
        engine.end_turn()
        seen.append((state.current_player, state.active_kingdom_id, state.turn, len(calls)))
    assert seen == [(1, 1, 0, 0), (2, 2, 0, 0), (0, 0, 1, 1), (1, 1, 1, 1)]
    assert calls == [(0, TurnPhase.AI_TURN)]
    assert not engine.input_locked


def test_order_follows_turn_order():
    engine = make_engine(humans=3)
    engine.state.turn_order = [2, 3, 0, 1]
    seen = []
    for _ in range(4):
        engine.end_turn()
        seen.append(engine.state.current_player)
    assert seen == [1, 2, 0, 1]


def test_units_are_reset_only_at_the_end_of_the_round():
    engine = make_engine()
    unit = engine.spawn_unit(UnitType.SOLDIER, 5, owner=0)
    unit.has_moved = True
    engine.end_turn()
    assert unit.has_moved
    engine.end_turn()
    assert not unit.has_moved


def test_eliminated_human_is_skipped():
    engine = make_engine(humans=3)
    raze(engine.state, 1)
    engine.end_turn()
    assert engine.state.current_player == 2
    raze(engine.state, 0)
    engine.end_turn()
    assert engine.state.current_player == 2
    assert engine.state.turn == 1


def test_human_captured_during_the_ai_turns_does_not_open_the_round():
    engine = make_engine()

    class Conqueror(SpyAI):
        def play_turn(self, state, engine):
            engine.capture_city(state.get_cities_by_owner(0)[0], self.kingdom_id)

    engine.register_ai(Conqueror(2, []))
    engine.end_turn()
    engine.end_turn()
    assert (engine.state.current_player, engine.state.turn) == (1, 1)


def test_failing_round_gives_the_turn_back_to_the_first_human():
    engine = make_engine()
    engine.economy.update = lambda state: 1 / 0
    engine.end_turn()
    with pytest.raises(ZeroDivisionError):
        engine.end_turn()
    assert engine.state.current_player == 0
    assert not engine.input_locked


class TestFog:
    def test_each_human_keeps_their_own_discoveries(self):
        engine = make_engine()
        state = engine.state
        scout = engine.spawn_unit(UnitType.CAVALRY, 5, owner=0)
        assert engine.move_unit(scout, 17)
        first = state.discovered
        assert first >> 5 & 1 and first >> 17 & 1

        engine.end_turn()
        assert state.discovered == state.visibility == state.get_kingdom_visibility(1)
        assert not state.discovered >> 5 & 1
        other = engine.spawn_unit(UnitType.CAVALRY, 40, owner=1)
        assert engine.move_unit(other, 41)
        second = state.discovered

        engine.end_turn()
        assert state.discovered == first
        assert state.visibility == state.get_kingdom_visibility(0)
        engine.end_turn()
        assert state.discovered == second

    def test_waiting_humans_share_the_storage_of_the_ais(self):
        engine = make_engine()
        state = engine.state
        engine.refresh_discovery(2)
        assert set(state.kingdom_discovered) == {2}
        engine.end_turn()
        assert set(state.kingdom_discovered) == {0, 2}
        engine.end_turn()
        assert set(state.kingdom_discovered) == {1, 2}

    def test_terra_incognita_bounds_the_current_human(self):
        engine = make_engine()
        engine.state.use_ti = True
        unit = engine.spawn_unit(UnitType.SOLDIER, 40, owner=1)
        engine.end_turn()
        assert engine.move_unit(unit, 41)


class TestElimination:
    def test_game_goes_on_while_a_human_remains(self):
        engine = make_engine(humans=2, ai=2)
        raze(engine.state, 0)
        engine.end_turn()
        engine.end_turn()
        assert engine.state.victory_type is None
        assert not engine.game_over_pending

    def test_game_ends_when_every_human_is_eliminated(self):
        engine = make_engine(humans=2, ai=2)
        raze(engine.state, 0)
        raze(engine.state, 1)
        engine.end_turn()
        assert (engine.state.winner, engine.state.victory_type) == (None, "elimination")

    def test_last_human_wins_by_domination(self):
        engine = make_engine(humans=2, ai=0)
        engine.capture_city(engine.state.get_cities_by_owner(1)[0], 0)
        engine.end_turn()
        assert (engine.state.winner, engine.state.victory_type) == (0, "domination")

    def test_elimination_is_reported_for_one_round(self):
        engine = make_engine(humans=3)
        raze(engine.state, 1)
        engine.end_turn()
        assert engine.last_eliminated == []
        engine.end_turn()
        assert engine.last_eliminated == [1]
        engine.end_turn()
        engine.end_turn()
        assert engine.last_eliminated == []

    def test_loading_does_not_report_past_eliminations(self):
        engine = make_engine()
        raze(engine.state, 1)
        resumed = GameEngine(engine.state)
        resumed.end_turn()
        assert resumed.last_eliminated == []

    def test_game_without_humans_has_no_elimination(self):
        engine = make_engine(humans=1, ai=2)
        engine.state.kingdoms[0].is_ai = True
        raze(engine.state, 0)
        engine.end_turn()
        assert engine.state.turn == 1
        assert engine.state.victory_type is None
