"""Lisibilité de l'interface : contrastes, et polices livrées avec le jeu."""
from pathlib import Path

import pytest

from config import GameConfig as gc
from ui import fonts, palette

_ROOT = Path(__file__).resolve().parents[2]
_MIN_CONTRAST = 4.5  # seuil AA des WCAG pour un texte courant


@pytest.mark.parametrize("color", palette.INKS)
def test_texts_are_readable_on_wood_and_parchment(color):
    for wood in (palette.C_PANEL_BG, palette.C_PANEL_BG2):
        assert palette.contrast(color, wood) >= _MIN_CONTRAST
    assert palette.contrast(palette.ink(color), palette.PARCHMENT) >= _MIN_CONTRAST


@pytest.mark.parametrize("identity", [
    *gc.HUMAN_KINGDOMS, *gc.AI_KINGDOMS, *gc.CITY_STATE_IDENTITIES,
], ids=lambda identity: identity[0])
def test_banner_text_is_readable_on_every_kingdom_color(identity):
    color = identity[1]
    assert palette.contrast(palette.text_on(color), color) >= _MIN_CONTRAST


def test_interface_fonts_are_in_the_repository():
    for name, _ in fonts._FACES.values():
        assert (_ROOT / "fonts" / name).is_file()
        assert (_ROOT / "fonts" / f"OFL-{name.split('2')[0].split('1')[0]}.txt").is_file()
    for source in (_ROOT / "ui").glob("*.py"):
        assert 'SysFont("' not in source.read_text(encoding="utf-8"), source.name


def test_long_texts_are_shortened(monkeypatch):
    monkeypatch.setattr(fonts, "text_width", lambda text, role=fonts.TEXT: len(text))
    assert fonts.shorten("Volucité", 8) == "Volucité"
    assert fonts.shorten("Cap-de-ville", 8) == "Cap-de-…"
    assert fonts.shorten("Cap-de-ville", 0) == "…"
