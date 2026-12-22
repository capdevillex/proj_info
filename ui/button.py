"""
Module de gestion des boutons UI.

Contient une classe Button générique : zone cliquable, états et texte.
"""

import pygame

from ui.fonts import TEXT, draw_text
from ui.widgets import button_face


class Button:
    """
    Classe générique pour tous les boutons de l'interface.

    L'apparence vient de ui/widgets.py. Les états normal, survolé, pressé, actif et
    indisponible (`muted`) ont chacun leur forme ; un bouton indisponible reste cliquable,
    c'est au moteur d'expliquer son refus.

    Author : Xavier, completly rewritten by Victor, enhanced by Xavier
    """

    def __init__(
        self, x, y, width, height, text="Button", role=TEXT, is_toggleable=False, primary=False,
    ):
        self.primary = primary
        self.muted = False
        self.rect = pygame.Rect(x, y, width, height)
        self.text = text
        self.role = role  # police du texte, voir ui/fonts.py
        self.is_toggleable = is_toggleable

        self.is_active = False
        self.is_hovered = False
        self.is_pressed = False
        self._hover_t = 0.0  # transition du survol, de 0 à 1

    # État
    def update(self, mouse_pos, dt=0.016):
        """
        Author : Victor
        """
        self.is_hovered = self.rect.collidepoint(mouse_pos)
        self.is_pressed = self.is_hovered and pygame.mouse.get_pressed()[0]
        self._hover_t += (float(self.is_hovered) - self._hover_t) * min(1.0, 12.0 * dt)

    def is_clicked(self, mouse_pos):
        """
        Vérifie si le bouton est cliqué.

        Args:
            mouse_pos: Position de la souris au moment du clic

        Returns:
            bool: True si le bouton est cliqué

        Author : Xavier
        """
        return self.rect.collidepoint(mouse_pos)

    def toggle(self):
        """
        Author : Xavier
        """
        if self.is_toggleable:
            self.is_active = not self.is_active

    def set_active(self, state):
        """
        Force l'état du bouton.

        Args:
            state: True pour activer, False pour désactiver

        Author : Xavier
        """
        self.is_active = state

    def reset(self):
        """
        Réinitialise le bouton à l'état inactif.
        Author : Xavier
        """
        self.is_active = False

    # Rendu
    def draw(self, screen):
        """Dessine le bouton et son texte centré."""
        face, color = self.draw_face(screen)
        draw_text(screen, self.text, color, self.role, face.width - 8, center=face.center)

    def draw_face(self, screen):
        """Dessine le bouton sans son texte. Rend (zone du contenu, couleur de texte)."""
        return button_face(
            screen, self.rect, self._hover_t, self.is_pressed, self.is_active,
            self.primary, self.muted,
        )

    def set_position(self, x, y):
        """
        Change la position du bouton.

        Args:
            x, y: Nouvelles coordonnées

        Author : Xavier
        """
        self.rect.x = x
        self.rect.y = y

    def set_size(self, width, height):
        """
        Change la taille du bouton.

        Args:
            width, height: Nouvelles dimensions
        """
        self.rect.width = width
        self.rect.height = height

    def set_text(self, text):
        """
        Change le texte du bouton.

        Args:
            text: Nouveau texte

        Author : Xavier
        """
        self.text = text

    def __repr__(self):
        """Représentation textuelle du bouton
        Author : Xavier"""
        return f"Button(text='{self.text}', active={self.is_active}, pos=({self.rect.x}, {self.rect.y}))"
