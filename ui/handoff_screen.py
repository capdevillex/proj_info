"""
Écran de passage de main entre deux joueurs humains, opaque pour cacher la carte.

Dans la boucle principale, tant que handoff.visible est vrai :
    if handoff.handle_event(event):
        continue  # l'événement est consommé
    ...
    handoff.draw(screen)  # à la place de la partie
"""

import pygame

from ui.backdrop import draw_backdrop
from ui.button import Button
from ui.end_screen import INPUT_EVENTS, PASSTHROUGH_KEYS
from ui.fonts import HEADING, TITLE, draw_text
from ui.frames import panel as draw_panel
from ui.palette import C_TEXT, C_TEXT_DIM, text_on
from ui.widgets import banner

# Ni Espace ni Échap : presser deux fois « fin du tour » ne doit pas montrer la carte suivante
_CONFIRM_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)

_PANEL_SIZE = (520, 280)
_BUTTON_SIZE = (300, 44)


class HandoffScreen:
    """Annonce le joueur suivant et attend qu'il prenne la main."""

    def __init__(self):
        self.button = Button(0, 0, *_BUTTON_SIZE, "Prendre la main (Entrée)", HEADING, primary=True)
        self.visible = False
        self._name, self._color, self._turn = "", C_TEXT, 0

    def show(self, kingdom, turn: int) -> None:
        """Cache la partie jusqu'à ce que ce royaume prenne la main."""
        self._name, self._color, self._turn = kingdom.name, kingdom.color, turn
        self.visible = True

    def close(self) -> None:
        """Rend la partie visible."""
        self.visible = False

    def handle_event(self, event) -> bool:
        """Traite une entrée pendant que l'écran est affiché.

        Returns:
            True si l'événement est consommé et ne doit pas atteindre la partie.
        """
        if event.type not in INPUT_EVENTS:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key in PASSTHROUGH_KEYS:
                return False
            if event.key in _CONFIRM_KEYS:
                self.close()
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.button.is_clicked(event.pos):
                self.close()
        return True

    def layout(self, size) -> pygame.Rect:
        """Place le bouton dans une fenêtre de cette taille et retourne l'emprise du panneau."""
        panel = pygame.Rect((0, 0), _PANEL_SIZE)
        panel.center = (size[0] // 2, size[1] // 2)
        self.button.set_position(panel.centerx - _BUTTON_SIZE[0] // 2, panel.bottom - 70)
        return panel

    def draw(self, screen, mouse_pos=None, dt=0.016) -> None:
        """Remplit tout l'écran : rien de la partie ne transparaît."""
        panel = self.layout(screen.get_size())
        draw_backdrop(screen)
        draw_panel(screen, panel)
        cloth = pygame.Rect(panel.x + 40, panel.y + 34, panel.width - 80, 78)
        area = banner(screen, cloth, self._color)
        draw_text(screen, f"Au tour de {self._name}", text_on(self._color), TITLE, area.width,
                  center=area.center)
        draw_text(screen, f"Tour {self._turn}", C_TEXT, center=(panel.centerx, panel.y + 138))
        draw_text(screen, "Aux autres joueurs de détourner le regard.", C_TEXT_DIM,
                  center=(panel.centerx, panel.y + 166))
        draw_text(screen, "Échap : menu", C_TEXT_DIM, center=(panel.centerx, panel.bottom - 14))
        self.button.update(mouse_pos or pygame.mouse.get_pos(), dt)
        self.button.draw(screen)
