"""Les cinq états diplomatiques : passages permis, trêve qui s'éteint, anciennes sauvegardes."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.game_engine import GameEngine
from core.relations import DiplomacyState, Proposal, Status, are_hostile, can_capture, status_of
from core.systems import diplomacy as rules
from core.systems.diplomacy import ALLIANCE, PEACE

CITY_STATE = 3
W = 24


class Clerk(BaseAI):
    """Accepte tout."""

    def play_turn(self, state, engine):
        pass

    def answer(self, state, engine, proposal):
        return None


@pytest.fixture
def engine():
    """Partie neuve : trois grands royaumes et une cité-état, qui se connaissent tous."""
    state = make_state(make_grid_map(W, 3), ai_kingdoms=3)
    state.diplomacy.default = Status.NEUTRAL
    state.get_kingdom(CITY_STATE).is_city_state = True
    for owner in range(4):
        add_city(state, owner, 2 + 6 * owner)
        state.player_resources[owner]["gold"] = 90
    game = GameEngine(state)
    for owner in range(1, 4):
        game.register_ai(Clerk(owner, {}))
    state.diplomacy.met = {k: set(range(4)) - {k} for k in range(4)}
    state.turn = 20
    return game


def test_everyone_starts_neutral_and_nothing_is_taken_without_a_war(engine):
    state = engine.state
    assert all(status_of(state, a, b) is Status.NEUTRAL for a in range(4) for b in range(4) if a != b)
    assert not can_capture(state, 0, 1)
    assert engine.diplomacy.declare_war(0, 1)
    assert are_hostile(state, 0, 1) and not can_capture(state, 0, 1)  # pas le tour même


def test_a_peace_opens_a_truce_that_ends_in_neutrality(engine):
    state = engine.state
    engine.diplomacy.declare_war(0, 1)
    state.turn += gc.WAR_MIN_TURNS
    assert engine.diplomacy.propose(Proposal(PEACE, 0, 1)).accepted
    assert status_of(state, 0, 1) is Status.TRUCE
    end = state.diplomacy.relation(0, 1).truce_until
    assert end == state.turn + gc.TRUCE_TURNS
    state.turn = end - 1
    assert "Trêve" in rules.war_error(state, 0, 1)
    engine.diplomacy.update()
    assert state.diplomacy.relation(0, 1).status is Status.NEUTRAL
    state.turn += 1
    assert rules.war_error(state, 0, 1) is None


def test_only_a_city_state_has_a_protector(engine):
    state = engine.state
    state.diplomacy.influence[0, CITY_STATE] = gc.INFLUENCE_PROTECTOR
    assert engine.diplomacy.propose(Proposal(ALLIANCE, 0, CITY_STATE)).accepted
    assert status_of(state, 0, CITY_STATE) is Status.PROTECTOR
    assert rules.protector_of(state, CITY_STATE) == 0
    assert "protectorat" in rules.war_error(state, 0, CITY_STATE)
    assert rules.break_error(state, 0, CITY_STATE) is None
    state.diplomacy.influence[0, CITY_STATE] = gc.INFLUENCE_KEEP - 1
    engine.diplomacy.update()
    assert status_of(state, 0, CITY_STATE) is Status.NEUTRAL


def test_older_saves_keep_their_wars_and_translate_peace(engine):
    old = {
        "relations": [
            [0, 1, {"status": "PEACE", "since": 8, "truce_until": 25, "trade": True, "last_exchange": -1}],
            [0, 2, {"status": "PEACE", "since": 1, "truce_until": 11, "trade": False, "last_exchange": -1}],
            [0, CITY_STATE, {"status": "ALLIANCE", "since": 5, "truce_until": 5, "trade": False,
                             "last_exchange": -1}],
            [1, 2, {"status": "ALLIANCE", "since": 5, "truce_until": 15, "trade": False,
                    "last_exchange": -1}],
        ],
        "met": [], "reputation": [], "influence": [], "gifts": [], "proposals": [], "refusals": [],
        "news": [],
    }
    state = engine.state
    state.diplomacy = DiplomacyState.deserialize(old)
    state.diplomacy.upgrade(20, {CITY_STATE})
    assert status_of(state, 0, 1) is Status.TRUCE and state.diplomacy.relation(0, 1).trade
    assert status_of(state, 0, 2) is Status.NEUTRAL
    assert status_of(state, 0, CITY_STATE) is Status.PROTECTOR
    assert status_of(state, 1, 2) is Status.ALLIANCE
    assert status_of(state, 1, CITY_STATE) is Status.WAR  # sans relation enregistrée
    again = DiplomacyState.deserialize(state.diplomacy.serialize())
    assert again.default is Status.WAR and again.relations == state.diplomacy.relations
