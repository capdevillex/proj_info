"""
Chargement des sprites : pixel art, couleurs de royaume et repli quand une image manque.

Les images de img/sprites/ sont à leur taille d'origine, un pixel de sprite valant un pixel
de l'image du monde (voir ui/terrain.py), et ne sont agrandies que par des facteurs entiers.
Elles viennent de tools/build_sprites.py.
"""

from functools import lru_cache
from pathlib import Path

import pygame

SPRITE_DIR = Path(__file__).resolve().parent.parent / "img" / "sprites"
PLACEHOLDER_SIZE = 16  # côté du repli d'une image absente, en pixels

# Teintes réservées aux couleurs de royaume dans les images -> part de clair (>0) ou d'ombre (<0)
TEAM_SHADES = {
    (96, 205, 202): 0.22,
    (78, 188, 185): 0.0,
    (68, 167, 177): -0.14,
    (52, 154, 164): -0.28,
    (33, 140, 150): -0.4,
}

_FRAME_BG = (24, 32, 48)
_FRAME_BORDER = (210, 175, 90)
_FRAME_TEXT = (225, 240, 255)


def initials(label: str) -> str:
    """Deux lettres identifiant un type sans image : « Hôtel de ville » -> « HD »."""
    words = label.replace("_", " ").split()
    if not words:
        return "?"
    letters = words[0][:2] if len(words) == 1 else words[0][0] + words[1][0]
    return letters.upper()


def shade(color, amount: float) -> tuple[int, int, int]:
    """Éclaircit une couleur vers le blanc (amount > 0) ou l'assombrit vers le noir (< 0)."""
    target = 255 if amount > 0 else 0
    return tuple(round(c + (target - c) * abs(amount)) for c in color[:3])


def integer_scale(size: tuple[int, int], box: int) -> int:
    """Plus grand facteur entier (au moins 1) pour qu'une image tienne dans un carré `box`."""
    return max(1, box // max(*size, 1))


def placeholder_sprite(label: str, size: int = PLACEHOLDER_SIZE):
    """Repli lisible pour un type sans image : ses initiales dans un cadre."""
    square = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.rect(square, _FRAME_BG, square.get_rect())
    pygame.draw.rect(square, _FRAME_BORDER, square.get_rect(), 1)
    text = pygame.font.Font(None, size - 2).render(initials(label), False, _FRAME_TEXT)
    square.blit(text, text.get_rect(center=(size // 2, size // 2 + 1)))
    return square


@lru_cache(maxsize=None)
def load_image(name: str, label: str):
    """Image « dossier/fichier » à sa taille d'origine, ou son repli si elle est illisible."""
    try:
        return pygame.image.load(SPRITE_DIR / f"{name}.png").convert_alpha()
    except (FileNotFoundError, pygame.error) as error:
        print(f"Image de « {label} » indisponible : {error}")
        return placeholder_sprite(label)


@lru_cache(maxsize=None)
def team_image(name: str, label: str, color: tuple):
    """Comme load_image(), avec les teintes réservées passées à la couleur d'un royaume."""
    image = load_image(name, label).copy()
    pixels = pygame.PixelArray(image)
    for reserved, amount in TEAM_SHADES.items():
        pixels.replace(reserved, shade(color, amount))
    pixels.close()
    return image


@lru_cache(maxsize=512)
def scaled_team_image(name: str, label: str, color: tuple, factor: int):
    """Image à la couleur d'un royaume, agrandie sans flou d'un facteur entier."""
    return pygame.transform.scale_by(team_image(name, label, color), factor)
