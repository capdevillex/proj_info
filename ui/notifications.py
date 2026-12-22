"""
Notifications : messages temporaires empilés, purement visuels (ils ne bloquent aucun clic).

Utilisation :
    notifications = Notifications(font)
    notifications.push("Forge découverte", "success")
    puis à chaque image : notifications.update(dt) et notifications.draw(screen, bounds)
"""

from dataclasses import dataclass

import pygame

from ui.frames import panel as draw_panel

from ui.palette import C_BLUE_ACC, C_GREEN, C_PANEL_BG2, C_RED, C_TEXT_BRIGHT

# Niveau -> (couleur, durée d'affichage en secondes)
LEVELS = {
    "info": (C_BLUE_ACC, 5.0),
    "success": (C_GREEN, 6.0),
    "danger": (C_RED, 8.0),
}
MAX_VISIBLE = 5  # au-delà, les plus anciennes disparaissent
FADE_TIME = 0.6  # secondes de fondu à la fin
_MAX_WIDTH = 440
_PADDING = 8
_STRIPE = 4  # largeur de la bande colorée de gauche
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

    def __init__(self, font):
        self._font = font
        self._items: list[_Notification] = []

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
        color = LEVELS[item.level][0]
        text_width = max_width - _STRIPE - 2 * _PADDING
        rows = [
            self._font.render(line, True, C_TEXT_BRIGHT)
            for line in wrap_text(item.text, text_width, lambda text: self._font.size(text)[0])
        ]
        width = max((row.get_width() for row in rows), default=0) + _STRIPE + 2 * _PADDING
        height = sum(row.get_height() for row in rows) + 2 * _PADDING
        surface = pygame.Surface((width, height))
        draw_panel(surface, surface.get_rect(), C_PANEL_BG2, color, color)
        y = _PADDING
        for row in rows:
            surface.blit(row, (_STRIPE + _PADDING, y))
            y += row.get_height()
        pygame.draw.rect(surface, color, (0, 0, _STRIPE, height))
        return surface
