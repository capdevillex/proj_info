"""Tests des calculs d'emprise des sprites (sans pygame)."""
import pytest

from ui.sprites import integer_scale, shade, initials


@pytest.mark.parametrize("size, box, factor", [
    ((16, 16), 48, 3), ((12, 16), 47, 2), ((16, 12), 32, 2), ((20, 20), 8, 1),
])
def test_integer_scale(size, box, factor):
    assert integer_scale(size, box) == factor


@pytest.mark.parametrize("amount, expected", [
    (-1, (0, 0, 0)), (0, (25, 55, 155)), (0.5, (140, 155, 205)),
])
def test_shade(amount, expected):
    assert shade((25, 55, 155), amount) == expected


@pytest.mark.parametrize(
    "label, expected",
    [("ARTILLERY", "AR"), ("Hôtel de ville", "HD"), ("SIEGE_TOWER", "ST"), ("", "?")],
)
def test_initials(label, expected):
    assert initials(label) == expected
