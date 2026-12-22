"""Tests du contenu de l'écran de fin (ui/end_screen.py)."""
import pytest

from ai_helpers import make_grid_map, make_state
from ui.end_screen import end_summary


@pytest.mark.parametrize(
    "winner, kind, title, label",
    [
        (0, "domination", "Victoire", "Domination"),
        (1, "wealth", "Défaite", "Richesse"),
        (1, "technology", "Défaite", "Technologie"),
        (None, "elimination", "Défaite", "Élimination"),
    ],
)
def test_summary(winner, kind, title, label):
    state = make_state(make_grid_map(2, 1), ai_kingdoms=1)
    state.winner, state.victory_type, state.victory_turn = winner, kind, 87
    summary = end_summary(state)
    assert (summary.title, summary.kind, summary.turn) == (title, label, "Tour 87")
    assert summary.won is (title == "Victoire")
    if winner is not None:
        assert state.get_kingdom(winner).name in summary.reason
