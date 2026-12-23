"""
Outils de dessin des effets d'événements (voir ui/event_effects.py) : repères de la carte,
images agrandies en cache, ombres posées sur des tuiles.
"""

import math
from dataclasses import dataclass

import numpy as np
import pygame

from ui import event_art
from ui.terrain import PIXELS_PER_CELL
from ui.world_image import neighbour_differs

_CACHE_LIMIT = 400  # images agrandies gardées
_STEPS = 12  # paliers d'intensité des teintes


@dataclass(frozen=True)
class Painter:
    """Dessin d'une phase d'un événement : sous les unités, puis par-dessus elles."""

    duration: float
    ground: object = None
    sky: object = None
    sound: tuple = ()  # (nom, atténuation), voir ui/audio.py


def noise(index: int, salt: int = 0) -> float:
    """Désordre reproductible entre 0 et 1, sans générateur aléatoire."""
    value = math.sin(index * 12.9898 + salt * 78.233) * 43758.5453
    return value - math.floor(value)


def clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


class Brush:
    """Dessine en pixels de l'image du monde sur la vue courante."""

    def __init__(self):
        self._cache: dict = {}
        self._shades: dict = {}  # (tuiles, couleur) -> ombre préparée
        self.screen = self.view = self.state = self.world = None
        self.factor = 1
        self.visible: list = []  # tuiles visibles de la scène en cours
        self.time = 0.0  # horloge des boucles

    def forget(self) -> None:
        """Oublie les images préparées, qui dépendent de la carte."""
        self._cache.clear()
        self._shades.clear()

    def shade(self, tiles, color: tuple, strength: float) -> None:
        """Teinte des tuiles en la multipliant : assombrit ou ternit, bord tramé."""
        self._tint(tiles, color, strength, pygame.BLEND_RGB_MULT)

    def glow(self, tiles, color: tuple, strength: float) -> None:
        """Lueur sur des tuiles, par addition."""
        self._tint(tiles, color, strength, pygame.BLEND_RGB_ADD)

    def _tint(self, tiles, color: tuple, strength: float, blend: int) -> None:
        # Par paliers : l'image agrandie n'est refaite que s'il change, ou si la vue change.
        # Une fusion sans canal alpha reste rapide même quand elle couvre tout l'écran.
        step = round(_STEPS * clamp(strength))
        if not step or not tiles:
            return
        key = (frozenset(tiles), color, blend, id(self.world.ids))
        entry = self._shades.get(key)
        if entry is None:
            if len(self._shades) >= 40:
                self._shades.clear()
            entry = self._shades[key] = [*self._mask(tiles), None, None, None]
        mask, origin, seen, scaled, position = entry
        if seen != (self.view.key, step):
            scaled = position = None
            placement = self.view.place(mask.shape[::-1], origin)
            if placement is not None:
                source, position, size = placement
                neutral = (255, 255, 255) if blend == pygame.BLEND_RGB_MULT else (0, 0, 0)
                tint = tuple(round(n + (c - n) * step / _STEPS) for n, c in zip(neutral, color))
                part = mask[source.top : source.bottom, source.left : source.right]
                surface = pygame.Surface(source.size)
                surface.fill(neutral)
                pixels = pygame.surfarray.pixels3d(surface)
                pixels[part.T] = tint
                del pixels  # rend la surface à pygame
                scaled = pygame.transform.scale(surface, size)
            entry[2:] = (self.view.key, step), scaled, position
        if scaled is not None:
            self.screen.blit(scaled, position, special_flags=blend)

    def _mask(self, tiles):
        """Pixels de ces tuiles dans le rectangle qui les contient, et la position de celui-ci."""
        ids = self.world.ids
        cells = [cell for t in tiles for cell in self.state.map.tiles[t].cells]
        size = PIXELS_PER_CELL
        left, top = (max(0, min(c[i] for c in cells) - 1) * size for i in (0, 1))
        right, bottom = ((max(c[i] for c in cells) + 2) * size for i in (0, 1))
        inside = np.isin(ids[top:bottom, left:right], list(tiles))
        rim = neighbour_differs(inside) & inside
        rim |= neighbour_differs(rim) & inside
        rows, columns = np.ogrid[: inside.shape[0], : inside.shape[1]]
        inside &= ~(rim & ((rows + columns) % 2 == 0))
        return inside, (left, top)

    def point(self, wx: float, wy: float) -> tuple:
        view = self.view
        return (view.area.x + (wx - view.left) * view.scale,
                view.area.y + (wy - view.top) * view.scale)

    def center(self, tile_id: int) -> tuple:
        x, y = self.state.map.tiles[tile_id].center
        return x * PIXELS_PER_CELL, y * PIXELS_PER_CELL

    def spot(self, tile_id: int, index: int, salt: int = 0) -> tuple:
        """Point d'une tuile, toujours le même pour un même rang."""
        cells = self.state.map.tiles[tile_id].cells
        x, y = cells[int(noise(index, salt + tile_id) * len(cells)) % len(cells)]
        return ((x + noise(index, salt + 1)) * PIXELS_PER_CELL,
                (y + noise(index, salt + 2)) * PIXELS_PER_CELL)

    def scaled(self, source, key):
        """Image agrandie du facteur courant, gardée en cache sous `key`."""
        key = (key, self.factor)
        image = self._cache.get(key)
        if image is None:
            if len(self._cache) >= _CACHE_LIMIT:
                self._cache.clear()
            image = self._cache[key] = pygame.transform.scale_by(source, self.factor)
        return image

    def draw(self, source, key, wx, wy, alpha=1.0, anchor="center") -> None:
        """Pose une image du monde ; `anchor` est le point du rectangle mis en (wx, wy)."""
        alpha = round(255 * clamp(alpha))
        if not alpha:
            return
        x, y = self.point(wx, wy)
        image = self.scaled(source, key)
        rect = image.get_rect(**{anchor: (round(x), round(y))})
        if rect.colliderect(self.view.area):
            image.set_alpha(alpha)
            self.screen.blit(image, rect)

    def art(self, name, wx, wy, alpha=1.0, anchor="center") -> None:
        self.draw(event_art.art(name), name, wx, wy, alpha, anchor)
