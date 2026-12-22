"""
Notifications : messages temporaires empilés, purement visuels (ils ne bloquent aucun clic).

Utilisation :
    notifications = Notifications()
    notifications.push("Forge découverte", "success")
    puis à chaque image : notifications.update(dt) et notifications.draw(screen, bounds)
"""

from dataclasses import dataclass

import pygame

from ui.fonts import text_image, text_width
from ui.frames import parchment
from ui.glyphs import draw_glyph
from ui.palette import C_BLUE_ACC, C_GREEN, C_RED, C_TEXT, PARCHMENT, ink

# Niveau -> (couleur, durée d'affichage en secondes, pictogramme)
LEVELS = {
    "info": (C_BLUE_ACC, 5.0, "info"),
    "success": (C_GREEN, 6.0, "check"),
    "danger": (C_RED, 8.0, "danger"),
}
MAX_VISIBLE = 5  # au-delà, les plus anciennes disparaissent
FADE_TIME = 0.6  # secondes de fondu à la fin
_MAX_WIDTH = 440
_PADDING = 11
_STRIPE = 28  # largeur de la bande colorée de gauche, avec son pictogramme
_GAP = 6  # espace entre deux messages


def wrap_text(text: str, max_width: int, measure) -> list[str]:
    """Coupe un texte entre les mots pour que chaque ligne tienne dans `max_width`.

    `measure` donne la largeur en pixels d'un texte. Un mot trop long reste entier.
    """
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}" if line else word
        if line and measure(candidate) > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    return lines + [line] if line else lines


@dataclass
class _Notification:
    """Un message affiché et le temps qu'il lui reste."""

    text: str
    level: str
    remaining: float
    surface: object = None  # rendu mis en cache
    width: int = 0  # largeur disponible lors de ce rendu


class Notifications:
    """File de messages temporaires, du plus ancien (en haut) au plus récent."""

    def __init__(self):
        self._items: list[_Notification] = []
        self.on_push = None  # appelée avec le niveau de chaque nouveau message

    @property
    def messages(self) -> list[tuple[str, str]]:
        """Messages affichés, sous forme (texte, niveau)."""
        return [(item.text, item.level) for item in self._items]

    def push(self, text: str, level: str = "info") -> None:
        """Ajoute un message. Niveaux : « info », « success » ou « danger »."""
        if level not in LEVELS:
            raise ValueError(f"Niveau de notification inconnu : {level}")
        self._items.append(_Notification(text, level, LEVELS[level][1]))
        del self._items[:-MAX_VISIBLE]
        if self.on_push is not None:
            self.on_push(level)

    def clear(self) -> None:
        """Retire tous les messages (changement de partie)."""
        self._items.clear()

    def update(self, dt: float) -> None:
        """Fait vieillir les messages de `dt` secondes et retire ceux qui ont expiré."""
        for item in self._items:
            item.remaining -= dt
        self._items = [item for item in self._items if item.remaining > 0]

    def draw(self, screen, bounds) -> None:
        """Empile les messages en haut de `bounds` (gauche, haut, droite, bas), centrés."""
        left, y, right, bottom = bounds
        width = min(_MAX_WIDTH, right - left)
        for item in self._items:
            if item.surface is None or item.width != width:
                item.surface = self._build(item, width)
                item.width = width
            surface = item.surface
            if y + surface.get_height() > bottom:
                break
            surface.set_alpha(int(255 * min(1.0, item.remaining / FADE_TIME)))
            screen.blit(surface, (left + (right - left - surface.get_width()) // 2, y))
            y += surface.get_height() + _GAP

    def _build(self, item: _Notification, max_width: int):
        """Construit l'image d'un message, renvoyé à la ligne si besoin."""
        color, _, symbol = LEVELS[item.level]
        text_width_max = max_width - _STRIPE - 2 * _PADDING
        rows = [
            text_image(line, ink(C_TEXT))
            for line in wrap_text(item.text, text_width_max, text_width)
        ]
        width = max((row.get_width() for row in rows), default=0) + _STRIPE + 2 * _PADDING
        height = max(34, sum(row.get_height() for row in rows) + 14)
        surface = parchment((width, height))
        stripe = pygame.Rect(4, 4, _STRIPE, height - 8)
        pygame.draw.rect(surface, ink(color), stripe)
        draw_glyph(surface, symbol, PARCHMENT, center=stripe.center)
        y = (height - sum(row.get_height() for row in rows)) // 2
        for row in rows:
            surface.blit(row, (_STRIPE + _PADDING + 2, y))
            y += row.get_height()
        return surface
