"""Tests des règles de fondation d'une ville."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.placement import forbidden_city_sites, hops_by_land
from world.unit import UnitType

SPACING = gc.CITY_MIN_SPACING
SIZE = 3 * SPACING


@pytest.fixture
def engine():
    """Bande de terre terminée par une tuile d'eau."""
    return GameEngine(make_state(make_grid_map(SIZE, 1, water={SIZE - 1}), ai_kingdoms=1))


@pytest.mark.parametrize("owner", [0, 1])
def test_minimum_spacing_applies_to_every_kingdom(engine, owner):
    add_city(engine.state, owner, 0)
    assert [t for t in range(SIZE) if engine.can_found_city(t)] == list(range(SPACING, SIZE - 1))


@pytest.mark.parametrize("owner", [0, 1])
def test_a_territory_is_not_free(engine, owner):
    """Sans quoi les deux villes récolteraient la même tuile."""
    add_city(engine.state, owner, 0, tiles=[SPACING, SPACING + 1])
    assert not engine.can_found_city(SPACING + 1)
    assert engine.can_found_city(SPACING + 2)


def test_refused_foundation_keeps_the_colon(engine):
    add_city(engine.state, 1, 0)
    colon = engine.spawn_unit(UnitType.COLON, SPACING - 1, owner=0)
    assert not engine.found_city(colon)
    assert colon in engine.state.units
    assert len(engine.state.cities) == 1


def test_errors_explain_the_refusal(engine):
    add_city(engine.state, 0, 0, tiles=[1])
    errors = [engine.found_city_error(t) for t in (-1, SIZE - 1, 1, 2, SPACING)]
    assert errors[-1] is None
    assert all(errors[:-1]) and len(set(errors)) == len(errors)


def test_water_separates_two_cities():
    """Deux rives proches à vol d'oiseau peuvent avoir chacune leur ville."""
    engine = GameEngine(make_state(make_grid_map(SIZE, 1, water={2}), ai_kingdoms=1))
    add_city(engine.state, 0, 0)
    assert not engine.can_found_city(1)
    assert engine.can_found_city(3)


def test_distance_follows_the_shore():
    """Autour d'une baie, c'est le chemin par la terre qui compte."""
    width = 7
    bay = {3, width + 3}  # deux rangées ouvertes en leur milieu, fermées par la troisième
    engine = GameEngine(make_state(make_grid_map(width, 3, water=bay), ai_kingdoms=1))
    add_city(engine.state, 0, 2)
    by_land = hops_by_land(engine.state.map, [2])
    assert engine.state.map.dist(2, 4) < by_land[4]
    assert engine.can_found_city(4) == (by_land[4] >= SPACING)


def test_forbidden_sites_match_the_refusals():
    """Les hachures de l'interface et le refus du moteur suivent la même règle."""
    water = {5, 20, 33, 34, 47, 60, 61, 62}
    engine = GameEngine(make_state(make_grid_map(15, 9, water=water), ai_kingdoms=2))
    add_city(engine.state, 0, 0, tiles=[1, 15])
    add_city(engine.state, 1, 23, tiles=[24, 25, 26, 27, 28, 29])
    add_city(engine.state, 2, 121)
    tiles = engine.state.map.tiles
    refused = {t for t in tiles if not tiles[t].is_water() and engine.found_city_error(t)}
    for owner in range(3):
        own, foreign = forbidden_city_sites(engine.state.map, engine.state.cities, owner)
        assert own and foreign and not own & foreign
        assert own | foreign == refused


def test_a_foreign_city_prevails_on_a_shared_site(engine):
    add_city(engine.state, 0, 0)
    add_city(engine.state, 1, SPACING + 1)
    own, foreign = forbidden_city_sites(engine.state.map, engine.state.cities, 0)
    assert own == {0, 1}
    assert foreign == set(range(2, 2 * SPACING + 1))


def test_an_unknown_city_is_not_betrayed(engine):
    """Centre inconnu : seules les tuiles connues de son territoire, déjà visibles, comptent."""
    add_city(engine.state, 1, 6, tiles=[5])
    map_, cities = engine.state.map, engine.state.cities
    assert forbidden_city_sites(map_, cities, 0, {0, 1, 2, 3, 4}.__contains__) == (set(), set())
    assert forbidden_city_sites(map_, cities, 0, {3, 4, 5}.__contains__) == (set(), {5})
    assert forbidden_city_sites(map_, cities, 0, {3, 4, 5, 6}.__contains__) == (set(), {3, 4, 5, 6})
