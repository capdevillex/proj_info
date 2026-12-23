"""
Demande de confirmation avant un acte lourd de conséquences, comme une déclaration de guerre
ou l'abandon de tours non sauvegardés.

Tant qu'elle est ouverte, elle reçoit toutes les entrées : rien n'atteint la partie.
"""

import pygame

from ui.button import Button
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel
from ui.glyphs import draw_glyph
from ui.notifications import wrap_text
from ui.palette import C_BORDER_LIT, C_GOLD, C_PANEL_BG2, C_TEXT_BRIGHT

_WIDTH = 460
_PAD = 18
_LINE_H = 20
_BUTTON_SIZE = (200, 38)


class ConfirmDialog:
    """Fenêtre centrée : un titre, des conséquences, et deux boutons."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.confirm_button = Button(0, 0, *_BUTTON_SIZE, "", primary=True)
        self.cancel_button = Button(0, 0, *_BUTTON_SIZE, "Annuler (Échap)")
        self._title, self._lines, self._on_confirm = "", [], None
        self._icon = "swords"

    def ask(self, title: str, lines, label: str, on_confirm, icon: str = "swords") -> None:
        """Ouvre la demande ; `on_confirm` est appelée si le joueur accepte.

        Args:
            lines: conséquences, sous forme [(texte, couleur)]
            label: ce que dit le bouton qui accepte
            icon: pictogramme du titre
        """
        self._title, self._on_confirm, self._icon = title, on_confirm, icon
        self._lines = [(row, color, i == 0) for text, color in lines
                       for i, row in enumerate(wrap_text(text, _WIDTH - 2 * _PAD - 14, text_width))]
        self.confirm_button.set_text(f"{label} (Entrée)")
        self.visible = True

    def close(self) -> None:
        self.visible, self._on_confirm = False, None

    def _confirm(self) -> None:
        action = self._on_confirm
        self.close()
        action()

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si elle ne doit pas atteindre la partie."""
        if not self.visible:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._confirm()
            elif event.key == pygame.K_ESCAPE:
                self.close()
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.confirm_button.is_clicked(event.pos):
                self._confirm()
            elif self.cancel_button.is_clicked(event.pos):
                self.close()
            return True
        return event.type in (pygame.MOUSEBUTTONUP, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL)

    def layout(self, size) -> None:
        """Centre la fenêtre et place ses boutons."""
        height = 62 + len(self._lines) * _LINE_H + _BUTTON_SIZE[1] + 2 * _PAD
        self.rect = pygame.Rect(0, 0, _WIDTH, height)
        self.rect.center = size[0] // 2, size[1] // 2
        y = self.rect.bottom - _PAD - _BUTTON_SIZE[1]
        self.confirm_button.set_position(self.rect.x + _PAD, y)
        self.cancel_button.set_position(self.rect.right - _PAD - _BUTTON_SIZE[0], y)

    def update(self, mouse_pos, dt) -> None:
        if self.visible:
            self.confirm_button.update(mouse_pos, dt)
            self.cancel_button.update(mouse_pos, dt)

    def draw(self, screen) -> None:
        if not self.visible:
            return
        self.layout(screen.get_size())
        panel(screen, self.rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)
        x, y = self.rect.x + _PAD, self.rect.y + 30
        icon = draw_glyph(screen, self._icon, C_GOLD, 2, midleft=(x, y))
        draw_text(screen, self._title, C_TEXT_BRIGHT, HEADING, self.rect.right - _PAD - icon.right - 10,
                  midleft=(icon.right + 10, y))
        y += 34
        for text, color, first in self._lines:
            if first:
                pygame.draw.rect(screen, color, (x + 1, y - 2, 4, 4))
            draw_text(screen, text, color, midleft=(x + 14, y))
            y += _LINE_H
        self.confirm_button.draw(screen)
        self.cancel_button.draw(screen)
