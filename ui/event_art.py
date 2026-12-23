"""
Petits dessins en pixel art des effets d'événements (voir ui/event_effects.py).

Tout est à la taille de l'image du monde (un pixel de dessin par pixel de tuile) : l'effet
agrandit ensuite d'un facteur entier, sans flou.
"""

from functools import lru_cache

import pygame

_LETTERS = {".": None, "#": (23, 23, 23)}


@lru_cache(maxsize=None)
def art(name: str):
    """Dessin fixe d'après son nom."""
    rows, colors = _PATTERNS[name]
    image = pygame.Surface((len(rows[0]), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, letter in enumerate(row):
            color = colors.get(letter, _LETTERS.get(letter))
            if color is not None:
                image.set_at((x, y), color)
    return image


_BADGE_BACK = (34, 24, 30)
_BADGE_RIM = (233, 216, 179)


@lru_cache(maxsize=None)
def badge(name: str):
    """Marque fixe : un pictogramme sur une pastille, pour les animations coupées."""
    image = pygame.Surface((13, 13), pygame.SRCALPHA)
    pygame.draw.circle(image, _BADGE_RIM, (6, 6), 6)
    pygame.draw.circle(image, _BADGE_BACK, (6, 6), 5)
    icon = art(f"icon_{name}")
    image.blit(icon, icon.get_rect(center=(6, 6)))
    return image


_PATTERNS = {}


def add(name: str, colors: dict, *rows: str) -> None:
    """Déclare un dessin : une chaîne par ligne, une lettre par pixel, « . » transparent."""
    _PATTERNS[name] = (rows, colors)


# --- Pictogrammes des marques fixes (7 x 7) ---

add("icon_storm", {"c": (176, 190, 214), "y": (255, 224, 110)},
     "..cc...", ".cccc..", "ccccccc", "ccccccc", "..yy...", ".yy....", "..y....")
add("icon_fire", {"r": (226, 82, 44), "y": (255, 214, 90)},
     "...r...", "..rr...", "..rrr.r", ".rryrrr", "rryyyrr", "rryyyrr", ".rryrr.")
add("icon_revolt", {"w": (244, 236, 214), "r": (214, 60, 50), "b": (188, 139, 77)},
     "wwwrwww", "wwwrwww", "wwwwwww", "wwwrwww", "...b...", "...b...", "...b...")
add("icon_unrest", {"y": (255, 214, 90)},
     "..yyy..", "..yyy..", "..yyy..", "...y...", ".......", "..yyy..", "..yyy..")
add("icon_famine", {"b": (190, 150, 96), "o": (140, 106, 62)},
     "..bb...", ".b..b..", ".o..bb.", ".o..obb", ".o...bb", ".o.....", ".o.....")
add("icon_golden_age", {"y": (255, 214, 90), "w": (255, 248, 200)},
     "...y...", "...y...", "..ywy..", "yywwwyy", "..ywy..", ".y...y.", "y.....y")
