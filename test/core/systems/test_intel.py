"""Achat de cartes et de vision : ce qui s'ouvre, ce qui se paie, et ce qui s'arrête."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.game_engine import GameEngine
from core.relations import DiplomacyState, Proposal, Status
from core.systems import diplomacy as rules
from core.systems import intel
from core.systems.diplomacy import MAP, VISION

W = 40


class Clerk(BaseAI):
    def play_turn(self, state, engine):
        pass

    def answer(self, state, engine, proposal):
        return None


@pytest.fixture
def engine():
    """Le joueur et deux royaumes IA, chacun chez soi sur une longue bande de terre."""
    state = make_state(make_grid_map(W, 2), ai_kingdoms=2)
    state.diplomacy.default = Status.NEUTRAL
    state.use_ti = state.use_fow = True
    for owner in range(3):
        add_city(state, owner, 2 + 16 * owner)
        state.player_resources[owner]["gold"] = 90
    game = GameEngine(state)
    for owner in (1, 2):
        game.register_ai(Clerk(owner, {}))
        game.refresh_discovery(owner)
    state.update_fow()
    state.diplomacy.met = {k: set(range(3)) - {k} for k in range(3)}
    state.turn = 20
    return game


def buy(engine, kind, seller=1, buyer=0):
    return engine.diplomacy.propose(Proposal(kind, buyer, seller))


def test_a_bought_map_discovers_without_showing(engine):
    state = engine.state
    news = intel.new_tiles(state, 0, 1)
    seen = state.visibility
    price = intel.map_price(state, 0, 1)
    assert news and buy(engine, MAP).accepted
    assert state.discovered & news == news and state.visibility == seen
    assert (state.player_resources[0]["gold"], state.player_resources[1]["gold"]) == (90 - price, 90 + price)
    assert "rien" in buy(engine, MAP).text


def test_a_map_bought_by_an_ai_is_its_own(engine):
    state = engine.state
    news = intel.new_tiles(state, 2, 1)
    assert buy(engine, MAP, buyer=2).accepted
    assert state.kingdom_discovered[2] & news == news


def test_the_price_grows_with_the_news(engine, monkeypatch):
    monkeypatch.setattr(gc, "INTEL_MIN_PRICE", 0)  # la carte de test est toute petite
    state = engine.state
    before = intel.map_price(state, 0, 1)
    state.kingdom_discovered[1] = (1 << len(state.map.tiles)) - 1
    assert intel.map_price(state, 0, 1) > before


def test_a_bought_vision_lasts_a_while(engine):
    state = engine.state
    theirs = state.own_visibility(1)
    assert theirs & ~state.visibility
    assert buy(engine, VISION).accepted
    assert state.visibility & theirs == theirs and state.discovered & theirs == theirs
    assert "déjà" in buy(engine, VISION).text
    assert intel.vision_until(state, 0, 1) == state.turn + gc.VISION_TURNS
    assert state.get_kingdom_visibility(1) == theirs  # le vendeur ne voit rien de plus
    state.turn += gc.VISION_TURNS
    state.update_fow()
    assert not state.visibility & theirs & ~state.own_visibility(0)


def test_war_closes_the_vision_at_once(engine):
    state = engine.state
    buy(engine, VISION)
    only_theirs = state.own_visibility(1) & ~state.own_visibility(0)
    assert engine.diplomacy.declare_war(1, 0)
    assert not state.visibility & only_theirs and not state.diplomacy.vision
    assert "paix" in buy(engine, VISION).text and "paix" in buy(engine, MAP).text


def test_a_human_accepts_or_refuses_an_offer(engine):
    state = engine.state
    proposal = Proposal(MAP, 1, 0)
    assert engine.diplomacy.propose(proposal).accepted is None
    known = state.kingdom_discovered[1]
    assert engine.diplomacy.answer(proposal, True) is None
    assert state.kingdom_discovered[1] == known | state.discovered


def test_bought_vision_is_saved(engine):
    state = engine.state
    buy(engine, VISION)
    again = DiplomacyState.deserialize(state.diplomacy.serialize())
    assert again.vision == state.diplomacy.vision
    assert rules.intel_price(state, Proposal(VISION, 0, 2)) >= gc.VISION_BASE_PRICE


def test_bought_vision_includes_what_embassies_show_the_seller(engine):
    state = engine.state
    partner = add_city(state, 2, W + 24)
    cities = partner.get_visibility_mask(state.map)
    state.diplomacy.edit(1, 2).trade = True
    state.get_kingdom(1).researched.add("ambassades")
    assert state.own_visibility(1) & cities == cities
    assert not state.get_kingdom_visibility(0) & cities
    assert buy(engine, VISION).accepted
    assert state.visibility & cities == cities
    assert not state.partner_vision(0)  # acheter la vision ne fait pas un partenaire
