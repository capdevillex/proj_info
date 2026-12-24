"""Agressivité des IA : guerres enlisées, proies faciles et taille des armées."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.diplomat import Diplomat
from core.ai.utility.military import Military
from core.ai.utility.world_view import WorldView
from core.game_engine import GameEngine
from core.history import CAPTURE
from core.map_size import MapSize
from core.relations import Status, are_hostile
from world.unit import UnitType

ME, ENEMY, WEAK = 1, 0, 2
W = 24


@pytest.fixture
def engine():
    """Trois royaumes voisins sur une bande de terre ; ME est en guerre contre ENEMY."""
    state = make_state(make_grid_map(W, 3), ai_kingdoms=2)
    state.diplomacy.default = Status.NEUTRAL
    for owner in (ENEMY, ME, WEAK):
        add_city(state, owner, 2 + 6 * owner)
        state.diplomacy.met[owner] = {ENEMY, ME, WEAK} - {owner}
    state.turn = 60
    relation = state.diplomacy.edit(ME, ENEMY)
    relation.status, relation.since = Status.WAR, 40
    return GameEngine(state)


def advise(engine, belligerence=0.8, mine=12, enemy=6, weak=1):
    state = engine.state
    free = iter(t.id for t in state.map.tiles.values() if t.id >= W)
    for owner, count in ((ME, mine), (ENEMY, enemy), (WEAK, weak)):
        for _ in range(count):
            engine.spawn_unit(UnitType.SOLDIER, next(free), owner)
    diplomat = Diplomat(ME, belligerence)
    cities = {c.center_tile_id: c.owner for c in state.cities if c.owner != ME}
    diplomat.observe(state, engine, [u for u in state.units if u.owner != ME], cities,
                     {center: abs(center - 8) for center in cities})
    return diplomat


def test_a_war_without_conquest_gets_stalled(engine, monkeypatch):
    monkeypatch.setattr(gc, "AI_STALEMATE_TURNS", 15)
    state = engine.state
    diplomat = advise(engine)
    assert diplomat._stalled(state, ENEMY)
    state.history.note(50, CAPTURE, ME, ENEMY, "Ville")
    assert not diplomat._stalled(state, ENEMY)
    state.turn = 65
    assert diplomat._stalled(state, ENEMY)


def test_a_stalled_war_invites_peace_and_frees_the_army(engine, monkeypatch):
    monkeypatch.setattr(gc, "AI_STALEMATE_TURNS", 0)
    monkeypatch.setattr(gc, "AI_OPPORTUNITY_RATIO", 0.0)
    state = engine.state
    diplomat = advise(engine, mine=6, enemy=6)
    before = diplomat.peace_will(state, ENEMY)[0]
    diplomat._choose_focus()
    diplomat._attack_focus()
    assert not are_hostile(state, ME, WEAK)
    monkeypatch.setattr(gc, "AI_STALEMATE_TURNS", 15)
    assert diplomat.peace_will(state, ENEMY)[0] > before
    diplomat._choose_focus()
    assert diplomat.focus == WEAK
    diplomat._attack_focus()
    assert are_hostile(state, ME, WEAK)


@pytest.mark.parametrize("belligerence, turn, weak, attacks", [
    (0.8, 60, 0, True),
    (0.2, 60, 0, False),  # un royaume pacifique ne cherche pas de second front
    (0.8, 20, 0, False),  # trop tôt
    (0.8, 60, 6, False),  # voisin capable de se défendre
])
def test_a_second_front_needs_an_easy_prey(engine, monkeypatch, belligerence, turn, weak, attacks):
    monkeypatch.setattr(gc, "AI_OPPORTUNITY_RATIO", 3.0)
    monkeypatch.setattr(gc, "AI_STALEMATE_TURNS", 0)  # la guerre en cours occupe l'armée
    engine.state.turn = turn
    diplomat = advise(engine, belligerence, weak=weak)
    diplomat._choose_focus()
    diplomat._attack_focus()
    assert are_hostile(engine.state, ME, WEAK) is attacks


def test_warlike_kingdoms_may_raise_larger_armies(engine, monkeypatch):
    monkeypatch.setattr(gc, "AI_ARMY_CAP_BELLIGERENCE", 0.5)
    view = WorldView(ME)
    view.state = engine.state
    large = MapSize.of(engine.state.map) is MapSize.LARGE
    base = gc.AI_MAX_ARMY_LARGE if large else gc.AI_MAX_ARMY_MEDIUM
    peaceful, warlike = (Military(view, None, {"belligerence": b}).army_cap() for b in (0.0, 0.8))
    assert peaceful == base and warlike == pytest.approx(1.4 * base)
