"""La partie du tutoriel : toujours la même, sans danger, et toujours faisable."""

import random

import pytest

from core.persistence import load_game, save_game
from core.placement import hop_distances
from core.tutorial import stage
from core.tutorial.stage import PLAYER, Stage, armed_units, capital, marauder
from world.construction import Road
from world.unit import UnitType


def _summary(state):
    return (
        [(t.id, t.biome, len(t.constructions)) for t in state.map.tiles.values()],
        [(u.unit_type, u.owner, u.tile_id) for u in state.units],
        [(c.name, c.owner, c.center_tile_id, dict(c.stock)) for c in state.cities],
    )


def test_game_is_always_the_same():
    random.seed(1)
    first = _summary(stage.create_game().state)
    random.seed(2)
    assert _summary(stage.create_game().state) == first


def test_neighbours_sleep_and_nothing_happens_until_woken(engine):
    state = engine.state
    others = [u for u in _summary(state)[1] if u[1] != PLAYER]
    for _ in range(25):
        engine.end_turn()
    assert state.current_player == PLAYER and state.turn == 25
    assert [u for u in _summary(state)[1] if u[1] != PLAYER] == others
    assert not state.active_events
    assert not engine.game_over_pending
    stage.wake_up(engine)
    assert engine.events.rng is engine.state.rng
    for _ in range(12):
        engine.end_turn()
    assert [u for u in _summary(state)[1] if u[1] != PLAYER] != others  # ils jouent


def _known_sites(engine, steps):
    """Tuiles où le colon peut arriver en quelques tours et fonder."""
    start = engine.state.units[0].tile_id
    distances = hop_distances(engine.state.map, [start])
    return [t for t, d in distances.items() if d <= steps and engine.can_found_city(t)]


# Du site de départ jusqu'à trois tours de marche : un échantillon fixe des fondations possibles
@pytest.mark.parametrize("rank", range(0, 24, 2))
def test_every_need_is_met_wherever_the_city_stands(engine, rank):
    state = engine.state
    sites = _known_sites(engine, 3)
    colon = next(u for u in state.units if u.owner == PLAYER)
    site = sites[rank * len(sites) // 24]
    if site != colon.tile_id:
        engine.remove_unit(colon)
        colon = engine.spawn_unit(UnitType.COLON, site, PLAYER)
    assert engine.found_city(colon)
    director = Stage(engine)
    for need in Stage._PREPARE:
        assert director.prepare(need), need
    roads = stage.missing_roads(state)
    assert 0 < len(roads) <= stage._ROADS_LEFT
    for tile_id in roads:
        assert engine.build_construction(state.map.tiles[tile_id], "Route", PLAYER)
    assert not stage.missing_roads(state)


def test_preparing_twice_changes_nothing(engine):
    director = Stage(engine)
    for need in [*Stage._PREPARE] * 2:  # la route de la cousine entame ce qui a été offert avant
        director.prepare(need)
    before, gifts = _summary(engine.state), director.gifts
    engine.needs_ui_update = False
    for need in Stage._PREPARE:
        assert director.prepare(need)
    assert _summary(engine.state) == before and director.gifts == gifts
    assert not engine.needs_ui_update


def test_lost_colon_is_replaced(engine):
    colon = next(u for u in engine.state.units if u.owner == PLAYER)
    engine.remove_unit(colon)
    assert Stage(engine).prepare("colon")
    assert any(u.owner == PLAYER and u.unit_type is UnitType.COLON for u in engine.state.units)


def test_spent_resources_come_back(engine):
    director = Stage(engine)
    assert director.prepare("city")
    city = capital(engine.state)
    for resource in city.stock:
        city.stock[resource] = 0
    assert director.prepare("building")
    tile_id, cls = stage.suggested_building(engine.state)
    tile = engine.state.map.tiles[tile_id]
    assert engine.build_construction(tile, cls(tile).name, PLAYER)


def test_marauder_is_weak_visible_and_replaced(engine):
    director = Stage(engine)
    assert director.prepare("marauder")
    foe = marauder(engine.state)
    assert foe.hp < foe.BASE_HP / 2 and engine.state.visibility >> foe.tile_id & 1
    assert armed_units(engine.state)
    count = len(engine.state.units)
    director.prepare("marauder")
    assert len(engine.state.units) == count


def test_game_kept_after_the_tutorial_can_be_saved(engine, tmp_path):
    Stage(engine).prepare("link")
    stage.wake_up(engine)
    save_game(engine.state, str(tmp_path / "partie.json"))
    loaded = load_game(str(tmp_path / "partie.json"))
    assert _summary(loaded) == _summary(engine.state)
    assert Road.COST  # la route de la cousine a été bâtie comme une autre
