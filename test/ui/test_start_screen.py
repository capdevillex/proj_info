"""Tests des réglages modifiés par l'écran de démarrage (ui/start_screen.py)."""
import pytest

from core.new_game import LIMITS, GameSettings
from ui.start_screen import erase_seed, kingdom_colors, step, type_seed


@pytest.mark.parametrize("name", LIMITS)
def test_counts_stay_within_their_limits(name):
    low, high = LIMITS[name]
    assert getattr(step(GameSettings(**{name: low}), name, -1), name) == low
    assert getattr(step(GameSettings(**{name: low}), name, 1), name) == low + 1
    assert getattr(step(GameSettings(**{name: high}), name, 1), name) == high


def test_seed_is_typed_digit_by_digit():
    settings = GameSettings()
    for digit in "0421234567":
        settings = type_seed(settings, digit)
    assert settings.seed == 421234  # zéro initial ignoré, six chiffres au plus


def test_erasing_the_last_digit_makes_the_seed_random_again():
    settings = erase_seed(GameSettings(seed=42))
    assert settings.seed == 4
    assert erase_seed(settings).seed is None
    assert erase_seed(GameSettings()).seed is None


def test_one_color_per_kingdom():
    settings = GameSettings(humans=2, ai_kingdoms=0)
    assert len(kingdom_colors(settings, "humans")) == 2
    assert kingdom_colors(settings, "ai_kingdoms") == []
