"""
Dessin des animations : petits effets en pixel art et sprites écrasés, penchés ou agrandis.

Chaque transformation est arrondie à un palier puis gardée dans un cache borné en octets :
une image déjà vue n'est jamais recalculée. Voir ui/animation.py pour les mouvements.
"""

from collections import OrderedDict
from functools import lru_cache

import pygame

_CACHE_BYTES = 32_000_000
_ANGLE_STEP = 10  # degrés
_SQUASH_STEP = 0.08
_SCALE_STEP = 0.125
_DETAIL = 3  # agrandissement auquel les rotations sont faites, avant le plus proche voisin

_INK = (23, 23, 23)
_LETTERS = {".": None, "#": _INK, "w": (250, 250, 250), "g": (176, 180, 196),
            "b": (146, 98, 54), "r": (216, 60, 52), "d": (70, 72, 84)}

# Dessins par lettre ; « c » prend la couleur de l'effet
_PATTERNS = {
    "star": ("...#...", "..#c#..", "###c###", "#ccccc#", ".#ccc#.", "#cc#cc#", ".##.##."),
    "puff": (".ccc.", "ccccc", "ccccc", "ccccc", ".ccc."),
    "drop": (".c.", "ccc", "ccc", ".c."),
    "confetti": ("cc", "cc", "cc"),
    "ball": (".####.", "#dddd#", "#dwdd#", "#dddd#", "#dddd#", ".####."),
    "arrow": ("...#...", "..#g#..", ".#gwg#.", "#######", "..#b#..", "..#b#..", "..#b#..",
              "..#b#..", "..#b#..", ".#rbr#.", "#rrbrr#", "#r#b#r#", ".#.#.#."),
    "bomb": ("..###..", ".#ddd#.", "#ddwdd#", "#ddddd#", "#ddddd#", ".#ddd#.", "..#d#..",
             ".#r#r#.", "#rr#rr#", ".##.##."),
    "ghost": ("...####...", ".##wwww##.", ".#wwwwww#.", "#ww#ww#ww#", "#ww#ww#ww#", "#wwwwwwww#",
              "#www##www#", "#www##www#", "#wwwwwwww#", "#wwwwwwww#", "#w#ww#ww##", ".#.##.##.."),
}


@lru_cache(maxsize=256)
def effect_image(name: str, color: tuple):
    """Dessin d'un effet à sa taille d'origine ; « !texte » donne une onomatopée, « !+10 » un gain."""
    if name.startswith("!"):
        return _word_image(name[1:] if name.startswith("!+") else name[1:] + " !", color)
    rows = _PATTERNS[name]
    image = pygame.Surface((len(rows[0]), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, letter in enumerate(row):
            pixel = color if letter == "c" else _LETTERS[letter]
            if pixel is not None:
                image.set_at((x, y), pixel)
    return image


def _word_image(text: str, color):
    """Texte en gros pixels, cerné de noir."""
    font = pygame.font.Font(None, 14)
    ink, fill = font.render(text, False, _INK), font.render(text, False, color)
    image = pygame.Surface((ink.get_width() + 2, ink.get_height() + 2), pygame.SRCALPHA)
    for x in range(3):
        for y in range(3):
            image.blit(ink, (x, y))
    image.blit(fill, (1, 1))
    return image


class TransformCache:
    """Sprites transformés, les moins récents étant oubliés au-delà de `limit` octets."""

    def __init__(self, limit: int = _CACHE_BYTES):
        self._limit = limit
        self._images = OrderedDict()
        self.bytes = 0

    def get(self, source, factor: int, squash=0.0, angle=0.0, scale=1.0, flip=False, flash=False):
        """
        Transforme une image à sa taille d'origine.

        Args:
            source: image partagée et jamais modifiée (son identité sert de clé)
            factor: agrandissement entier de la carte
            squash: part de la hauteur écrasée, négative pour un étirement

        Returns:
            (image, hauteur à l'écran avant rotation, pour garder les pieds au sol)
        """
        squash, scale = round(squash / _SQUASH_STEP), max(1, round(scale / _SCALE_STEP))
        angle = round(angle / _ANGLE_STEP) * _ANGLE_STEP % 360
        key = (source, factor, squash, angle, scale, flip, flash)
        found = self._images.get(key)
        if found is not None:
            self._images.move_to_end(key)
            return found
        found = self._transform(source, factor, squash * _SQUASH_STEP, angle,
                                scale * _SCALE_STEP, flip, flash)
        self._images[key] = found
        self.bytes += _size(found[0])
        while self.bytes > self._limit and len(self._images) > 1:
            self.bytes -= _size(self._images.popitem(last=False)[1][0])
        return found

    @staticmethod
    def _transform(source, factor, squash, angle, scale, flip, flash):
        width = source.get_width() * scale * (1 + 0.8 * squash)
        height = source.get_height() * scale * (1 - squash)
        image = pygame.transform.flip(source, True, False) if flip else source
        if flash:
            image = image.copy()
            image.fill((170, 170, 170), special_flags=pygame.BLEND_RGB_ADD)
        detail = min(factor, _DETAIL) if angle else factor
        image = pygame.transform.scale(
            image, (max(1, round(width * detail)), max(1, round(height * detail)))
        )
        if angle:
            image = pygame.transform.rotate(image, angle)
            if detail != factor:
                ratio = factor / detail
                image = pygame.transform.scale(
                    image, tuple(max(1, round(side * ratio)) for side in image.get_size())
                )
        return image, max(1, round(height * factor))


def _size(image) -> int:
    return image.get_pitch() * image.get_height()
