"""Tests des calculs d'emprise des sprites (sans pygame)."""
import pytest

from ui.sprites import fit_in_square, initials


@pytest.mark.parametrize("size", [(4110, 2665), (813, 1430), (1120, 434), (16, 16)])
def test_longest_side_fills_the_square_without_distortion(size):
    x, y, width, height = fit_in_square(*size, 256)
    assert max(width, height) == 256
    assert width / height == pytest.approx(size[0] / size[1], rel=0.01)


def test_sprite_is_centered():
    assert fit_in_square(200, 100, 100) == (0, 25, 100, 50)
    assert fit_in_square(100, 200, 100) == (25, 0, 50, 100)


def test_extreme_ratio_keeps_one_pixel():
    assert fit_in_square(5000, 1, 64)[3] == 1


@pytest.mark.parametrize(
    "label, expected",
    [("ARTILLERY", "AR"), ("Hôtel de ville", "HD"), ("SIEGE_TOWER", "ST"), ("", "?")],
)
def test_initials(label, expected):
    assert initials(label) == expected
