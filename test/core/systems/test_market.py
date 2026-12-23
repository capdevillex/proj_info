"""Prix des matériaux : ils suivent les stocks et les besoins, et ne se prêtent pas au va-et-vient."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.ai.diplomat import exchange_refusal
from core.game_engine import GameEngine
from core.relations import Proposal
from core.systems import diplomacy as rules
from core.systems import market
from core.systems.diplomacy import EXCHANGE
from core.treasury import MATERIALS

W = 24
GLUTTED, STARVED = 1, 2


class Trader(BaseAI):
    def play_turn(self, state, engine):
        pass

    def answer(self, state, engine, proposal):
        return exchange_refusal(state, self.kingdom_id, proposal)


@pytest.fixture
def engine():
    """Le joueur, un royaume qui déborde de tout et un royaume qui manque de tout."""
    state = make_state(make_grid_map(W, 3), ai_kingdoms=2)
    state.diplomacy.default = rules.Status.NEUTRAL
    for owner in range(3):
        add_city(state, owner, 2 + 8 * owner)
        state.player_resources[owner]["gold"] = 90
    add_city(state, GLUTTED, W + 13)  # de la place pour acheter encore, s'il le voulait
    for resource in MATERIALS:
        capacity = state.player_resources[0].capacity(resource)
        state.player_resources[0][resource] = capacity // 2
        state.player_resources[GLUTTED][resource] = state.player_resources[GLUTTED].capacity(resource) * 3 // 4
        state.player_resources[STARVED][resource] = 0
    game = GameEngine(state)
    for owner in (GLUTTED, STARVED):
        game.register_ai(Trader(owner, {}))
    state.diplomacy.met = {k: set(range(3)) - {k} for k in range(3)}
    state.turn = 20
    return game


def deal(receiver, resource="wood", selling=False):
    return Proposal(EXCHANGE, 0, receiver, resource=resource, selling=selling)


def test_the_price_follows_stocks_and_needs(engine):
    state = engine.state
    for resource in MATERIALS:
        assert market.quote(state, GLUTTED, resource, True) < market.quote(state, STARVED, resource, True)
        assert market.quote(state, GLUTTED, resource, False) < market.quote(state, STARVED, resource, False)
        for kingdom_id in (GLUTTED, STARVED):
            assert market.quote(state, kingdom_id, resource, False) < market.quote(state, kingdom_id, resource, True)


def test_a_glutted_kingdom_will_not_buy_and_a_starved_one_will_not_sell(engine):
    assert "regorgent" in engine.diplomacy.propose(deal(GLUTTED, selling=True)).text
    engine.state.player_resources[STARVED]["food"] = gc.EXCHANGE_LOT + 1
    reply = engine.diplomacy.propose(deal(STARVED, "food"))
    assert not reply.accepted and not any(c.isdigit() for c in reply.text)


def test_the_shown_price_is_paid(engine):
    state = engine.state
    proposal = deal(GLUTTED)
    price = rules.exchange_price(state, proposal)
    assert engine.diplomacy.propose(proposal).accepted
    assert state.player_resources[0]["gold"] == 90 - price


def test_buying_here_to_sell_there_is_impossible_the_same_turn(engine):
    state = engine.state
    cheap = rules.exchange_price(state, deal(GLUTTED))
    dear = rules.exchange_price(state, deal(STARVED, selling=True))
    assert dear > cheap  # l'écart entre royaumes existe : seul le délai l'empêche
    assert engine.diplomacy.propose(deal(GLUTTED)).accepted
    assert "d'en avoir acheté" in rules.proposal_error(state, deal(STARVED, selling=True))
    state.turn += gc.MARKET_RESALE_TURNS
    assert engine.diplomacy.propose(deal(STARVED, selling=True)).accepted


def test_no_loop_with_one_kingdom(engine):
    """Acheter puis revendre au même royaume ne rend pas l'or dépensé."""
    state = engine.state
    bought = rules.exchange_price(state, deal(GLUTTED))
    sold = rules.exchange_price(state, deal(GLUTTED, selling=True))
    assert sold < bought


def test_the_resale_delay_survives_a_save(engine):
    state = engine.state
    engine.diplomacy.propose(deal(GLUTTED))
    again = type(state.diplomacy).deserialize(state.diplomacy.serialize())
    assert again.bought == state.diplomacy.bought and again.sold == state.diplomacy.sold
