"""
Écran de démarrage : choix des joueurs, des royaumes, de la carte et des cités-états, ou tutoriel.

Les réglages (GameSettings) sont modifiés par des fonctions pures, séparées du dessin.
Utilisation :
    settings = StartScreen().run(screen, clock)  # TUTORIAL pour le tutoriel, None si l'on quitte
"""

from dataclasses import replace
from typing import Optional, Union

import pygame

from ui.frames import panel as draw_panel

from config import GameConfig as gc
from ui.scale import Display
from core.map_size import MapSize
from core.new_game import LIMITS, Difficulty, GameSettings, limits
from ui.backdrop import draw_backdrop
from ui.button import Button
from ui.fonts import DISPLAY, HEADING, draw_text
from ui.labels import MAP_SIZE_LABELS
from ui.palette import (
    C_BORDER, C_GOLD, C_PANEL_BG, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
)
from ui.widgets import heading, pennant

START, TUTORIAL, QUIT = "start", "tutorial", "quit"

GENERATING, LOADING = "Génération de la carte…", "Chargement de la partie…"

SEED_ROW = "seed"
DIFFICULTY_ROW = "difficulty"
DIFFICULTY_LABELS = {
    Difficulty.EASY: "Facile",
    Difficulty.MEDIUM: "Moyen",
    Difficulty.HARD: "Difficile",
}
MAP_SIZE_ROW = "map_size"
# Lignes de l'écran : réglage, libellé
ROWS = (
    ("humans", "Joueurs humains"),
    ("ai_kingdoms", "Royaumes IA"),
    (DIFFICULTY_ROW, "Difficulté des IA"),
    (MAP_SIZE_ROW, "Taille de la carte"),
    ("city_states", "Cités-états"),
    (SEED_ROW, "Seed de la carte"),
)
_SEED_MAX_DIGITS = 6
_START_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
_STEP_KEYS = {pygame.K_LEFT: -1, pygame.K_RIGHT: 1}
_MOVE_KEYS = {pygame.K_UP: -1, pygame.K_DOWN: 1}
_SEED_ERASE_KEYS = (pygame.K_BACKSPACE, pygame.K_DELETE)

_PANEL_SIZE = (600, 470)
_ROWS_Y = 114  # première ligne, depuis le haut du panneau
_ROW_PITCH = 43
_ROW_HEIGHT = 39
_CONTROL_X = 226  # bord gauche des commandes, depuis celui du panneau
_STEP_SIZE = 30
_LEVEL_WIDTH = 112
_VALUE_WIDTH = 44
_SWATCH = 18
_BUTTON_WIDTHS = (230, 160, 158)  # commencer, tutoriel, quitter
_BUTTON_HEIGHT = 42
_BUTTON_GAP = 10


def step(settings: GameSettings, name: str, delta: int) -> GameSettings:
    """Ajuste un nombre de royaumes, le niveau des adversaires ou la carte, dans les limites du jeu."""
    if name == MAP_SIZE_ROW:
        return replace(settings, map_size=MapSize.LARGE if delta > 0 else MapSize.MEDIUM)
    if name == DIFFICULTY_ROW:
        if not settings.ai_kingdoms:
            return settings
        levels = list(Difficulty)
        index = levels.index(settings.difficulty) + delta
        return replace(settings, difficulty=levels[max(0, min(index, len(levels) - 1))])
    low, high = limits(name, settings.map_size)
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
        # Nombre de cités-états voulu, que l'on retrouve après un passage par une carte plus petite
        self._city_states = settings.city_states
        self.selected_row = 0

        def step_button(text):
            return Button(0, 0, _STEP_SIZE, _STEP_SIZE, text, HEADING)

        self.step_buttons = {
            (name, delta): step_button("+" if delta > 0 else "-")
            for name in LIMITS
            for delta in (-1, 1)
        }
        self.difficulty_buttons = {
            level: Button(0, 0, _LEVEL_WIDTH, _STEP_SIZE, label)
            for level, label in DIFFICULTY_LABELS.items()
        }
        self.map_size_buttons = {
            size: Button(0, 0, _LEVEL_WIDTH, _STEP_SIZE, label)
            for size, label in MAP_SIZE_LABELS.items()
        }
        self.random_button = Button(0, 0, 110, _STEP_SIZE, "Aléatoire")
        self.start_button = Button(0, 0, _BUTTON_WIDTHS[0], _BUTTON_HEIGHT, "Commencer (Entrée)", HEADING, primary=True)
        self.tutorial_button = Button(0, 0, _BUTTON_WIDTHS[1], _BUTTON_HEIGHT, "Tutoriel (T)", HEADING)
        self.quit_button = Button(0, 0, _BUTTON_WIDTHS[2], _BUTTON_HEIGHT, "Quitter", HEADING)
        self._panel = pygame.Rect((0, 0), _PANEL_SIZE)

    def _buttons(self) -> list[Button]:
        levels = self.difficulty_buttons.values() if self.settings.ai_kingdoms else ()
        return [
            *self.step_buttons.values(), *levels, *self.map_size_buttons.values(),
            self.random_button, self.start_button, self.tutorial_button, self.quit_button,
        ]

    # Entrées

    def handle_event(self, event) -> Optional[str]:
        """Traite une entrée. Retourne START, TUTORIAL ou QUIT quand l'écran doit se fermer."""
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
        if event.key == pygame.K_t:
            return TUTORIAL
        name = ROWS[self.selected_row][0]
        digit = getattr(event, "unicode", "")
        if event.key in _MOVE_KEYS:
            self.selected_row = (self.selected_row + _MOVE_KEYS[event.key]) % len(ROWS)
        elif event.key in _STEP_KEYS and name != SEED_ROW:
            self._step(name, _STEP_KEYS[event.key])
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
        if self.tutorial_button.is_clicked(pos):
            return TUTORIAL
        if self.quit_button.is_clicked(pos):
            return QUIT
        for (name, delta), button in self.step_buttons.items():
            if button.is_clicked(pos):
                self._step(name, delta)
        for level, button in self.difficulty_buttons.items():
            if self.settings.ai_kingdoms and button.is_clicked(pos):
                self.settings = replace(self.settings, difficulty=level)
        for size, button in self.map_size_buttons.items():
            if button.is_clicked(pos):
                self._step(MAP_SIZE_ROW, 1 if size is MapSize.LARGE else -1)
        if self.random_button.is_clicked(pos):
            self.settings = replace(self.settings, seed=None)
        for i in range(len(ROWS)):
            if self._row_rect(i).collidepoint(pos):
                self.selected_row = i
        return None

    def _step(self, name: str, delta: int) -> None:
        """Modifie un réglage. Changer de carte rend les cités-états que la précédente limitait."""
        before, self.settings = self.settings, step(self.settings, name, delta)
        if name == MAP_SIZE_ROW:
            self.settings = replace(self.settings, city_states=self._city_states)
        elif self.settings.city_states != before.city_states:
            self._city_states = self.settings.city_states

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
            elif name == MAP_SIZE_ROW:
                for j, button in enumerate(self.map_size_buttons.values()):
                    button.set_position(x + j * (_LEVEL_WIDTH + 6), y)
            else:
                self.step_buttons[name, -1].set_position(x, y)
                self.step_buttons[name, 1].set_position(x + _STEP_SIZE + _VALUE_WIDTH, y)
        x = self._panel.centerx - (sum(_BUTTON_WIDTHS) + 2 * _BUTTON_GAP) // 2
        for button in (self.start_button, self.tutorial_button, self.quit_button):
            button.set_position(x, self._panel.bottom - _BUTTON_HEIGHT - 40)
            x += button.rect.width + _BUTTON_GAP

    def draw(self, screen, mouse_pos, dt: float = 0.016) -> None:
        """Dessine tout l'écran."""
        self.layout(screen.get_size())
        panel = self._panel
        draw_backdrop(screen)
        draw_panel(screen, panel)
        draw_text(screen, "Imperium Novum", C_GOLD, DISPLAY, center=(panel.centerx, panel.y + 44))
        heading(screen, "Nouvelle partie", panel.x + 20, panel.y + 94, panel.right - 20, C_TEXT)

        for i, (name, label) in enumerate(ROWS):
            self._draw_row(screen, i, name, label)
        for level, button in self.difficulty_buttons.items():
            button.set_active(level is self.settings.difficulty)
        for size, button in self.map_size_buttons.items():
            button.set_active(size is self.settings.map_size)
        for (name, delta), button in self.step_buttons.items():
            button.muted = step(self.settings, name, delta) == self.settings
        for button in self._buttons():
            button.update(mouse_pos, dt)
            button.draw(screen)
        draw_text(
            screen, "Flèches : choisir et modifier  ·  Chiffres : fixer la seed", C_TEXT_DIM,
            center=(panel.centerx, panel.bottom - 22),
        )

    def _draw_row(self, screen, index: int, name: str, label: str) -> None:
        rect = self._row_rect(index)
        selected = index == self.selected_row
        if selected:  # ligne en creux, repérée par un trait doré à gauche
            pygame.draw.rect(screen, C_PANEL_BG, rect)
            pygame.draw.rect(screen, C_BORDER, rect, 1)
            pygame.draw.rect(screen, C_GOLD, (rect.x, rect.y, 4, rect.height))
        draw_text(screen, label, C_TEXT_BRIGHT if selected else C_TEXT, HEADING,
                  midleft=(rect.x + 16, rect.centery))
        x = self._panel.x + _CONTROL_X
        if name == DIFFICULTY_ROW:
            if not self.settings.ai_kingdoms:
                draw_text(screen, "Aucun royaume IA", C_TEXT_DIM, midleft=(x, rect.centery))
            return
        if name == MAP_SIZE_ROW:
            return
        if name == SEED_ROW:
            seed = self.settings.seed
            text, color = ("au hasard", C_TEXT_DIM) if seed is None else (str(seed), C_TEXT_BRIGHT)
            draw_text(screen, text, color, HEADING, midleft=(x, rect.centery))
            return
        value = str(getattr(self.settings, name))
        value_x = x + _STEP_SIZE + _VALUE_WIDTH // 2
        draw_text(screen, value, C_TEXT_BRIGHT, HEADING, center=(value_x, rect.centery))
        # Une pastille par royaume, à sa couleur sur la carte
        x += 2 * _STEP_SIZE + _VALUE_WIDTH + 20
        for color in kingdom_colors(self.settings, name):
            swatch = pygame.Rect(x, rect.centery - _SWATCH // 2, _SWATCH, _SWATCH)
            pennant(screen, swatch, color)
            x += _SWATCH + 8

    def draw_loading(self, screen, text: str = GENERATING) -> None:
        """Message affiché pendant la génération de la carte, qui prend quelques secondes."""
        draw_backdrop(screen)
        box = pygame.Rect(0, 0, 320, 64)
        box.center = screen.get_rect().center
        draw_panel(screen, box)
        draw_text(screen, text, C_TEXT_BRIGHT, HEADING, center=box.center)

    def run(self, screen, clock, display=None, sound=None) -> Union[GameSettings, str, None]:
        """Affiche l'écran jusqu'au choix. Retourne les réglages, TUTORIAL, ou None si l'on quitte.

        Args:
            sound: réglage du son (SoundPanel) à proposer, et par lequel l'écran se fait entendre
        """
        display = display or Display(screen)
        while True:
            events = display.events()
            screen = display.screen
            dt = clock.tick(gc.FPS) / 1000.0
            self.layout(screen.get_size())
            if sound is not None:
                sound.layout(screen.get_size())
                sound.audio.update(dt)
            for event in events:
                if sound is not None and sound.handle_event(event):
                    continue
                before = self.settings
                action = self.handle_event(event)
                if sound is not None and (action in (START, TUTORIAL) or self.settings != before):
                    sound.audio.play("click")
                if action == QUIT:
                    return None
                if action in (START, TUTORIAL):
                    self.draw_loading(screen)
                    display.flip()
                    return self.settings if action == START else TUTORIAL
            mouse = display.mouse()
            covered = sound is not None and sound.contains(mouse)
            self.draw(screen, (-1, -1) if covered else mouse, dt)
            if sound is not None:
                sound.draw(screen, mouse, dt)
            display.flip()
