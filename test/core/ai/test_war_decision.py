"""Les IA, parties neutres, doivent choisir de déclarer la guerre."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.ai.diplomat import Diplomat
from core.game_engine import GameEngine
from core.map_size import MapSize
from core.relations import Status, are_hostile
from core.systems import diplomacy as rules
from world.unit import UnitType

ME, OTHER = 1, 0
W = 24


@pytest.fixture
def engine():
    state = make_state(make_grid_map(W, 3), ai_kingdoms=1)
    state.diplomacy.default = Status.NEUTRAL
    for owner in range(2):
        add_city(state, owner, 2 + 6 * owner)
        state.diplomacy.met[owner] = {1 - owner}
    state.turn = 30
    return GameEngine(state)


def advise(engine, belligerence, mine, theirs):
    state = engine.state
    free = [t.id for t in state.map.tiles.values() if t.id >= W]
    for i in range(mine + theirs):
        engine.spawn_unit(UnitType.SOLDIER, free[i], ME if i < mine else OTHER)
    diplomat = Diplomat(ME, belligerence)
    cities = {2: OTHER}
    diplomat.observe(state, engine, [u for u in state.units if u.owner == OTHER], cities, {2: 6})
    return diplomat


@pytest.mark.parametrize("mine, theirs, war", [(8, 2, True), (5, 7, False)])
def test_war_follows_the_balance_of_power(engine, mine, theirs, war):
    advise(engine, 0.6, mine, theirs).plan()
    assert are_hostile(engine.state, ME, OTHER) is war


def test_a_peaceful_kingdom_stops_a_rival_close_to_winning(engine):
    state = engine.state
    diplomat = advise(engine, 0.2, 6, 6)
    diplomat.plan()
    assert not are_hostile(state, ME, OTHER)
    state.player_resources[OTHER]["gold"] = gc.VICTORY_RUMOR_SHARE * MapSize.of(state.map).wealth_goal
    assert rules.near_victory(state, OTHER) == "richesse"
    diplomat.plan()
    assert are_hostile(state, ME, OTHER)
