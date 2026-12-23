"""
Paramètres du jeu, ouverts depuis l'accueil ou le menu pause.

Chaque réglage est celui que changent aussi les raccourcis (F2, M, N, F6, F7, F8) : ce panneau ne
garde rien pour lui, il lit et modifie Audio, RenderPipeline, Display et SaveSession.
"""

import pygame

from ui.animation import write_enabled
from ui.audio import STEP
from ui.button import Button
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel as draw_panel
from ui.palette import C_GOLD, C_TEXT, C_TEXT_DIM
from ui.save_session import INTERVALS
from ui.scale import SCALES, preference_path
from ui.sound_panel import draw_volume
from ui.widgets import heading, small_button

_SIZE = (590, 434)
_PAD = 20
_ROWS_Y = 90  # milieu de la première ligne
_ROW_PITCH = 42
_CONTROL_X = 200
_STEP_BUTTON = 28
_BAR_WIDTH = 150
_OPTION_H = 30
_CLOSE = 24


def set_animations(animator, enabled: bool) -> None:
    """Coupe ou rétablit les animations, et mémorise ce choix."""
    animator.set_enabled(enabled)
    write_enabled(preference_path("animations"), enabled)


def set_minimap(renderer, shown: bool) -> None:
    """Montre ou masque la minicarte, et mémorise ce choix."""
    renderer.show_minimap = shown
    write_enabled(preference_path("minimap"), shown)


class SettingsPanel:
    """Panneau centré, qui reçoit toutes les entrées tant qu'il est ouvert."""

    def __init__(self, audio, display, renderer, session):
        animator = renderer.animator
        self.audio, self.display = audio, display
        self._renderer, self._animator, self._session = renderer, animator, session
        self.visible = False
        self.rect = pygame.Rect((0, 0), _SIZE)
        self._buttons = {}  # (ligne, choix) -> bouton
        # Lignes à choix unique : titre, choix possibles, valeur actuelle, ce que fait un choix
        self._choices = {
            "mute": ("Son (M)", {False: "Activé", True: "Coupé"},
                     lambda: audio.muted, self._set_muted),
            "animations": ("Animations (F6)", {True: "Activées", False: "Coupées"},
                           lambda: animator.enabled,
                           lambda on: set_animations(animator, on)),
            "minimap": ("Minicarte (N)", {True: "Affichée", False: "Masquée"},
                        lambda: renderer.show_minimap, lambda on: set_minimap(renderer, on)),
            "scale": ("Taille de l'interface (F7)",
                      {None: "Auto (F8)", **{s: f"{round(100 * s)} %" for s in SCALES}},
                      lambda: None if display.automatic else display.scale,
                      display.request_scale),
            "autosave": ("Sauvegarde automatique", INTERVALS,
                         lambda: session.interval, session.set_interval),
        }
        for row, (_, options, _, _) in self._choices.items():
            for value, label in options.items():
                self._buttons[row, value] = Button(0, 0, text_width(label) + 22, _OPTION_H, label)

    def _set_muted(self, muted: bool) -> None:
        if muted != self.audio.muted:
            self.audio.toggle_mute()

    def open(self) -> None:
        self.visible = True

    def close(self) -> None:
        self.visible = False

    # ---------- Mise en page ----------

    def _middle(self, row: int) -> int:
        return self.rect.y + _ROWS_Y + row * _ROW_PITCH

    def layout(self, size) -> None:
        """Centre le panneau dans une fenêtre de cette taille."""
        self.rect.center = size[0] // 2, size[1] // 2
        for i, (row, (_, options, _, _)) in enumerate(self._choices.items()):
            x = self.rect.x + _CONTROL_X
            for value in options:
                button = self._buttons[row, value]
                button.set_position(x, self._middle(i + 2) - _OPTION_H // 2)
                x = button.rect.right + 5

    def step_rects(self) -> dict:
        """Boutons « moins » et « plus » des volumes : (réglage, sens) -> emprise."""
        left = self.rect.x + _CONTROL_X
        return {
            (name, sign): pygame.Rect(x, self._middle(i) - _STEP_BUTTON // 2,
                                      _STEP_BUTTON, _STEP_BUTTON)
            for i, name in enumerate(("music", "sounds"))
            for sign, x in ((-1, left), (1, left + _STEP_BUTTON + _BAR_WIDTH))
        }

    def option_rect(self, row: str, value) -> pygame.Rect:
        """Emprise d'un choix, « mute », « animations », « minimap », « scale » ou « autosave »."""
        return self._buttons[row, value].rect

    def close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - _CLOSE - 14, self.rect.y + 14, _CLOSE, _CLOSE)

    # ---------- Entrées ----------

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si le panneau est ouvert : rien ne doit le traverser."""
        if not self.visible:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
            elif event.key == pygame.K_m:
                self.audio.toggle_mute()
            elif event.key == pygame.K_F6:
                set_animations(self._animator, not self._animator.enabled)
            elif event.key == pygame.K_n:
                set_minimap(self._renderer, not self._renderer.show_minimap)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._click(event.pos)
        return True

    def _click(self, pos) -> None:
        if self.close_rect().collidepoint(pos):
            self.close()
        for (name, sign), rect in self.step_rects().items():
            if rect.collidepoint(pos):
                self.audio.set_volumes(**{name: getattr(self.audio, name) + sign * STEP})
                self.audio.play("click")
        for (row, value), button in self._buttons.items():
            if button.is_clicked(pos):
                self._choices[row][3](value)
                self.audio.play("click")

    # ---------- Dessin ----------

    def _notes(self) -> list:
        """Précisions sur l'état du son et de l'échelle, vides si tout va de soi."""
        notes = [] if self.audio.ready else ["Aucune sortie audio."]
        if self.display.factor < self.display.scale - 0.01:
            notes.append("La fenêtre est trop petite pour cette taille : elle est réduite à "
                         f"{round(100 * self.display.factor)} %.")
        return notes

    def draw(self, screen, mouse_pos, dt=0.016) -> None:
        if not self.visible:
            return
        self.layout(screen.get_size())
        x, right = self.rect.x + _PAD, self.rect.right - _PAD
        draw_panel(screen, self.rect)
        draw_text(screen, "Paramètres", C_GOLD, HEADING, midleft=(x, self.rect.y + 27))
        close = self.close_rect()
        small_button(screen, close, "cross", close.collidepoint(mouse_pos))
        heading(screen, "Mémorisés d'une partie à l'autre", x, self.rect.y + 52, right, C_TEXT_DIM)
        steps = self.step_rects()
        for i, (name, label) in enumerate((("music", "Musique (F2)"), ("sounds", "Sons (F2)"))):
            draw_text(screen, label, C_TEXT, midleft=(x, self._middle(i)))
            plus = steps[name, 1]
            draw_volume(screen, self.audio, name, steps[name, -1], plus, mouse_pos, plus.right + 72)
        for i, (row, (label, options, current, _)) in enumerate(self._choices.items()):
            draw_text(screen, label, C_TEXT, midleft=(x, self._middle(i + 2)))
            for value in options:
                button = self._buttons[row, value]
                button.set_active(value == current())
                button.update(mouse_pos, dt)
                button.draw(screen)
        draw_text(screen, " ".join(self._notes()) or "Échap : fermer", C_TEXT_DIM,
                  max_width=self.rect.width - 2 * _PAD,
                  center=(self.rect.centerx, self.rect.bottom - 30))
