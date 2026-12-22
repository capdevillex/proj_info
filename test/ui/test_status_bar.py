"""Tests du contenu de la barre de statut."""
import pytest

from helpers import MockGameState, make_linear_map
from ui.status_bar import fit_hints, status_hints, tile_segments
from ui.view_mode import ViewMode
from world.resources import Resource
from world.unit import Soldier


@pytest.fixture
def state():
    """Une seule tuile, occupée par un soldat ennemi, sous brouillard et terra incognita."""
    state = MockGameState(make_linear_map(1))
    state.use_ti = state.use_fow = True
    state.discovered = state.visibility = 0
    tile = state.map.tiles[0]
    tile.resource = Resource.GOLD2
    tile.units = [Soldier(0, owner=1)]
    return state


def _text(state):
    return " ".join(text for text, _ in tile_segments(state, state.map.tiles[0]))


def test_unknown_tile_reveals_nothing(state):
    assert _text(state) == "Terra incognita"


def test_fog_shows_terrain_but_not_units(state):
    state.discovered = 1
    text = _text(state)
    assert "Plaine" in text and "Or 2" in text and "hors de vue" in text
    assert "Soldat" not in text


def test_visible_tile_shows_units(state):
    state.discovered = state.visibility = 1
    text = _text(state)
    assert "Soldat (j2)" in text and "hors de vue" not in text


def test_hints_fit_in_the_available_width():
    hints = ["aaaa", "bbbb", "cccc"]
    assert fit_hints(hints, 13, len) == "aaaa  |  bbbb"
    assert fit_hints(hints, 12, len) == "aaaa"
    assert fit_hints(hints, 2, len) == ""


def test_hints_depend_on_the_mode():
    assert any("Artillerie" in h for h in status_hints(ViewMode.ADMIN, "Artillerie"))
    assert not any("Artillerie" in h for h in status_hints(ViewMode.PLAYER, "Artillerie"))
