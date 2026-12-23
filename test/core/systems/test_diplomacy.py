"""Règles de la diplomatie : guerre, paix, alliances, commerce et cités-états."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from core.relations import Proposal, Status, are_allied, are_hostile
from core.systems import diplomacy as rules
from core.systems.diplomacy import ALLIANCE, EXCHANGE, PEACE, TRADE
from core.systems.forecast import gold_change
from core.systems.logistics import Logistics
from core.systems.victory import DOMINATION, Victory
from world.unit import UnitType

CITY_STATE = 3
W = 24


class Clerk(BaseAI):
    """Accepte tout, ou refuse avec la même raison."""

    reason = None

    def play_turn(self, state, engine):
        pass

    def answer(self, state, engine, proposal):
        return self.reason


@pytest.fixture
def engine():
    """Trois grands royaumes (0 humain, 1 et 2 IA) et une cité-état, qui se connaissent tous."""
    state = make_state(make_grid_map(W, 3), ai_kingdoms=3)
    state.get_kingdom(CITY_STATE).is_city_state = True
    for owner in range(4):
        add_city(state, owner, 2 + 6 * owner)
        state.player_resources[owner]["gold"] = 90
    game = GameEngine(state)
    for owner in range(1, 4):
        game.register_ai(Clerk(owner, {}))
    state.diplomacy.met = {k: set(range(4)) - {k} for k in range(4)}
    state.turn = 20
    set_status(state, 0, CITY_STATE, Status.NEUTRAL)
    return game


def set_status(state, a, b, status, since=0, truce=0):
    relation = state.diplomacy.edit(a, b)
    relation.status, relation.since, relation.truce_until = status, since, truce
    if truce and status is Status.NEUTRAL:
        relation.status = Status.TRUCE


def offer(engine, kind, sender=0, receiver=1, **details):
    return engine.diplomacy.propose(Proposal(kind, sender, receiver, **details))


def gold(engine, kingdom_id):
    return engine.state.player_resources[kingdom_id]["gold"]


# ---------- Guerre et paix ----------


def test_peace_then_truce_then_war(engine):
    state = engine.state
    assert offer(engine, PEACE, gold=30).accepted
    assert not are_hostile(state, 0, 1)
    assert (gold(engine, 0), gold(engine, 1)) == (60, 120)
    assert "Trêve" in rules.war_error(state, 0, 1) and "Trêve" in rules.war_error(state, 1, 0)
    assert not engine.diplomacy.declare_war(1, 0)
    state.turn += gc.TRUCE_TURNS
    assert engine.diplomacy.declare_war(1, 0)
    assert are_hostile(state, 0, 1)
    assert rules.reputation(state, 1) == -gc.REPUTATION_WAR and rules.reputation(state, 0) == 0
    assert "Négociable" in offer(engine, PEACE).text


def test_a_refusal_gives_its_reason_and_a_delay(engine):
    engine.controller_of(1).reason = "Jamais"
    assert offer(engine, PEACE) == (False, "Jamais")
    assert "réessayez" in offer(engine, PEACE).text
    assert offer(engine, PEACE, 1, 2).accepted  # les autres peuvent toujours négocier
    engine.controller_of(1).reason = None
    engine.state.turn += gc.PROPOSAL_COOLDOWN
    assert offer(engine, PEACE).accepted


def test_strangers_cannot_talk_but_an_envoy_introduces_itself(engine):
    state = engine.state
    state.diplomacy.met = {0: set(), 1: {0}}
    assert "rencontré" in offer(engine, PEACE).text
    assert offer(engine, PEACE, 1, 0).accepted is None  # un humain répond à son tour
    assert state.diplomacy.knows(0, 1)


def test_kingdoms_meet_when_they_see_each_other(engine):
    state = engine.state
    state.diplomacy.met.clear()
    engine.refresh_discovery(1)
    assert rules.known_kingdoms(state, 1) == []
    engine.spawn_unit(UnitType.SOLDIER, 9, 2)
    engine.refresh_discovery(1)
    assert rules.known_kingdoms(state, 1) == [2] and rules.known_kingdoms(state, 2) == []


def test_eliminated_kingdoms_are_out_of_diplomacy(engine):
    state = engine.state
    state.cities = [c for c in state.cities if c.owner != 1]
    assert rules.known_kingdoms(state, 0) == [2, CITY_STATE]
    assert "plus en jeu" in offer(engine, PEACE).text


# ---------- Alliances ----------


def test_alliance_needs_a_long_peace(engine):
    state = engine.state
    assert "paix" in offer(engine, ALLIANCE).text
    set_status(state, 0, 1, Status.NEUTRAL, since=state.turn)
    assert "Trop tôt" in offer(engine, ALLIANCE).text
    state.turn += gc.ALLIANCE_PEACE_TURNS
    assert offer(engine, ALLIANCE).accepted
    assert "Rompez" in rules.war_error(state, 0, 1)


def test_attacking_a_kingdom_brings_its_allies_in(engine):
    state = engine.state
    for a, b, status in ((0, 1, Status.NEUTRAL), (0, 2, Status.NEUTRAL), (1, 2, Status.ALLIANCE)):
        set_status(state, a, b, status)
    assert engine.diplomacy.declare_war(0, 1)
    assert are_hostile(state, 0, 1) and are_hostile(state, 0, 2) and are_allied(state, 1, 2)
    assert rules.reputation(state, 2) == 0
    texts = [text for text, _ in engine.diplomacy.pop_news(0)]
    assert len(texts) == 2 and "défendre" in texts[1]
    assert engine.diplomacy.pop_news(0) == []


def test_the_ally_of_an_ally_is_protected(engine):
    state = engine.state
    for a, b, status in ((0, 1, Status.NEUTRAL), (0, 2, Status.ALLIANCE), (1, 2, Status.ALLIANCE)):
        set_status(state, a, b, status)
    assert "votre allié" in rules.war_error(state, 0, 1)
    set_status(state, 0, 2, Status.NEUTRAL, truce=state.turn + 4)
    assert "trêve" in rules.war_error(state, 0, 1)


def test_no_alliance_with_the_enemy_of_an_ally(engine):
    state = engine.state
    set_status(state, 0, 1, Status.NEUTRAL)
    set_status(state, 1, 2, Status.ALLIANCE)
    assert "Guerre entre" in offer(engine, ALLIANCE).text


def test_breaking_an_alliance_is_possible_but_costly(engine):
    state = engine.state
    set_status(state, 0, 1, Status.ALLIANCE, truce=state.turn + 1)
    assert not engine.diplomacy.break_alliance(0, 1)
    state.turn += 1
    assert engine.diplomacy.break_alliance(0, 1)
    assert state.diplomacy.relation(0, 1).status is Status.TRUCE
    assert rules.is_distrusted(state, 0) and not rules.is_distrusted(state, 1)
    assert not engine.diplomacy.declare_war(0, 1)
    state.turn += gc.BREAK_TRUCE_TURNS
    assert engine.diplomacy.declare_war(0, 1)


def test_allies_supply_each_other(engine):
    state = engine.state
    set_status(state, 0, 1, Status.NEUTRAL)
    assert 8 + W not in Logistics.get_supplied_tiles(state, 0)
    set_status(state, 0, 1, Status.ALLIANCE)
    assert 8 + W in Logistics.get_supplied_tiles(state, 0)


def test_domination_requires_the_end_of_allies_too(engine):
    state = engine.state
    state.settled_kingdoms = {0, 1, 2}
    set_status(state, 0, 1, Status.ALLIANCE)
    state.cities = [c for c in state.cities if c.owner != 2]
    assert Victory.check(state) is None
    state.cities = [c for c in state.cities if c.owner != 1]
    assert Victory.check(state) == (0, DOMINATION)


# ---------- Commerce ----------


def test_trade_pays_both_sides_until_war(engine):
    state = engine.state
    set_status(state, 0, 1, Status.NEUTRAL)
    before = gold_change(state, 0)
    assert offer(engine, TRADE).accepted
    assert (gold(engine, 0), gold(engine, 1)) == (70, 70)
    assert rules.income(state, 0) == rules.income(state, 1) == gc.TRADE_BASE_GOLD
    assert gold_change(state, 0) == before + gc.TRADE_BASE_GOLD
    engine.diplomacy.update()
    assert gold(engine, 0) == 72
    assert engine.diplomacy.declare_war(0, 1)
    assert rules.income(state, 0) == 0 and not state.diplomacy.relation(0, 1).trade


def test_trade_can_be_ended_freely(engine):
    set_status(engine.state, 0, 1, Status.NEUTRAL)
    assert offer(engine, TRADE).accepted
    assert engine.diplomacy.end_trade(1, 0) and not engine.diplomacy.end_trade(1, 0)
    assert rules.reputation(engine.state, 1) == 0


@pytest.mark.parametrize("selling", [True, False])
def test_materials_are_exchanged_for_gold(engine, selling):
    state = engine.state
    set_status(state, 0, 1, Status.NEUTRAL)
    seller, buyer = (0, 1) if selling else (1, 0)
    assert "insuffisant" in offer(engine, EXCHANGE, resource="wood", selling=selling).text
    state.player_resources[seller]["wood"] = 15
    price = rules.exchange_price(state, Proposal(EXCHANGE, 0, 1, resource="wood", selling=selling))
    assert offer(engine, EXCHANGE, resource="wood", selling=selling).accepted
    stocks = [state.player_resources[k]["wood"] for k in (seller, buyer)]
    assert stocks == [5, 10] and (gold(engine, seller), gold(engine, buyer)) == (90 + price, 90 - price)
    assert "par tour" in offer(engine, EXCHANGE, resource="wood", selling=selling).text


def test_an_exchange_needs_room_and_gold(engine):
    state = engine.state
    set_status(state, 0, 1, Status.NEUTRAL)
    state.player_resources[0]["iron"] = state.player_resources[1]["iron"] = 15
    assert "Place" in offer(engine, EXCHANGE, resource="iron", selling=True).text
    state.player_resources[1].update(iron=0, gold=3)
    assert "Or insuffisant" in offer(engine, EXCHANGE, resource="iron", selling=True).text


# ---------- Cités-états ----------


def befriend(engine, kingdom_id, amount):
    engine.state.diplomacy.influence[kingdom_id, CITY_STATE] = amount


def test_gifts_buy_influence(engine):
    state = engine.state
    assert "Influence" in offer(engine, TRADE, receiver=CITY_STATE).text
    assert engine.diplomacy.give(0, CITY_STATE)
    assert gold(engine, 0) == 65 and rules.influence(state, 0, CITY_STATE) == gc.GIFT_INFLUENCE
    assert "Prochain don" in rules.gift_error(state, 0, CITY_STATE)
    assert offer(engine, TRADE, receiver=CITY_STATE).accepted
    engine.diplomacy.update()
    assert rules.influence(state, 0, CITY_STATE) == gc.GIFT_INFLUENCE + 1
    assert rules.gift_error(state, 0, 1) == "Seule une cité-état reçoit des dons"


def test_a_traitor_gets_half_the_influence(engine):
    engine.state.diplomacy.reputation[0] = gc.DIPLOMACY_DISTRUST
    engine.diplomacy.give(0, CITY_STATE)
    assert rules.influence(engine.state, 0, CITY_STATE) == gc.GIFT_INFLUENCE // 2


def test_a_protector_is_paid_until_neglect(engine):
    state = engine.state
    befriend(engine, 0, gc.INFLUENCE_PROTECTOR - 1)
    assert "insuffisante" in offer(engine, ALLIANCE, receiver=CITY_STATE).text
    befriend(engine, 0, gc.INFLUENCE_PROTECTOR)
    assert offer(engine, ALLIANCE, receiver=CITY_STATE).accepted
    assert rules.protector_of(state, CITY_STATE) == 0
    assert rules.income(state, 0) == gc.CITY_STATE_TRIBUTE
    for _ in range(gc.INFLUENCE_PROTECTOR - gc.INFLUENCE_KEEP):
        engine.diplomacy.update()
    assert rules.protector_of(state, CITY_STATE) == 0
    engine.diplomacy.update()
    assert rules.protector_of(state, CITY_STATE) is None and not are_hostile(state, 0, CITY_STATE)


def test_a_more_influential_kingdom_takes_the_protection_over(engine):
    state = engine.state
    set_status(state, 0, CITY_STATE, Status.ALLIANCE)
    set_status(state, 1, CITY_STATE, Status.NEUTRAL)
    befriend(engine, 0, 60)
    befriend(engine, 1, 69)
    assert not offer(engine, ALLIANCE, 1, CITY_STATE).accepted
    befriend(engine, 1, 70)
    assert offer(engine, ALLIANCE, 1, CITY_STATE).accepted
    assert rules.protector_of(state, CITY_STATE) == 1 and not are_allied(state, 0, CITY_STATE)


def test_attacking_a_city_state_has_consequences(engine):
    state = engine.state
    set_status(state, 1, CITY_STATE, Status.ALLIANCE)
    set_status(state, 0, 1, Status.NEUTRAL)
    befriend(engine, 0, 50)
    assert engine.diplomacy.declare_war(0, CITY_STATE)
    assert are_hostile(state, 0, 1) and are_hostile(state, 0, CITY_STATE)
    assert rules.influence(state, 0, CITY_STATE) == 0
    engine.capture_city(state.get_cities_by_owner(CITY_STATE)[0], 0)
    assert rules.reputation(state, 0) == -gc.REPUTATION_WAR - gc.REPUTATION_CITY_STATE
    assert rules.known_kingdoms(state, 0) == [1, 2]


def test_a_city_state_stays_out_of_its_protector_wars(engine):
    state = engine.state
    set_status(state, 1, CITY_STATE, Status.ALLIANCE)
    set_status(state, 0, 1, Status.NEUTRAL)
    assert engine.diplomacy.declare_war(0, 1)
    assert not are_hostile(state, 0, CITY_STATE)


def test_rescuing_a_city_state_is_rewarded(engine):
    state = engine.state
    center = state.get_cities_by_owner(CITY_STATE)[0].center_tile_id
    attacker = engine.spawn_unit(UnitType.SOLDIER, center - 2, 1)
    attacker.hp = 1
    engine.attack_unit(engine.spawn_unit(UnitType.SOLDIER, center - 1, 0), center - 2)
    assert rules.influence(state, 0, CITY_STATE) == gc.RESCUE_INFLUENCE


# ---------- Humains et sauvegarde ----------


@pytest.fixture
def duo(engine):
    """La même partie, où le royaume 1 est aussi tenu par un humain."""
    engine.state.get_kingdom(1).is_ai = False
    del engine._ai_controllers[1]
    return engine


def test_an_offer_waits_for_the_other_human(duo, tmp_path):
    state = duo.state
    assert offer(duo, PEACE, gold=10).accepted is None
    assert "attend" in offer(duo, PEACE).text
    assert are_hostile(state, 0, 1) and gold(duo, 0) == 90
    duo.end_turn()
    assert state.current_player == 1
    (received,) = duo.diplomacy.received(1)
    assert duo.diplomacy.answer(received, True) is None
    assert not are_hostile(state, 0, 1) and gold(duo, 0) == 80
    duo.end_turn()
    assert any("Paix" in text for text, _ in duo.diplomacy.pop_news(0))


def test_silence_is_a_refusal(duo):
    offer(duo, PEACE)
    duo.end_turn()
    duo.end_turn()
    assert duo.diplomacy.received(1) == []
    assert any("sans réponse" in text for text, _ in duo.diplomacy.pop_news(0))
    assert "réessayez" in offer(duo, PEACE).text


def test_an_offer_is_checked_again_when_accepted(duo):
    offer(duo, PEACE, gold=80)
    duo.state.player_resources[0]["gold"] = 5
    (received,) = duo.diplomacy.received(1)
    assert "80 or" in duo.diplomacy.answer(received, True)
    assert are_hostile(duo.state, 0, 1)


def test_diplomacy_survives_a_save(tmp_path):
    from core.game_state import GameState

    state = GameState(80, 60, 3, tile_area=35, log=False)
    state.add_kingdom(make_state(make_grid_map(2, 1), 1).get_kingdom(1))
    set_status(state, 0, 1, Status.ALLIANCE, 3, 13)
    state.diplomacy.influence[0, 1] = 12
    path = tmp_path / "partie.json"
    data = save_game(state, str(path))
    assert load_game(str(path)).diplomacy == state.diplomacy
    # Une sauvegarde antérieure à la diplomatie : tous en guerre
    import json

    del data["diplomacy"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert are_hostile(load_game(str(path)), 0, 1)
