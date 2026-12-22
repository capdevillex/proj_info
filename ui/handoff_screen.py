"""
Écran de passage de main entre deux joueurs humains, opaque pour cacher la carte.

Dans la boucle principale, tant que handoff.visible est vrai :
    if handoff.handle_event(event):
        continue  # l'événement est consommé
    ...
    handoff.draw(screen)  # à la place de la partie
"""

import pygame

from ui.button import Button
from ui.end_screen import INPUT_EVENTS, PASSTHROUGH_KEYS
from ui.palette import C_BORDER_LIT, C_PANEL_BG, C_TEXT, C_TEXT_DIM

# Ni Espace ni Échap : presser deux fois « fin du tour » ne doit pas montrer la carte suivante
_CONFIRM_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)

_BACKGROUND = (6, 8, 14)
_PANEL_SIZE = (520, 280)
_BUTTON_SIZE = (260, 40)


class HandoffScreen:
    """Annonce le joueur suivant et attend qu'il prenne la main."""

    def __init__(self):
        family = "consolas,monospace"
        self._fnt_title = pygame.font.SysFont(family, 34, bold=True)
        self._fnt_text = pygame.font.SysFont(family, 16)
        self.button = Button(0, 0, *_BUTTON_SIZE, "Prendre la main (Entrée)", self._fnt_text)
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
        self.button.set_position(panel.centerx - _BUTTON_SIZE[0] // 2, panel.bottom - 66)
        return panel

    def draw(self, screen, mouse_pos=None, dt=0.016) -> None:
        """Remplit tout l'écran : rien de la partie ne transparaît."""
        panel = self.layout(screen.get_size())
        screen.fill(_BACKGROUND)
        pygame.draw.rect(screen, C_PANEL_BG, panel)
        pygame.draw.rect(screen, C_BORDER_LIT, panel, 1)
        pygame.draw.rect(screen, self._color, (panel.x, panel.y, panel.width, 6))
        for font, text, color, y in (
            (self._fnt_title, f"Au tour de {self._name}", self._color, 78),
            (self._fnt_text, f"Tour {self._turn}", C_TEXT, 124),
            (self._fnt_text, "Les autres joueurs ne regardent pas l'écran.", C_TEXT_DIM, 162),
        ):
            surface = font.render(text, True, color)
            screen.blit(surface, surface.get_rect(center=(panel.centerx, panel.y + y)))
        self.button.update(mouse_pos or pygame.mouse.get_pos(), dt)
        self.button.draw(screen)
