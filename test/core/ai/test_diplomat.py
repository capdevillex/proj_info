"""Décisions diplomatiques des IA : réponses motivées et initiatives selon leur caractère."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.diplomat import ADVANCED, BASIC, CityStateDiplomat, Diplomat, exchange_refusal
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.relations import Proposal, Status, are_hostile
from core.systems import diplomacy as rules
from core.systems.diplomacy import ALLIANCE, EXCHANGE, PEACE, TRADE
from world.construction import Fort
from world.unit import UnitType

ME, OTHER, THIRD, CITY_STATE = 1, 0, 2, 3
W = 24


@pytest.fixture(autouse=True)
def shared_random():
    """Rend le hasard global comme il était : d'autres tests, sans graine, en dépendent."""
    before = random.getstate()
    yield
    random.setstate(before)


@pytest.fixture
def engine():
    """Royaumes 0 à 2, tous IA, et une cité-état, sur une bande de terre."""
    state = make_state(make_grid_map(W, 3), ai_kingdoms=3)
    state.get_kingdom(0).is_ai = True
    state.get_kingdom(CITY_STATE).is_city_state = True
    for owner in range(4):
        add_city(state, owner, 2 + 6 * owner)
        state.player_resources[owner]["gold"] = 95
        state.diplomacy.met[owner] = set(range(4)) - {owner}
    state.turn = 30
    for owner in range(3):
        state.diplomacy.edit(owner, CITY_STATE).status = Status.NEUTRAL
    return GameEngine(state)


def advise(engine, belligerence, *initiatives, kingdom_id=ME):
    """Conseiller qui connaît toutes les villes et voit toutes les unités."""
    state = engine.state
    diplomat = Diplomat(kingdom_id, belligerence, *initiatives)
    engine.register_ai(_Player(kingdom_id, diplomat))
    cities = {c.center_tile_id: c.owner for c in state.cities if c.owner != kingdom_id}
    home = 2 + 6 * kingdom_id
    diplomat.observe(
        state, engine, [u for u in state.units if u.owner != kingdom_id], cities,
        {center: abs(center - home) for center in cities},
    )
    return diplomat


def _Player(kingdom_id, diplomat):
    from core.ai.basic_ai import BasicAI

    ai = BasicAI(kingdom_id, {})
    ai.diplomat = diplomat
    return ai


def raise_army(engine, owner, count):
    free = [t.id for t in engine.state.map.tiles.values() if t.id >= W and not t.units]
    for tile_id in free[:count]:
        engine.spawn_unit(UnitType.SOLDIER, tile_id, owner)


def ask(diplomat, kind, sender=OTHER, **details):
    return diplomat.answer(diplomat.state, Proposal(kind, sender, ME, **details))


def test_builders_accept_peace_and_warriors_want_more(engine):
    assert ask(advise(engine, 0.2), PEACE) is None
    raise_army(engine, ME, 8)
    warrior = advise(engine, 0.8)
    assert "armée surpasse" in ask(warrior, PEACE)
    assert ask(warrior, PEACE, gold=200) is None


def test_a_cornered_warrior_accepts_peace(engine):
    raise_army(engine, OTHER, 12)
    assert ask(advise(engine, 0.8), PEACE) is None


def test_traitors_are_not_trusted(engine):
    engine.state.diplomacy.reputation[OTHER] = gc.DIPLOMACY_DISTRUST
    diplomat = advise(engine, 0.2)
    assert "trahi" in ask(diplomat, TRADE) and "trahi" in ask(diplomat, ALLIANCE)
    assert ask(diplomat, PEACE) is None  # une guerre peut toujours finir


def test_an_alliance_needs_a_common_enemy(engine):
    state = engine.state
    state.diplomacy.edit(ME, OTHER).status = Status.NEUTRAL
    diplomat = advise(engine, 0.2)
    assert ask(diplomat, ALLIANCE) is None
    state.diplomacy.edit(OTHER, THIRD).status = Status.NEUTRAL
    assert "ennemi commun" in ask(diplomat, ALLIANCE)


def test_the_prey_gets_no_agreement(engine):
    state = engine.state
    state.diplomacy.edit(ME, OTHER).status = Status.NEUTRAL
    raise_army(engine, ME, 3)
    raise_army(engine, THIRD, 6)
    diplomat = advise(engine, 0.8)
    diplomat._choose_focus()
    assert diplomat.focus == OTHER and "convoitons" in ask(diplomat, TRADE)


def test_a_conqueror_fights_one_war_at_a_time(engine, monkeypatch):
    monkeypatch.setattr(gc, "AI_STALEMATE_TURNS", 0)  # les guerres d'ouverture du test datent du tour 0
    state = engine.state
    raise_army(engine, ME, 6)
    raise_army(engine, THIRD, 4)
    advise(engine, 0.2, kingdom_id=THIRD)
    conqueror = advise(engine, 0.8)
    conqueror.plan()
    assert conqueror.focus == OTHER
    assert are_hostile(state, ME, OTHER)
    # En paix avec tous, il attend la fin de la trêve puis attaque sa proie
    for other in (OTHER, THIRD):
        relation = state.diplomacy.edit(ME, other)
        relation.status, relation.truce_until = Status.TRUCE, state.turn + 1
    state.diplomacy.edit(ME, CITY_STATE).truce_until = 1000
    conqueror.plan()
    assert not are_hostile(state, ME, OTHER)
    state.turn += 1
    conqueror.plan()
    assert are_hostile(state, ME, OTHER) and not are_hostile(state, ME, THIRD)


@pytest.mark.parametrize("belligerence, attacks", [(0.8, True), (0.2, False)])
def test_only_warriors_attack_city_states(engine, belligerence, attacks):
    raise_army(engine, ME, 8)
    diplomat = advise(engine, belligerence)
    diplomat._treat_city_state(CITY_STATE)
    assert are_hostile(engine.state, ME, CITY_STATE) == attacks


def test_builders_court_city_states_until_they_protect_them(engine):
    state = engine.state
    engine.register_ai(_Player(CITY_STATE, CityStateDiplomat(CITY_STATE)))
    diplomat = advise(engine, 0.2)
    for _ in range(12):
        state.player_resources[ME]["gold"] = 100
        diplomat._treat_city_state(CITY_STATE)
        engine.diplomacy.update()
        state.turn += 1
    assert rules.protector_of(state, CITY_STATE) == ME
    assert state.diplomacy.relation(ME, CITY_STATE).trade


@pytest.mark.parametrize("initiatives", [BASIC, ADVANCED])
def test_simpler_ais_do_not_court(engine, initiatives):
    advise(engine, 0.2, initiatives)._treat_city_state(CITY_STATE)
    assert engine.state.diplomacy.influence == {}


def test_humans_are_not_harassed(engine):
    state = engine.state
    state.get_kingdom(OTHER).is_ai = False
    diplomat = advise(engine, 0.2)
    sent = []
    for _ in range(60):
        diplomat.plan()
        sent += [state.turn] * len(engine.diplomacy.received(OTHER))
        engine.diplomacy.close_turn(OTHER)
        state.turn += 1
    assert 2 <= len(sent) <= 3


def test_exchanges_follow_the_stock(engine):
    stock = engine.state.player_resources[ME]
    buying = Proposal(EXCHANGE, OTHER, ME, resource="wood")
    selling = Proposal(EXCHANGE, OTHER, ME, resource="wood", selling=True)
    stock["wood"] = 12
    assert "besoin" in exchange_refusal(engine.state, ME, buying)
    assert "regorgent" in exchange_refusal(engine.state, ME, selling)
    stock["wood"] = 18
    assert exchange_refusal(engine.state, ME, buying) is None
    stock["wood"] = 5
    assert exchange_refusal(engine.state, ME, selling) is None


@pytest.mark.parametrize("strategy", ["basic", "advanced", "utility"])
def test_every_ai_leaves_a_kingdom_in_peace_alone(strategy):
    state = make_state(make_grid_map(12, 6), ai_kingdoms=1, strategy=strategy, aggression=1.0, belligerence=0.0)
    engine = GameEngine(state)
    add_city(state, 0, 30)
    add_city(state, 1, 34)
    guest = engine.spawn_unit(UnitType.SOLDIER, 33, 0)
    engine.spawn_unit(UnitType.ARCHER, 22, 1)
    engine.spawn_unit(UnitType.SOLDIER, 34, 1)
    relation = state.diplomacy.edit(0, 1)
    relation.status, relation.truce_until = Status.TRUCE, 100
    register_controllers(engine, random.Random(0))
    for _ in range(4):
        engine.end_turn()
    assert guest in state.units and guest.hp == guest.BASE_HP
    assert [c.owner for c in state.cities] == [0, 1]


@pytest.mark.parametrize("strategy", ["basic", "advanced", "utility"])
def test_zones_are_forgotten_as_soon_as_peace_is_signed(strategy):
    """La paix signée en début de tour vaut pour les déplacements du même tour."""
    state = make_state(make_grid_map(12, 5), ai_kingdoms=1, strategy=strategy, aggression=0.0, belligerence=0.0)
    engine = GameEngine(state)
    add_city(state, 0, 27)
    add_city(state, 1, 26)
    fort = state.map.tiles[27]
    fort.constructions.append(Fort(fort))
    engine.spawn_unit(UnitType.SOLDIER, 27, 0)
    engine.spawn_unit(UnitType.CAVALRY, 26, 1)
    register_controllers(engine, random.Random(0))
    ai = engine.controller_of(1)

    def make_peace():
        assert are_hostile(state, 0, 1)
        state.diplomacy.edit(0, 1).status = Status.NEUTRAL

    if strategy != "utility":
        ai.diplomat = ai.make_diplomat()
    ai.diplomat.plan = make_peace
    ai.play_turn(state, engine)
    zone = ai.view.zone if strategy == "utility" else ai.control_zone()
    assert not zone.tiles_held_by_units() and not zone.tiles_held_by_forts()
    rings = ai.view.fort_rings if strategy == "utility" else ai.fort_rings
    assert rings(UnitType.SOLDIER) == {}
    if strategy == "advanced":
        assert ai.tactics._enemies == []


def test_a_new_game_starts_neutral_for_everyone():
    engine = GameEngine(make_state(make_grid_map(30, 30), ai_kingdoms=1))
    engine.state.diplomacy.default = Status.NEUTRAL  # comme dans une partie neuve
    engine.spawn_unit(UnitType.SOLDIER, 0, 0)
    created = [k.kingdom_id for k in engine.setup_city_states(2)]
    assert len(created) == 2
    for city_state in created:
        others = [k.kingdom_id for k in engine.state.kingdoms if k.kingdom_id != city_state]
        assert not any(are_hostile(engine.state, city_state, k) for k in others)
    assert not are_hostile(engine.state, 0, 1)
