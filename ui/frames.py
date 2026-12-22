"""Cadres à coins en laiton et reliefs en pixels de l'interface."""

import pygame

from ui.palette import C_BORDER, C_GOLD, C_PANEL_BG

SHADOW = (8, 12, 21)


def panel(surface, rect, bg=C_PANEL_BG, border=C_BORDER, accent=C_GOLD):
    """Double filet et équerres aux coins, entièrement dans la zone cliquable."""
    pygame.draw.rect(surface, bg, rect)
    pygame.draw.rect(surface, SHADOW, rect, 2)
    inner = rect.inflate(-4, -4)
    pygame.draw.rect(surface, border, inner, 1)
    for x, dx in ((inner.left, 1), (inner.right - 1, -1)):
        for y, dy in ((inner.top, 1), (inner.bottom - 1, -1)):
            pygame.draw.line(surface, accent, (x, y), (x + dx * 7, y))
            pygame.draw.line(surface, accent, (x, y), (x, y + dy * 7))
            pygame.draw.rect(surface, accent, (x + dx * 2 - 1, y + dy * 2 - 1, 2, 2))
