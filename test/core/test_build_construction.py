"""Tests des règles de construction appliquées par GameEngine.build_construction."""
import pytest

from core.game_engine import GameEngine
from helpers import MockGameState, make_linear_map
from world.biome import Biome
from world.city import City

RICH = {"food": 100, "wood": 100, "stone": 100, "iron": 100, "gold": 100}


@pytest.fixture
def engine():
    """Tuile 0 : ville du joueur 0 ; tuile 1 : libre ; tuile 2 : ville du joueur 1."""
    state = MockGameState(make_linear_map(3))
    state.update_fow = lambda: None
    state.player_resources = {0: dict(RICH), 1: dict(RICH)}
    state.cities = [City("A", 0, 0, state), City("B", 1, 2, state)]
    return GameEngine(state)


def build(engine, tile_id, name, player=0):
    return engine.build_construction(engine.state.map.tiles[tile_id], name, player)


def test_building_in_own_territory_is_paid(engine):
    assert build(engine, 0, "Ferme")
    assert engine.state.player_resources[0]["wood"] == 95
    assert [c.name for c in engine.state.map.tiles[0].constructions] == ["Ferme"]


@pytest.mark.parametrize("name", ["Université", "Fort"])
def test_new_buildings(engine, name):
    assert build(engine, 0, name)


def test_road_allowed_outside_territory(engine):
    assert build(engine, 1, "Route")


@pytest.mark.parametrize("tile_id, name", [
    (1, "Ferme"),  # hors territoire
    (0, "Scierie"),  # pas de forêt
    (2, "Ferme"),  # territoire adverse
    (2, "Route"),
    (0, "Inconnu"),
])
def test_forbidden(engine, tile_id, name):
    assert not build(engine, tile_id, name)
    assert engine.state.player_resources[0] == RICH
    assert engine.state.map.tiles[tile_id].constructions == []


def test_road_forbidden_on_water(engine):
    engine.state.map.tiles[1].biome = Biome.WATER
    assert not build(engine, 1, "Route")


def test_insufficient_resources(engine):
    engine.state.player_resources[0]["wood"] = 0
    assert not build(engine, 0, "Ferme")
