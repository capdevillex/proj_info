"""
Polices de l'interface, livrées avec le jeu dans fonts/.

Ce sont des polices en pixels : chacune n'est nette qu'à la taille pour laquelle elle est
dessinée, où un point de la lettre vaut un pixel. Il n'y a donc que quatre tailles, choisies
par leur rôle, et les textes sont rendus sans lissage.
"""

from functools import lru_cache
from pathlib import Path

import pygame

_FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"

# Rôle -> (fichier, taille native)
TEXT, HEADING, TITLE, DISPLAY = "text", "heading", "title", "display"
_FACES = {
    TEXT: ("Jersey10-Regular.ttf", 19),
    HEADING: ("Jersey15-Regular.ttf", 27),
    TITLE: ("Jersey20-Regular.ttf", 34),
    DISPLAY: ("Jacquard24-Regular.ttf", 43),
}


@lru_cache(maxsize=None)
def font(role: str = TEXT):
    """Police d'un rôle, chargée une seule fois."""
    name, size = _FACES[role]
    return pygame.font.Font(str(_FONT_DIR / name), size)


@lru_cache(maxsize=1024)
def text_image(text: str, color: tuple, role: str = TEXT):
    """Image d'un texte, à ne pas modifier : elle est partagée entre les appels."""
    return font(role).render(text, False, color)


def text_width(text: str, role: str = TEXT) -> int:
    return font(role).size(text)[0]


def shorten(text: str, max_width: int, role: str = TEXT) -> str:
    """Texte raccourci par des points de suspension s'il dépasse `max_width`."""
    if text_width(text, role) <= max_width:
        return text
    while text and text_width(f"{text}…", role) > max_width:
        text = text[:-1].rstrip()
    return f"{text}…"


def draw_text(surface, text: str, color, role: str = TEXT, max_width=None, **anchor):
    """Écrit un texte placé par une ancre de Rect (« midleft=(x, y) »), et rend son emprise."""
    if max_width is not None:
        text = shorten(text, max_width, role)
    image = text_image(text, tuple(color), role)
    return surface.blit(image, image.get_rect(**anchor))
