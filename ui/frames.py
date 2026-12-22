"""
Matières de l'interface : panneaux de bois cerclés de laiton et feuilles de parchemin.

Le bois porte ce que l'on commande, le parchemin ce qui renseigne. Les images sont gardées
en cache par taille : dessiner un panneau à chaque image ne coûte qu'une copie.
"""

from functools import lru_cache
from random import Random

import pygame

from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_PANEL_BG, PARCHMENT, PARCHMENT_EDGE, SHADOW, mix,
)

_NOTCH = 2  # côté du coin manquant, qui arrondit les cadres à la façon du pixel art
_PLANK_H = 58  # hauteur d'une planche
RAIL = 4  # épaisseur des baguettes de laiton


def notched(surface, color, rect, notch: int = _NOTCH) -> None:
    """Rectangle plein aux coins entaillés."""
    pygame.draw.rect(surface, color, rect.inflate(-2 * notch, 0))
    pygame.draw.rect(surface, color, rect.inflate(0, -2 * notch))


def wood(surface, rect, color=C_PANEL_BG, planks=False) -> None:
    """Bois veiné avec assez de retenue pour ne pas gêner la lecture, en planches ou d'un bloc."""
    rng = Random(7)
    pygame.draw.rect(surface, color, rect)
    light, dark = mix(color, C_BORDER, 0.13), mix(color, SHADOW, 0.2)
    for _ in range(rect.width * rect.height // 1100):
        x, y = rng.randrange(rect.width), rng.randrange(rect.height)
        length = min(rng.randint(8, 46), rect.width - x)
        pygame.draw.line(surface, rng.choice((light, dark)),
                         (rect.x + x, rect.y + y), (rect.x + x + length - 1, rect.y + y))
    joints = range(rect.y + _PLANK_H, rect.bottom - _PLANK_H // 3, _PLANK_H) if planks else ()
    for y in joints:
        pygame.draw.line(surface, mix(color, SHADOW, 0.55), (rect.x, y), (rect.right - 1, y))
        pygame.draw.line(surface, light, (rect.x, y + 1), (rect.right - 1, y + 1))


def rail(surface, rect) -> None:
    """Baguette de laiton au bord d'une zone fixe, éclairée en haut ou à gauche."""
    pygame.draw.rect(surface, SHADOW, rect)
    inner = rect.inflate(0, -2) if rect.width > rect.height else rect.inflate(-2, 0)
    pygame.draw.rect(surface, C_BORDER, inner)
    if rect.width > rect.height:
        pygame.draw.line(surface, C_BORDER_LIT, inner.topleft, (inner.right - 1, inner.y))
    else:
        pygame.draw.line(surface, C_BORDER_LIT, inner.topleft, (inner.x, inner.bottom - 1))


@lru_cache(maxsize=48)
def panel_image(size, bg, border, accent):
    """Panneau de bois : contour sombre, filet de laiton et rivets aux coins."""
    image = pygame.Surface(size, pygame.SRCALPHA)
    rect = image.get_rect()
    notched(image, SHADOW, rect)
    notched(image, border, rect.inflate(-4, -4))
    notched(image, mix(border, SHADOW, 0.45), rect.inflate(-6, -6).move(1, 1))
    wood(image, rect.inflate(-8, -8), bg)
    for x in (4, rect.right - 9):
        for y in (4, rect.bottom - 9):
            pygame.draw.rect(image, SHADOW, (x, y, 5, 5))
            pygame.draw.rect(image, accent, (x, y, 4, 4))
            pygame.draw.rect(image, mix(accent, (255, 255, 255), 0.55), (x, y, 2, 2))
    return image


def panel(surface, rect, bg=C_PANEL_BG, border=C_BORDER_LIT, accent=C_GOLD) -> None:
    """Dessine un panneau de bois, entièrement dans la zone cliquable."""
    surface.blit(panel_image(tuple(rect.size), bg, border, accent), rect)


def parchment(size):
    """Nouvelle feuille de parchemin de cette taille, sur laquelle écrire."""
    image = pygame.Surface(size, pygame.SRCALPHA)
    rect = image.get_rect()
    notched(image, SHADOW, rect)
    notched(image, PARCHMENT_EDGE, rect.inflate(-4, -4))
    sheet = rect.inflate(-8, -8)
    pygame.draw.rect(image, PARCHMENT, sheet)
    rng = Random(3)
    spots = (mix(PARCHMENT, PARCHMENT_EDGE, 0.3), mix(PARCHMENT, (255, 255, 255), 0.3))
    for _ in range(sheet.width * sheet.height // 700):
        x, y = rng.randrange(sheet.x, sheet.right - 2), rng.randrange(sheet.y, sheet.bottom)
        pygame.draw.line(image, rng.choice(spots), (x, y), (x + rng.randint(0, 2), y))
    return image
