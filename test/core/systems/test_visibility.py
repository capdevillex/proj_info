"""Tests unitaires pour core/systems/visibility.py"""
from unittest.mock import MagicMock
from core.systems.visibility import Visibility


class TestVisibilityUpdate:
    def test_update_calls_update_fow(self, mock_game_state):
        vis = Visibility(mock_game_state)
        mock_game_state.update_fow = MagicMock()
        vis.update(mock_game_state)
        mock_game_state.update_fow.assert_called_once()
