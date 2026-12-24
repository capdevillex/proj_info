"""Agressivité des IA : taille des armées."""
import pytest

from ai_helpers import make_grid_map, make_state
from config import GameConfig as gc
from core.ai.utility.military import Military
from core.ai.utility.world_view import WorldView
from core.map_size import MapSize


def test_warlike_kingdoms_may_raise_larger_armies(monkeypatch):
    monkeypatch.setattr(gc, "AI_ARMY_CAP_BELLIGERENCE", 0.5)
    view = WorldView(1)
    view.state = make_state(make_grid_map(4, 2), ai_kingdoms=1)
    large = MapSize.of(view.state.map) is MapSize.LARGE
    base = gc.AI_MAX_ARMY_LARGE if large else gc.AI_MAX_ARMY_MEDIUM
    peaceful, warlike = (Military(view, None, {"belligerence": b}).army_cap() for b in (0.0, 0.8))
    assert peaceful == base and warlike == pytest.approx(1.4 * base)
