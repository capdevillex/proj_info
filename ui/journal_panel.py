"""
Journal de tour : les annonces passées du joueur courant, les plus récentes en haut (touche J).

Cliquer une ligne qui a un lieu y centre la carte. Comme les autres grands panneaux, il ne
modifie pas la partie et bloque la carte tant qu'il est ouvert.
"""

import pygame

from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel_image
from ui.glyphs import draw_glyph
from ui.journal_content import entry_text
from ui.notifications import LEVELS, wrap_text
from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
)
from ui.widgets import button_face, small_button

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (640, 560)
_PAD = 14
_HEAD_H = 42
_CLOSE = 24
_LINE_H = 18
_ROW_PAD = 6
_GAP = 4  # entre deux lignes du journal
_TURN_W = 62
_ICON_W = 22
_WHEEL_STEP = 48


class JournalPanel:
    """Liste défilante posée sur la carte."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._bounds = None
        self._offset = 0
        self._height = 0  # hauteur de toute la liste
        self._rows = []  # (emprise à l'écran, entrée), telles que dessinées

    def toggle(self) -> None:
        """Ouvre le journal sur ses nouvelles les plus récentes, ou le ferme."""
        self.visible = not self.visible
        self._offset = 0
        self._rows = []

    def close(self) -> None:
        self.visible = False

    def set_bounds(self, bounds) -> None:
        """Centre le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds != self._bounds:
            self._bounds = bounds
            left, top, right, bottom = bounds
            self.rect = pygame.Rect(0, 0, min(_MAX_SIZE[0], right - left - 2 * _MARGIN),
                                    min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN))
            self.rect.center = (left + right) // 2, (top + bottom) // 2

    def contains(self, pos) -> bool:
        return self.visible and self.rect.collidepoint(pos)

    def close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - _CLOSE - _PAD, self.rect.y + 10, _CLOSE, _CLOSE)

    def _view(self) -> pygame.Rect:
        """Zone de la liste, sous le titre."""
        return pygame.Rect(self.rect.x + _PAD, self.rect.y + _HEAD_H,
                           self.rect.width - 2 * _PAD, self.rect.height - _HEAD_H - _PAD)

    def scroll(self, notches: float) -> None:
        limit = max(0, self._height - self._view().height)
        self._offset = max(0, min(limit, self._offset - round(notches * _WHEEL_STEP)))

    def click(self, pos):
        """Tuile où centrer la carte, ou None ; la croix ferme le panneau."""
        if self.close_rect().collidepoint(pos):
            self.close()
            return None
        if not self._view().collidepoint(pos):
            return None
        return next((e.tile_id for rect, e in self._rows if rect.collidepoint(pos)), None)

    def draw(self, screen, entries, mouse_pos) -> None:
        """Dessine les entrées du joueur courant, de la plus ancienne à la plus récente."""
        if not self.visible:
            return
        screen.blit(panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD), self.rect)
        draw_text(screen, "Journal", C_TEXT_BRIGHT, HEADING,
                  midleft=(self.rect.x + _PAD, self.rect.y + 22))
        close = self.close_rect()
        small_button(screen, close, "cross", close.collidepoint(mouse_pos))
        view = self._view()
        self._rows = []
        if not entries:
            draw_text(screen, "Rien à signaler pour l'instant.", C_TEXT_DIM,
                      midleft=(view.x, view.y + 14))
            return
        width = view.width - _TURN_W - _ICON_W - 2 * _ROW_PAD
        clip = screen.get_clip()
        screen.set_clip(view)
        y = view.y - self._offset
        for entry in reversed(entries):
            lines = wrap_text(entry_text(entry), width, text_width)
            rect = pygame.Rect(view.x, y, view.width, len(lines) * _LINE_H + 2 * _ROW_PAD)
            y = rect.bottom + _GAP
            if not rect.colliderect(view):
                continue
            hovered = entry.tile_id is not None and rect.collidepoint(mouse_pos)
            if entry.tile_id is None:
                pygame.draw.rect(screen, C_PANEL_BG, rect)
                pygame.draw.rect(screen, C_BORDER, rect, 1)
            else:
                button_face(screen, rect, 1.0 if hovered else 0.0)
            self._rows.append((rect.clip(view), entry))
            middle = rect.y + _ROW_PAD + _LINE_H // 2
            color, _, symbol = LEVELS[entry.level]
            draw_text(screen, f"Tour {entry.turn}", C_TEXT_DIM, midleft=(rect.x + _ROW_PAD, middle))
            draw_glyph(screen, symbol, color, center=(rect.x + _ROW_PAD + _TURN_W + 8, middle))
            for i, line in enumerate(lines):
                draw_text(screen, line, C_TEXT,
                          midleft=(rect.x + _ROW_PAD + _TURN_W + _ICON_W, middle + i * _LINE_H))
        self._height = y - _GAP + self._offset - view.y
        screen.set_clip(clip)
