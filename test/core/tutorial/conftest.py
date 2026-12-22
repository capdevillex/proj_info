"""Partie du tutoriel, créée une fois puis copiée : sa carte prend une seconde à générer."""

import copy

import pytest

from core.tutorial.stage import create_game


@pytest.fixture(scope="session")
def _original():
    return create_game()


@pytest.fixture
def engine(_original):
    return copy.deepcopy(_original)
