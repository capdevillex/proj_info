"""
Chargement des sprites : emprise commune et repli quand une image manque.

Les images d'origine ont des dimensions et des marges très différentes. Elles sont
recadrées sur leur contenu, mises à l'échelle sans déformation puis centrées dans un
carré commun. Les fichiers ne sont jamais réécrits.
"""

from pathlib import Path

import pygame

SPRITE_SIZE = 256  # côté du carré commun, en pixels
VISIBLE_ALPHA = 32  # en dessous, un pixel compte comme une marge (ombres et halos résiduels)

_FRAME_BG = (24, 32, 48)
_FRAME_BORDER = (210, 175, 90)
_FRAME_TEXT = (225, 240, 255)

_WARNING_BG = (240, 150, 40)
_WARNING_FG = (30, 18, 8)


def fit_in_square(width: int, height: int, size: int) -> tuple[int, int, int, int]:
    """Retourne (x, y, largeur, hauteur) de l'image mise à l'échelle et centrée.

    Les proportions sont conservées et le plus grand côté occupe tout le carré.
    """
    ratio = size / max(width, height, 1)
    new_w = max(1, round(width * ratio))
    new_h = max(1, round(height * ratio))
    return (size - new_w) // 2, (size - new_h) // 2, new_w, new_h


def initials(label: str) -> str:
    """Deux lettres identifiant un type sans image : « Hôtel de ville » -> « HD »."""
    words = label.replace("_", " ").split()
    if not words:
        return "?"
    letters = words[0][:2] if len(words) == 1 else words[0][0] + words[1][0]
    return letters.upper()


def crop_alpha(surface):
    """Recadre une surface SRCALPHA à son contenu non-transparent."""
    rect = surface.get_bounding_rect(min_alpha=VISIBLE_ALPHA)
    return surface.subsurface(rect).copy()


def resize(surface, size: tuple[int, int]):
    """Redimensionne : lissé en réduction, pixels nets en agrandissement (pixel art)."""
    if size[0] < surface.get_width():
        return pygame.transform.smoothscale(surface, size)
    return pygame.transform.scale(surface, size)


def normalize_sprite(surface, size: int = SPRITE_SIZE):
    """Ramène une image à l'emprise commune, sans déformation."""
    cropped = crop_alpha(surface)
    x, y, width, height = fit_in_square(*cropped.get_size(), size)
    square = pygame.Surface((size, size), pygame.SRCALPHA)
    square.blit(resize(cropped, (width, height)), (x, y))
    return square


def placeholder_sprite(label: str, size: int = SPRITE_SIZE):
    """Repli lisible pour un type sans image : ses initiales dans un cadre."""
    square = pygame.Surface((size, size), pygame.SRCALPHA)
    frame = square.get_rect().inflate(-size // 8, -size // 8)
    pygame.draw.rect(square, _FRAME_BG, frame, border_radius=size // 8)
    pygame.draw.rect(square, _FRAME_BORDER, frame, max(1, size // 20), border_radius=size // 8)
    font = pygame.font.SysFont("consolas,monospace", size // 2, bold=True)
    text = font.render(initials(label), True, _FRAME_TEXT)
    square.blit(text, text.get_rect(center=frame.center))
    return square


def supply_warning_icon(size: int):
    """Icône « hors ravitaillement » : un point d'exclamation dans un triangle orange."""
    scale = 4  # dessinée en grand puis réduite, pour lisser les bords
    big = size * scale
    icon = pygame.Surface((big, big), pygame.SRCALPHA)
    corners = [(big // 2, 0), (big - 1, big - 1), (0, big - 1)]
    pygame.draw.polygon(icon, _WARNING_FG, corners)
    inner = [(big * 0.5, big * 0.2), (big * 0.86, big * 0.91), (big * 0.14, big * 0.91)]
    pygame.draw.polygon(icon, _WARNING_BG, inner)
    pygame.draw.rect(icon, _WARNING_FG, (big * 0.44, big * 0.4, big * 0.12, big * 0.27))
    pygame.draw.rect(icon, _WARNING_FG, (big * 0.44, big * 0.73, big * 0.12, big * 0.11))
    return pygame.transform.smoothscale(icon, (size, size))


def load_sprite(path: Path | None, label: str):
    """Charge un sprite à l'emprise commune, ou son repli si l'image est absente."""
    if path is not None:
        try:
            return normalize_sprite(pygame.image.load(path).convert_alpha())
        except (FileNotFoundError, pygame.error) as error:
            print(f"Image de « {label} » indisponible : {error}")
    return placeholder_sprite(label)
