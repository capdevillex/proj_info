"""
Menu des chapitres du tutoriel, posé sur l'écran d'accueil.

Chaque chapitre est indépendant : un joueur qui connaît le jeu ouvre celui qui l'intéresse. Un
chapitre interrompu reprend à son étape, ou repart du début.
"""

from typing import Optional

import pygame

from core.tutorial.chapters import CHAPTERS
from ui import tutorial_save
from ui.button import Button
from ui.fonts import HEADING, TITLE, draw_text, text_width
from ui.frames import panel as draw_panel
from ui.notifications import wrap_text
from ui.palette import C_GOLD, C_GREEN, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW

CLOSE = "close"

_WIDTH = 700
_PAD = 20
_ROW_H = 66
_ROW_GAP = 6
_HEAD_H = 82
_FOOT_H = 60
_STATUS_W = 190  # colonne de droite : où l'on en est
_AGAIN_W = 150
_START_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)


class ChapterMenu:
    """Choix d'un chapitre, à la souris comme au clavier."""

    def __init__(self):
        self.visible = False
        self.selected = 0
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.rows = [Button(0, 0, 0, _ROW_H, "") for _ in CHAPTERS]
        self.again = [Button(0, 0, _AGAIN_W, 28, "Depuis le début") for _ in CHAPTERS]
        self.back = Button(0, 0, 220, 36, "Retour (Échap)")
        self._progress = {"done": [], "at": {}}

    def open(self) -> None:
        self.visible, self._progress = True, tutorial_save.read()
        # Le premier chapitre pas encore fini est proposé d'emblée
        self.selected = next(
            (i for i, c in enumerate(CHAPTERS) if c.id not in self._progress["done"]), 0
        )

    def close(self) -> None:
        self.visible = False

    def resume_step(self, index: int) -> int:
        """Étape où reprendre le chapitre de ce rang, 0 pour le commencer."""
        chapter = CHAPTERS[index]
        step = self._progress["at"].get(chapter.id, 0)
        return step if 0 < step < len(chapter.steps) else 0

    def _choose(self, index: int, again: bool = False):
        self.close()
        return CHAPTERS[index].id, 0 if again else self.resume_step(index)

    def handle_event(self, event):
        """Traite une entrée : (chapitre, étape), CLOSE ou None."""
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return CLOSE
            if event.key in _START_KEYS:
                return self._choose(self.selected)
            if event.key in (pygame.K_UP, pygame.K_DOWN):
                delta = 1 if event.key == pygame.K_DOWN else -1
                self.selected = (self.selected + delta) % len(CHAPTERS)
            number = getattr(event, "unicode", "")
            if number.isdigit() and 0 < int(number) <= len(CHAPTERS):
                return self._choose(int(number) - 1)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.back.is_clicked(event.pos):
                self.close()
                return CLOSE
            for i, button in enumerate(self.again):
                if self.resume_step(i) and button.is_clicked(event.pos):
                    return self._choose(i, again=True)
            for i, row in enumerate(self.rows):
                if row.is_clicked(event.pos):
                    return self._choose(i)
        return None

    def layout(self, size) -> None:
        height = _HEAD_H + len(CHAPTERS) * (_ROW_H + _ROW_GAP) + _FOOT_H
        self.rect = pygame.Rect(0, 0, min(_WIDTH, size[0] - 2 * _PAD), height)
        self.rect.center = size[0] // 2, size[1] // 2
        width = self.rect.width - 2 * _PAD
        for i, (row, again) in enumerate(zip(self.rows, self.again)):
            row.set_size(width, _ROW_H)
            row.set_position(self.rect.x + _PAD, self.rect.y + _HEAD_H + i * (_ROW_H + _ROW_GAP))
            again.set_position(row.rect.right - _AGAIN_W - 10, row.rect.bottom - 33)
        self.back.set_position(self.rect.centerx - self.back.rect.width // 2,
                               self.rect.bottom - _FOOT_H + 10)

    def draw(self, screen, mouse_pos, dt: float = 0.016) -> None:
        self.layout(screen.get_size())
        shade = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        shade.fill((*SHADOW, 150))
        screen.blit(shade, (0, 0))
        draw_panel(screen, self.rect)
        draw_text(screen, "Tutoriel", C_GOLD, TITLE, center=(self.rect.centerx, self.rect.y + 32))
        draw_text(screen, "Chaque chapitre est indépendant et dure quelques minutes.", C_TEXT_DIM,
                  center=(self.rect.centerx, self.rect.y + 62))
        for i, chapter in enumerate(CHAPTERS):
            self._draw_row(screen, i, chapter, mouse_pos, dt)
        self.back.update(mouse_pos, dt)
        self.back.draw(screen)

    def _draw_row(self, screen, index: int, chapter, mouse_pos, dt) -> None:
        row, again = self.rows[index], self.again[index]
        row.update(mouse_pos, dt)
        row.set_active(index == self.selected)
        face, _ = row.draw_face(screen)
        left = face.x + 14
        summary_w = face.right - left - _STATUS_W
        draw_text(screen, f"{index + 1}. {chapter.title}", C_TEXT_BRIGHT, HEADING, summary_w,
                  midleft=(left, face.y + 15))
        for i, line in enumerate(wrap_text(chapter.summary, summary_w, text_width)[:2]):
            draw_text(screen, line, C_TEXT, midleft=(left, face.y + 35 + 16 * i))
        step = self.resume_step(index)
        if step:
            status, color = f"Reprendre à l'étape {step + 1}/{len(chapter.steps)}", C_GOLD
        elif chapter.id in self._progress["done"]:
            status, color = "Terminé", C_GREEN
        else:
            status, color = f"{len(chapter.steps)} étapes", C_TEXT_DIM
        draw_text(screen, status, color, max_width=_STATUS_W - 10,
                  midright=(face.right - 12, face.y + 15))
        if step:
            again.update(mouse_pos, dt)
            again.draw(screen)
