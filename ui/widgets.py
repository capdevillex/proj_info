"""Éléments communs de l'interface : surfaces de bouton, jauges, bannières et touches."""

import pygame

from ui.fonts import draw_text, text_width
from ui.frames import notched
from ui.glyphs import draw_glyph
from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
    SHADOW, mix,
)

EDGE = 3  # épaisseur visible d'un bouton au repos, qui disparaît quand il est pressé
_BRASS = (214, 158, 72)
_FACE = (84, 59, 47)
_FACE_HOVER = (112, 79, 58)
KEYCAP_H = 17


def button_face(surface, rect, hover: float = 0.0, pressed=False, active=False,
                primary=False, muted=False):
    """Dessine un bouton sans son contenu. Rend (zone du contenu, couleur de texte).

    Chaque état a sa forme, pas seulement sa couleur : en relief au repos, enfoncé quand il
    est pressé ou activé, plat quand il est indisponible.
    """
    if muted:
        notched(surface, mix(C_BORDER, C_TEXT_DIM, hover), rect, 1)
        pygame.draw.rect(surface, C_PANEL_BG, rect.inflate(-2, -2))
        return rect.inflate(-2, -2), C_TEXT_DIM
    notched(surface, SHADOW, rect, 1)
    face = rect.inflate(-2, -2)
    if active:
        pygame.draw.rect(surface, C_GOLD, face)
        face.inflate_ip(-4, -4)
        pygame.draw.rect(surface, mix(C_PANEL_BG, _FACE_HOVER, 0.5 * hover), face)
        return face, C_TEXT_BRIGHT
    low, high = (_BRASS, C_GOLD) if primary else (_FACE, _FACE_HOVER)
    color = mix(low, high, hover)
    if pressed:
        color = mix(color, SHADOW, 0.2)
        face.y += EDGE - 1
        face.height -= EDGE - 1
    else:
        pygame.draw.rect(surface, mix(color, SHADOW, 0.5), face)
        face.height -= EDGE
    pygame.draw.rect(surface, color, face)
    if not pressed:
        light = C_TEXT_BRIGHT if primary else mix(C_BORDER_LIT, C_GOLD, hover)
        pygame.draw.line(surface, mix(color, light, 0.7), face.topleft, (face.right - 1, face.y))
    if hover > 0.5 and not primary:
        pygame.draw.rect(surface, C_GOLD, face, 1)
    return face, SHADOW if primary else mix(C_TEXT, C_TEXT_BRIGHT, hover)


def small_button(surface, rect, name: str, hovered=False, muted=False) -> None:
    """Petit bouton carré réduit à un pictogramme."""
    pressed = hovered and pygame.mouse.get_pressed()[0]
    face, color = button_face(surface, rect, float(hovered), pressed, muted=muted)
    draw_glyph(surface, name, C_BORDER_LIT if muted else color, center=face.center)


def gauge(surface, rect, ratio: float, color) -> None:
    """Jauge en creux, repérée au quart, à la moitié et aux trois quarts."""
    pygame.draw.rect(surface, SHADOW, rect)
    inner = rect.inflate(-2, -2)
    ratio = max(0.0, min(1.0, ratio))
    filled = inner.copy()
    filled.width = max(1, int(inner.width * ratio)) if ratio else 0
    if filled.width:
        pygame.draw.rect(surface, color, filled)
        pygame.draw.line(surface, mix(color, (255, 255, 255), 0.4),
                         filled.topleft, (filled.right - 1, filled.y))
    for quarter in (1, 2, 3):
        x = inner.x + inner.width * quarter // 4
        tick = mix(color, SHADOW, 0.45) if x < filled.right else C_PANEL_BG2
        pygame.draw.line(surface, tick, (x, inner.y), (x, inner.bottom - 1))


def banner(surface, rect, color) -> pygame.Rect:
    """Bannière à la couleur d'un royaume, pendue à une hampe. Rend la zone où écrire."""
    dark, tail = mix(color, SHADOW, 0.35), 6
    cloth = pygame.Rect(rect.x + 4, rect.y + 3, rect.width - 8, rect.height - 3)
    for box, tint in ((cloth, SHADOW), (cloth.inflate(-4, 0).move(0, -2), color)):
        left, right, bottom = box.left, box.right - 1, box.bottom - 1
        pygame.draw.polygon(surface, tint, [
            box.topleft, (right, box.y), (right, bottom), (right - 3 * tail, bottom - tail),
            (left + 3 * tail, bottom - tail), (left, bottom),
        ])
    pygame.draw.rect(surface, dark, (cloth.x + 2, cloth.y, cloth.width - 4, 3))
    for x in (cloth.x + 5, cloth.right - 7):
        pygame.draw.line(surface, dark, (x, cloth.y), (x, cloth.bottom - 9), 2)
    rod = pygame.Rect(rect.x, rect.y, rect.width, 5)
    notched(surface, SHADOW, rod, 1)
    pygame.draw.rect(surface, C_GOLD, rod.inflate(-2, -2))
    pygame.draw.line(surface, C_BORDER_LIT, (rod.x + 1, rod.y + 3), (rod.right - 2, rod.y + 3))
    return pygame.Rect(cloth.x + 12, cloth.y + 3, cloth.width - 24, cloth.height - tail - 4)


def pennant(surface, rect, color) -> None:
    """Pastille d'un royaume : un petit carré d'étoffe ourlé."""
    notched(surface, SHADOW, rect, 1)
    inner = rect.inflate(-2, -2)
    pygame.draw.rect(surface, color, inner)
    pygame.draw.rect(surface, mix(color, (255, 255, 255), 0.35), (*inner.topleft, inner.width, 2))
    pygame.draw.rect(surface, mix(color, SHADOW, 0.35),
                     (inner.x, inner.bottom - 2, inner.width, 2))


def heading(surface, text: str, x: int, y: int, right: int, color=C_GOLD) -> None:
    """Intitulé d'une rubrique, centré sur `y` et prolongé par un filet jusqu'à `right`."""
    label = draw_text(surface, text, color, midleft=(x, y))
    if label.right + 8 < right:
        pygame.draw.line(surface, SHADOW, (label.right + 8, y + 1), (right - 1, y + 1))
        pygame.draw.line(surface, C_BORDER, (label.right + 8, y + 2), (right - 1, y + 2))


def keycap_width(key: str) -> int:
    return text_width(key) + 10


def keycap(surface, key: str, **anchor) -> pygame.Rect:
    """Touche de clavier ou bouton de souris d'un raccourci."""
    rect = pygame.Rect(0, 0, keycap_width(key), KEYCAP_H)
    for name, position in anchor.items():
        setattr(rect, name, position)
    notched(surface, SHADOW, rect, 1)
    face = rect.inflate(-2, -2)
    pygame.draw.rect(surface, C_BORDER, face)
    pygame.draw.rect(surface, _FACE, (face.x, face.y, face.width, face.height - 2))
    draw_text(surface, key, C_TEXT_BRIGHT, center=(rect.centerx, rect.centery - 1))
    return rect
