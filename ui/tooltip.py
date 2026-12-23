"""
Infobulle réutilisable : délai au survol, placement et dessin.

Le contenu vient de ui/tooltip_content.py. Utilisation, à chaque image :
    tooltip.update(cle_de_l_element_survole, dt)
    if tooltip.visible:
        tooltip.draw(screen, mouse_pos, sections, bounds)
"""

import pygame

from ui.fonts import HEADING, text_image, text_width
from ui.frames import parchment
from ui.notifications import wrap_text
from ui.palette import PARCHMENT_EDGE, ink

HOVER_DELAY = 0.35  # secondes de survol avant l'affichage
_CURSOR_OFFSET = (16, 18)  # décalage par rapport au curseur
_AVOID_GAP = 6  # écart avec l'élément à ne pas recouvrir
_PADDING = 13
_LINE_GAP = -3  # les lignes de la police comptent la place des accents
_SECTION_GAP = 13  # espace entre deux sections, traversé par un trait


def place_tooltip(mouse_pos, size, bounds, avoid_x=None) -> tuple[int, int]:
    """Coin haut gauche d'une infobulle de taille `size` contenue dans `bounds`.

    Placée en bas à droite du curseur, elle bascule de l'autre côté si elle déborde.

    Args:
        mouse_pos: position du curseur (x, y)
        size: dimensions de l'infobulle (largeur, hauteur)
        bounds: zone autorisée (gauche, haut, droite, bas)
        avoid_x: bande horizontale (gauche, droite) à ne pas recouvrir, si la place le permet
    """
    # Pour chaque axe : bord à partir duquel s'étendre après, ou avant si cela déborde
    before = [mouse_pos[axis] - _CURSOR_OFFSET[axis] for axis in (0, 1)]
    after = [mouse_pos[axis] + _CURSOR_OFFSET[axis] for axis in (0, 1)]
    if avoid_x is not None:
        before[0], after[0] = avoid_x[0] - _AVOID_GAP, avoid_x[1] + _AVOID_GAP

    position = []
    for axis in (0, 1):
        low, high = bounds[axis], bounds[axis + 2]
        start = after[axis]
        if start + size[axis] > high:
            start = before[axis] - size[axis]
        position.append(max(low, min(start, high - size[axis])))
    return position[0], position[1]


class Tooltip:
    """Infobulle unique, affichée quand le même élément reste survolé assez longtemps."""

    def __init__(self, delay: float = HOVER_DELAY):
        self._delay = delay
        self._key = None
        self._elapsed = 0.0
        self._cached_sections = None
        self._surface = None

    def update(self, key, dt: float) -> None:
        """Signale l'élément survolé (None si aucun) ; en changer relance le délai."""
        if key != self._key:
            self._key = key
            self._elapsed = 0.0
        else:
            self._elapsed += dt

    @property
    def visible(self) -> bool:
        """True quand le délai de survol est écoulé."""
        return self._key is not None and self._elapsed >= self._delay

    def draw(self, screen, mouse_pos, sections, bounds, avoid_x=None) -> None:
        """Dessine les sections près du curseur, sans sortir de `bounds`."""
        if not sections:
            return
        width = bounds[2] - bounds[0]
        if avoid_x:
            width = max(avoid_x[0] - bounds[0], bounds[2] - avoid_x[1]) - _AVOID_GAP
        # Le texte peut changer de côté ou de largeur lors d'un redimensionnement.
        height = bounds[3] - bounds[1]
        key = (sections, width, height)
        if key != self._cached_sections:
            self._surface = self._build(sections, width, height)
            self._cached_sections = key
        position = place_tooltip(mouse_pos, self._surface.get_size(), bounds, avoid_x)
        screen.blit(self._surface, position)

    def _build(self, sections, max_width, max_height):
        """Écrit les sections à l'encre sur une feuille de parchemin, en deux colonnes s'il le faut."""
        columns = [self._write(sections, max_width - 2 * _PADDING)]
        if len(sections) > 1 and columns[0].get_height() + 2 * _PADDING > max_height:
            half = (max_width - 3 * _PADDING) // 2
            columns = min(
                ([self._write(part, half) for part in (sections[:i], sections[i:])]
                 for i in range(1, len(sections))),
                key=lambda pair: max(column.get_height() for column in pair),
            )
        width = sum(column.get_width() + _PADDING for column in columns) + _PADDING
        surface = parchment((width, max(c.get_height() for c in columns) + 2 * _PADDING))
        x = _PADDING
        for column in columns:
            surface.blit(column, (x, _PADDING))
            x += column.get_width() + _PADDING
        return surface

    @staticmethod
    def _write(sections, max_width):
        """Une colonne de texte, sur fond transparent."""
        blocks = [
            [text_image(section.title, ink(section.title_color), HEADING)]
            + [text_image(line, ink(color))
               for text, color in section.lines
               for line in wrap_text(text.replace("   ", " · "), max_width, text_width)]
            for section in sections
        ]
        width = max(row.get_width() for rows in blocks for row in rows)
        height = _SECTION_GAP * (len(blocks) - 1)
        for rows in blocks:
            height += sum(row.get_height() for row in rows) + _LINE_GAP * (len(rows) - 1)

        surface, y = pygame.Surface((width, height), pygame.SRCALPHA), 0
        for i, rows in enumerate(blocks):
            if i > 0:
                line_y = y + _SECTION_GAP // 2
                pygame.draw.line(surface, PARCHMENT_EDGE, (0, line_y), (width - 1, line_y))
                y += _SECTION_GAP
            for j, row in enumerate(rows):
                if j > 0:
                    y += _LINE_GAP
                surface.blit(row, (0, y))
                y += row.get_height()
        return surface
