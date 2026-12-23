"""
Aide consultable en jeu : un thème par onglet, à gauche, et sa page à droite (touche H).

Comme les autres grands panneaux, elle bloque la carte tant qu'elle est ouverte et n'est
redessinée que si l'onglet, le survol ou la fenêtre changent.
"""

import pygame

from ui.fonts import HEADING, TEXT, draw_text, text_width
from ui.frames import panel_image
from ui.help_content import Keys, Table, help_pages
from ui.notifications import wrap_text
from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
)
from ui.widgets import button_face, keycap, keycap_width, small_button

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (900, 560)
_PAD = 14
_HEAD_H = 42
_TABS_W = 124
_TAB_H = 30
_CLOSE = 24
_LINE_H = 18
_GAP = 8  # entre deux paragraphes
_ROW_H = 23
_BULLET = 12


class HelpPanel:
    """Grand panneau posé sur la carte."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.page = 0  # onglet choisi, retrouvé à la prochaine ouverture
        self.pages = []
        self._bounds = None
        self._drawn_key = self._surface = None

    def toggle(self, state) -> None:
        """Ouvre l'aide, avec les chiffres de cette partie, ou la ferme."""
        self.visible = not self.visible
        if self.visible:
            self.pages = help_pages(state)
            self._drawn_key = None

    def close(self) -> None:
        self.visible = False

    def set_bounds(self, bounds) -> None:
        """Centre le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds == self._bounds:
            return
        self._bounds, self._drawn_key = bounds, None
        left, top, right, bottom = bounds
        self.rect = pygame.Rect(0, 0, min(_MAX_SIZE[0], right - left - 2 * _MARGIN),
                                min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN))
        self.rect.center = (left + right) // 2, (top + bottom) // 2

    # ---------- Souris ----------

    def contains(self, pos) -> bool:
        """Le panneau est ouvert et recouvre ce point."""
        return self.visible and self.rect.collidepoint(pos)

    def _close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.width - _CLOSE - _PAD, 11, _CLOSE, _CLOSE)

    def _tab_rect(self, index: int) -> pygame.Rect:
        # Les onglets se serrent quand la fenêtre est basse
        step = min(_TAB_H, (self.rect.height - _HEAD_H - _PAD // 2) // max(1, len(self.pages)))
        return pygame.Rect(_PAD, _HEAD_H + index * step, _TABS_W, step - 3)

    def tab_rect(self, index: int) -> pygame.Rect:
        """Emprise d'un onglet à l'écran."""
        return self._tab_rect(index).move(self.rect.topleft)

    def zone_at(self, pos):
        """« close », le numéro d'un onglet, ou None."""
        if not self.contains(pos):
            return None
        local = pos[0] - self.rect.x, pos[1] - self.rect.y
        if self._close_rect().collidepoint(local):
            return "close"
        return next((
            i for i in range(len(self.pages)) if self._tab_rect(i).collidepoint(local)
        ), None)

    def click(self, pos) -> None:
        zone = self.zone_at(pos)
        if zone == "close":
            self.close()
        elif zone is not None:
            self.page = zone

    def scroll(self, notches: float) -> None:
        """Passe à l'onglet voisin."""
        self.page = max(0, min(self.page - (1 if notches > 0 else -1), len(self.pages) - 1))

    # ---------- Dessin ----------

    def draw(self, screen, mouse_pos) -> None:
        if not self.visible:
            return
        hovered = self.zone_at(mouse_pos)
        key = (self.page, hovered)
        if key != self._drawn_key:
            self._surface, self._drawn_key = self._build(hovered), key
        screen.blit(self._surface, self.rect)

    def content_rect(self) -> pygame.Rect:
        """Place d'une page, relative au panneau."""
        x = 2 * _PAD + _TABS_W
        return pygame.Rect(x, _HEAD_H, self.rect.width - x - _PAD, self.rect.height - _HEAD_H - _PAD)

    def _build(self, hovered):
        surface = panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        page = self.pages[self.page]
        draw_text(surface, "Aide", C_TEXT_BRIGHT, HEADING, midleft=(_PAD + 2, 23))
        area = self.content_rect()
        draw_text(surface, page.title, C_GOLD, HEADING, midleft=(area.x, 23))
        small_button(surface, self._close_rect(), "cross", hovered == "close")
        for i, other in enumerate(self.pages):
            face, color = button_face(surface, self._tab_rect(i), float(hovered == i),
                                      active=i == self.page)
            draw_text(surface, other.title, color, max_width=face.width - 12,
                      midleft=(face.x + 7, face.centery))
        self.draw_page(surface, page, area)
        return surface

    @staticmethod
    def draw_page(surface, page, area) -> int:
        """Écrit une page dans `area`. Rend l'ordonnée où elle finit."""
        y = area.y + 2
        for block in page.blocks:
            if isinstance(block, Table):
                y = _draw_table(surface, block, area, y)
            elif isinstance(block, Keys):
                y = _draw_keys(surface, block, area, y)
            else:
                pygame.draw.rect(surface, C_GOLD, (area.x, y + 7, 4, 4))
                for line in wrap_text(block, area.width - _BULLET, text_width):
                    draw_text(surface, line, C_TEXT, midleft=(area.x + _BULLET, y + _LINE_H // 2))
                    y += _LINE_H
            y += _GAP
        return y - _GAP


def _draw_table(surface, table, area, y: int) -> int:
    for i, row in enumerate(table.rows):
        line = pygame.Rect(area.x, y, area.width, _ROW_H)
        if i % 2:
            pygame.draw.rect(surface, C_PANEL_BG, line)
        x = area.x + 6
        for text, share in zip(row, table.widths):
            width = int(share * (area.width - 6))
            color = C_GOLD if i == 0 else C_TEXT_BRIGHT if x == area.x + 6 else C_TEXT
            draw_text(surface, text, color, max_width=width - 6, midleft=(x, line.centery))
            x += width
        y += _ROW_H
    pygame.draw.line(surface, C_BORDER, (area.x, y), (area.right - 1, y))
    return y + 1


def _draw_keys(surface, keys, area, y: int) -> int:
    """Raccourcis sur deux colonnes si la largeur le permet."""
    pairs = [hint.split(" : ", 1) for hint in keys.hints]
    for count in (2, 1):
        rows = -(-len(pairs) // count)
        columns = [pairs[i:i + rows] for i in range(0, len(pairs), rows)]
        sides = [max(keycap_width(key) for key, _ in column) + 8 for column in columns]
        widths = [side + max(text_width(action, TEXT) for _, action in column)
                  for side, column in zip(sides, columns)]
        spare = area.width - sum(widths)
        if spare >= 12 * (count - 1):
            break
    x = area.x
    for column, side, width in zip(columns, sides, widths):
        for i, (key, action) in enumerate(column):
            middle = y + i * _ROW_H + _ROW_H // 2
            keycap(surface, key, midleft=(x, middle))
            draw_text(surface, action[0].upper() + action[1:], C_TEXT, midleft=(x + side, middle))
        x += width + min(40, spare)
    draw_text(surface, "Molette ou onglets : changer de page.", C_TEXT_DIM,
              midleft=(area.x, y + rows * _ROW_H + 14))
    return y + rows * _ROW_H + 24
