"""Tests du contenu de l'écran de fin (ui/end_screen.py)."""
import pytest

from ai_helpers import make_grid_map, make_state
from ui.end_screen import end_summary
from world.kingdom import Kingdom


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


@pytest.mark.parametrize(
    "winner, kind, title, defeats, won",
    [
        (1, "domination", "Victoire : Joueur 2", "Défaite : Joueur 1", True),
        (2, "wealth", "Victoire : Barbares", "Défaite : Joueur 1, Joueur 2", False),
        (None, "elimination", "Défaite générale", "Défaite : Joueur 1, Joueur 2", False),
    ],
)
@pytest.mark.parametrize("current_player", [0, 1])
def test_summary_names_the_kingdoms_with_several_humans(
    winner, kind, title, defeats, won, current_player
):
    state = make_state(make_grid_map(2, 1))
    state.add_kingdom(Kingdom(1, "Joueur 2", (0, 0, 0)))
    state.add_kingdom(Kingdom(2, "Barbares", (0, 0, 0), is_ai=True))
    state.current_player = current_player
    state.winner, state.victory_type, state.victory_turn = winner, kind, 87
    summary = end_summary(state)
    assert (summary.title, summary.defeats, summary.won) == (title, defeats, won)
    assert "Votre" not in summary.reason
