"""
Réglage du son : un bouton haut-parleur, et le petit panneau qu'il ouvre.

F2 ouvre ou ferme le panneau, M coupe ou rétablit le son. Le même objet sert à l'écran de
départ et en partie. Dans une boucle :
    if panel.handle_event(event):
        continue  # l'événement est consommé
    ...
    panel.layout(screen.get_size(), right, bottom)
    panel.draw(screen, mouse_pos)
"""

import pygame

from ui.audio import STEP
from ui.button import Button
from ui.fonts import HEADING, draw_text
from ui.frames import panel as draw_panel
from ui.palette import C_BLUE_ACC, C_GOLD, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM
from ui.widgets import gauge, heading, small_button

PANEL_KEY, MUTE_KEY = pygame.K_F2, pygame.K_m
_SIZE = (304, 186)
_ICON = (30, 26)
_MARGIN = 12
_STEP_BUTTON = 26
_ROWS = (("music", "Musique", 58), ("sounds", "Sons", 92))  # réglage, libellé, milieu
_BAR_X, _BAR_WIDTH = 112, 72


def draw_volume(screen, audio, name: str, minus, plus, mouse_pos, right: int) -> None:
    """Volume d'un réglage : une jauge entre ses deux boutons, et sa valeur jusqu'à `right`."""
    value = getattr(audio, name)
    bar = pygame.Rect(minus.right + 6, minus.centery - 6, plus.left - minus.right - 12, 12)
    gauge(screen, bar, value / 100, C_TEXT_DIM if audio.muted else C_BLUE_ACC)
    for rect, glyph, limit in ((minus, "minus", 0), (plus, "plus", 100)):
        small_button(screen, rect, glyph, rect.collidepoint(mouse_pos), value == limit)
    draw_text(screen, f"{value} %", C_TEXT_DIM if audio.muted else C_TEXT_BRIGHT, HEADING,
              midright=(right, minus.centery))


class SoundPanel:
    """Bouton haut-parleur et panneau des volumes."""

    def __init__(self, audio):
        self.audio = audio
        self.visible = False
        self._covered = False  # un grand panneau passe sur le bouton
        self.icon = pygame.Rect((0, 0), _ICON)
        self.rect = pygame.Rect((0, 0), _SIZE)
        self.mute_button = Button(0, 0, _SIZE[0] - 32, 28, "")
        self._mouse = (-1, -1)

    def step_rects(self) -> dict:
        """Boutons « moins » et « plus » : (réglage, sens) -> emprise."""
        left = self.rect.x + _BAR_X - _STEP_BUTTON - 6
        right = self.rect.x + _BAR_X + _BAR_WIDTH + 6
        return {
            (name, sign): pygame.Rect(x, self.rect.y + middle - _STEP_BUTTON // 2,
                                      _STEP_BUTTON, _STEP_BUTTON)
            for name, _, middle in _ROWS for sign, x in ((-1, left), (1, right))
        }

    def layout(self, size, right=None, bottom=None, is_covered=lambda rect: False) -> None:
        """Place le bouton par son coin inférieur droit, et le panneau juste au-dessus.

        Args:
            is_covered: dit si un grand panneau passe sur cette emprise ; le bouton s'efface
                alors, F2 et M répondent toujours
        """
        width, height = size
        self.icon.bottomright = (width - _MARGIN if right is None else right,
                                 height - _MARGIN if bottom is None else bottom)
        self.rect.bottomright = (width - _MARGIN, self.icon.top - 6)
        self.mute_button.set_position(self.rect.x + 16, self.rect.bottom - 42)
        self._covered = is_covered(self.icon)

    def contains(self, pos) -> bool:
        """Le point est sur le bouton ou sur le panneau ouvert."""
        if self.visible and self.rect.collidepoint(pos):
            return True
        return not self._icon_hidden and self.icon.collidepoint(pos)

    @property
    def _icon_hidden(self) -> bool:
        return self._covered and not self.visible

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si elle est consommée et ne doit pas atteindre le jeu."""
        if event.type == pygame.KEYDOWN:
            if event.key == PANEL_KEY:
                self._toggle()
            elif event.key == MUTE_KEY:
                self._toggle_mute()
            elif event.key == pygame.K_ESCAPE and self.visible:
                self.visible = False
            else:
                return False
            return True
        if event.type == pygame.MOUSEWHEEL:
            return self.contains(self._mouse)
        if event.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            return False
        if not self.contains(event.pos):
            closing = self.visible
            if closing and event.type == pygame.MOUSEBUTTONUP:
                self.visible = False
            return closing  # cliquer à côté ferme le panneau, sans agir sur le jeu
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._click(event.pos)
        return True

    def _toggle(self) -> None:
        self.visible = not self.visible
        self.audio.play("click")

    def _toggle_mute(self) -> None:
        self.audio.toggle_mute()
        self.audio.play("click")

    def _click(self, pos) -> None:
        if self.icon.collidepoint(pos):
            self._toggle()
        elif self.mute_button.is_clicked(pos):
            self._toggle_mute()
        else:
            for (name, sign), rect in self.step_rects().items():
                if rect.collidepoint(pos):
                    self.audio.set_volumes(**{name: getattr(self.audio, name) + sign * STEP})
                    self.audio.play("click")

    def draw(self, screen, mouse_pos, dt=0.016) -> None:
        """Dessine le bouton et, s'il est ouvert, le panneau."""
        self._mouse, audio = mouse_pos, self.audio
        if not self._icon_hidden:
            small_button(screen, self.icon, "muted" if audio.muted else "speaker",
                         self.icon.collidepoint(mouse_pos))
        if not self.visible:
            return
        x, y = self.rect.topleft
        draw_panel(screen, self.rect)
        heading(screen, "Son", x + 16, y + 26, self.rect.right - 16)
        steps = self.step_rects()
        for name, label, middle in _ROWS:
            draw_text(screen, label, C_TEXT, midleft=(x + 16, y + middle))
            draw_volume(screen, audio, name, steps[name, -1], steps[name, 1], mouse_pos,
                        self.rect.right - 14)
        if not audio.ready:
            status, color = "Aucune sortie audio", C_TEXT_DIM
        elif audio.muted:
            status, color = "Son coupé", C_GOLD
        elif not audio.playlist.names:
            status, color = "Aucun morceau dans audio/music", C_TEXT_DIM
        else:
            status, color = audio.title, C_TEXT_DIM
        draw_text(screen, status, color, max_width=self.rect.width - 32,
                  center=(self.rect.centerx, y + 124))
        self.mute_button.set_text("Rétablir le son (M)" if audio.muted else "Couper le son (M)")
        self.mute_button.set_active(audio.muted)
        self.mute_button.update(mouse_pos, dt)
        self.mute_button.draw(screen)
