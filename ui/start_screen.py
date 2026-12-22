"""
Écran de démarrage : choix des joueurs, des royaumes, des cités-états et de la seed.

Les réglages (GameSettings) sont modifiés par des fonctions pures, séparées du dessin.
Utilisation :
    settings = StartScreen().run(screen, clock)  # None si l'on quitte
"""

from dataclasses import replace
from typing import Optional

import pygame

from ui.frames import panel as draw_panel

from config import GameConfig as gc
from ui.scale import Display
from core.new_game import LIMITS, Difficulty, GameSettings
from ui.backdrop import draw_backdrop
from ui.button import Button
from ui.palette import (
    C_BLUE_ACC,
    C_BORDER,
    C_BORDER_LIT,
    C_GOLD,
    C_PANEL_BG,
    C_PANEL_BG2,
    C_TEXT,
    C_TEXT_BRIGHT,
    C_TEXT_DIM,
)

START, QUIT = "start", "quit"

SEED_ROW = "seed"
DIFFICULTY_ROW = "difficulty"
DIFFICULTY_LABELS = {
    Difficulty.EASY: "Facile",
    Difficulty.MEDIUM: "Moyen",
    Difficulty.HARD: "Difficile",
}
# Lignes de l'écran : réglage, libellé
ROWS = (
    ("humans", "Joueurs humains"),
    ("ai_kingdoms", "Royaumes IA"),
    (DIFFICULTY_ROW, "Difficulté des IA"),
    ("city_states", "Cités-états"),
    (SEED_ROW, "Seed de la carte"),
)
_SEED_MAX_DIGITS = 6
_START_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
_STEP_KEYS = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1}
_MOVE_KEYS = {pygame.K_UP: -1, pygame.K_DOWN: 1}
_SEED_ERASE_KEYS = (pygame.K_BACKSPACE, pygame.K_DELETE)

_BACKGROUND = (6, 8, 14)
_PANEL_SIZE = (600, 450)
_ROWS_Y = 112  # première ligne, depuis le haut du panneau
_ROW_PITCH = 50
_ROW_HEIGHT = 42
_CONTROL_X = 226  # bord gauche des commandes, depuis celui du panneau
_STEP_SIZE = 30
_LEVEL_WIDTH = 112
_VALUE_WIDTH = 44
_SWATCH = 16
_BUTTON_SIZE = (220, 40)
_BUTTON_GAP = 20


def step(settings: GameSettings, name: str, delta: int) -> GameSettings:
    """Ajuste un nombre de royaumes ou le niveau des adversaires, dans les limites du jeu."""
    if name == DIFFICULTY_ROW:
        if not settings.ai_kingdoms:
            return settings
        levels = list(Difficulty)
        index = levels.index(settings.difficulty) + delta
        return replace(settings, difficulty=levels[max(0, min(index, len(levels) - 1))])
    low, high = LIMITS[name]
    return replace(settings, **{name: max(low, min(getattr(settings, name) + delta, high))})


def type_seed(settings: GameSettings, digit: str) -> GameSettings:
    """Ajoute un chiffre à la seed, tant qu'elle n'est pas trop longue."""
    text = f"{'' if settings.seed is None else settings.seed}{digit}"
    return settings if len(text) > _SEED_MAX_DIGITS else replace(settings, seed=int(text))


def erase_seed(settings: GameSettings) -> GameSettings:
    """Efface le dernier chiffre de la seed ; sans chiffre, elle est tirée au hasard."""
    text = "" if settings.seed is None else str(settings.seed)[:-1]
    return replace(settings, seed=int(text) if text else None)


def kingdom_colors(settings: GameSettings, name: str) -> list[tuple]:
    """Couleurs des royaumes choisis sur une ligne, dans l'ordre où ils sont créés."""
    identities = {
        "humans": gc.HUMAN_KINGDOMS,
        "ai_kingdoms": gc.AI_KINGDOMS,
        "city_states": gc.CITY_STATE_IDENTITIES,
    }[name]
    return [identity[1] for identity in identities[:getattr(settings, name)]]


class StartScreen:
    """Écran plein cadre, utilisable à la souris comme au clavier."""

    def __init__(self, settings: GameSettings = GameSettings()):
        self.settings = settings
        self.selected_row = 0
        family = "consolas,monospace"
        self._fnt_title = pygame.font.SysFont(family, 36, bold=True)
        self._fnt_row = pygame.font.SysFont(family, 18)
        self._fnt_value = pygame.font.SysFont(family, 20, bold=True)
        self._fnt_hint = pygame.font.SysFont(family, 13)

        def step_button(text):
            return Button(0, 0, _STEP_SIZE, _STEP_SIZE, text, self._fnt_value)

        self.step_buttons = {
            (name, delta): step_button("+" if delta > 0 else "-")
            for name in LIMITS
            for delta in (-1, 1)
        }
        self.difficulty_buttons = {
            level: Button(0, 0, _LEVEL_WIDTH, _STEP_SIZE, label, self._fnt_row)
            for level, label in DIFFICULTY_LABELS.items()
        }
        self.random_button = Button(0, 0, 110, _STEP_SIZE, "Aléatoire", self._fnt_hint)
        self.start_button = Button(0, 0, *_BUTTON_SIZE, "Commencer (Entrée)", self._fnt_row, primary=True)
        self.quit_button = Button(0, 0, *_BUTTON_SIZE, "Quitter", self._fnt_row)
        self._panel = pygame.Rect((0, 0), _PANEL_SIZE)

    def _buttons(self) -> list[Button]:
        levels = self.difficulty_buttons.values() if self.settings.ai_kingdoms else ()
        return [
            *self.step_buttons.values(), *levels,
            self.random_button, self.start_button, self.quit_button,
        ]

    # Entrées

    def handle_event(self, event) -> Optional[str]:
        """Traite une entrée. Retourne START ou QUIT quand l'écran doit se fermer."""
        if event.type == pygame.QUIT:
            return QUIT
        if event.type == pygame.KEYDOWN:
            return self._handle_key(event)
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            return self._handle_click(event.pos)
        return None

    def _handle_key(self, event) -> Optional[str]:
        if event.key in _START_KEYS:
            return START
        name = ROWS[self.selected_row][0]
        digit = getattr(event, "unicode", "")
        if event.key in _MOVE_KEYS:
            self.selected_row = (self.selected_row + _MOVE_KEYS[event.key]) % len(ROWS)
        elif event.key in _STEP_KEYS and name != SEED_ROW:
            self.settings = step(self.settings, name, _STEP_KEYS[event.key])
        elif event.key in _SEED_ERASE_KEYS:
            self._select(SEED_ROW)
            self.settings = erase_seed(self.settings)
        elif digit.isascii() and digit.isdigit():
            self._select(SEED_ROW)
            self.settings = type_seed(self.settings, digit)
        return None

    def _handle_click(self, pos) -> Optional[str]:
        if self.start_button.is_clicked(pos):
            return START
        if self.quit_button.is_clicked(pos):
            return QUIT
        for (name, delta), button in self.step_buttons.items():
            if button.is_clicked(pos):
                self.settings = step(self.settings, name, delta)
        for level, button in self.difficulty_buttons.items():
            if self.settings.ai_kingdoms and button.is_clicked(pos):
                self.settings = replace(self.settings, difficulty=level)
        if self.random_button.is_clicked(pos):
            self.settings = replace(self.settings, seed=None)
        for i in range(len(ROWS)):
            if self._row_rect(i).collidepoint(pos):
                self.selected_row = i
        return None

    def _select(self, name: str) -> None:
        self.selected_row = [row for row, _ in ROWS].index(name)

    # Mise en page et dessin

    def _row_rect(self, index: int) -> pygame.Rect:
        return pygame.Rect(
            self._panel.x + 16, self._panel.y + _ROWS_Y + index * _ROW_PITCH,
            self._panel.width - 32, _ROW_HEIGHT,
        )

    def layout(self, size) -> None:
        """Place le panneau et ses boutons au centre d'une fenêtre de cette taille."""
        self._panel.center = (size[0] // 2, size[1] // 2)
        x = self._panel.x + _CONTROL_X
        for i, (name, _) in enumerate(ROWS):
            y = self._row_rect(i).centery - _STEP_SIZE // 2
            if name == SEED_ROW:
                self.random_button.set_position(self._row_rect(i).right - 118, y)
            elif name == DIFFICULTY_ROW:
                for j, button in enumerate(self.difficulty_buttons.values()):
                    button.set_position(x + j * (_LEVEL_WIDTH + 6), y)
            else:
                self.step_buttons[name, -1].set_position(x, y)
                self.step_buttons[name, 1].set_position(x + _STEP_SIZE + _VALUE_WIDTH, y)
        x = self._panel.centerx - _BUTTON_SIZE[0] - _BUTTON_GAP // 2
        y = self._panel.bottom - _BUTTON_SIZE[1] - 38
        self.start_button.set_position(x, y)
        self.quit_button.set_position(x + _BUTTON_SIZE[0] + _BUTTON_GAP, y)

    def draw(self, screen, mouse_pos, dt: float = 0.016) -> None:
        """Dessine tout l'écran."""
        self.layout(screen.get_size())
        panel = self._panel
        draw_backdrop(screen)
        draw_panel(screen, panel, C_PANEL_BG, C_BORDER_LIT)
        pygame.draw.rect(screen, C_GOLD, (panel.x, panel.y, panel.width, 4))
        self._draw_text(screen, self._fnt_title, "Imperium Novum", C_GOLD,
                        center=(panel.centerx, panel.y + 42))
        self._draw_text(screen, self._fnt_row, "Nouvelle partie", C_TEXT,
                        center=(panel.centerx, panel.y + 80))

        for i, (name, label) in enumerate(ROWS):
            self._draw_row(screen, i, name, label)
        for level, button in self.difficulty_buttons.items():
            button.primary = level is self.settings.difficulty
        for button in self._buttons():
            button.update(mouse_pos, dt)
            button.draw(screen)
        self._draw_text(
            screen, self._fnt_hint,
            "Flèches : choisir et modifier  |  Chiffres : fixer la seed", C_TEXT_DIM,
            center=(panel.centerx, panel.bottom - 18),
        )

    def _draw_row(self, screen, index: int, name: str, label: str) -> None:
        rect = self._row_rect(index)
        selected = index == self.selected_row
        pygame.draw.rect(screen, C_PANEL_BG2, rect)
        pygame.draw.rect(screen, C_BLUE_ACC if selected else C_BORDER, rect, 1)
        self._draw_text(screen, self._fnt_row, label, C_TEXT_BRIGHT if selected else C_TEXT,
                        midleft=(rect.x + 12, rect.centery))
        x = self._panel.x + _CONTROL_X
        if name == DIFFICULTY_ROW:
            if not self.settings.ai_kingdoms:
                self._draw_text(screen, self._fnt_row, "Aucun royaume IA", C_TEXT_DIM,
                                midleft=(x, rect.centery))
            return
        if name == SEED_ROW:
            seed = self.settings.seed
            text, color = ("au hasard", C_TEXT_DIM) if seed is None else (str(seed), C_TEXT_BRIGHT)
            self._draw_text(screen, self._fnt_value, text, color, midleft=(x, rect.centery))
            return
        value = str(getattr(self.settings, name))
        value_x = x + _STEP_SIZE + _VALUE_WIDTH // 2
        self._draw_text(screen, self._fnt_value, value, C_TEXT_BRIGHT,
                        center=(value_x, rect.centery))
        # Une pastille par royaume, à sa couleur sur la carte
        x += 2 * _STEP_SIZE + _VALUE_WIDTH + 20
        for color in kingdom_colors(self.settings, name):
            swatch = pygame.Rect(x, rect.centery - _SWATCH // 2, _SWATCH, _SWATCH)
            pygame.draw.rect(screen, color, swatch)
            x += _SWATCH + 8

    @staticmethod
    def _draw_text(screen, font, text: str, color, **anchor) -> None:
        surface = font.render(text, True, color)
        screen.blit(surface, surface.get_rect(**anchor))

    def draw_loading(self, screen) -> None:
        """Message affiché pendant la génération de la carte, qui prend quelques secondes."""
        screen.fill(_BACKGROUND)
        self._draw_text(screen, self._fnt_row, "Génération de la carte...", C_TEXT,
                        center=screen.get_rect().center)

    def run(self, screen, clock, display=None) -> Optional[GameSettings]:
        """Affiche l'écran jusqu'au choix. Retourne les réglages, ou None si l'on quitte."""
        display = display or Display(screen)
        while True:
            events = display.events()
            screen = display.screen
            dt = clock.tick(gc.FPS) / 1000.0
            self.layout(screen.get_size())
            for event in events:
                action = self.handle_event(event)
                if action == QUIT:
                    return None
                if action == START:
                    self.draw_loading(screen)
                    display.flip()
                    return self.settings
            self.draw(screen, display.mouse(), dt)
            display.flip()
