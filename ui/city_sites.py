"""
Hachures des tuiles où un colon ne peut pas fonder de ville, à cause d'une ville voisine.

Grises et montantes pour les villes de son royaume, rouges et descendantes pour les autres :
le sens des traits suffit à les distinguer. La règle est celle de core/placement.py.
"""

import math

import numpy as np
import pygame

from core.placement import forbidden_city_sites
from ui.view_mode import is_tile_known
from ui.world_image import neighbour_differs, paint_codes

_PERIOD = 8  # écart entre deux traits, en pixels de l'image du monde
_LINE = 1  # épaisseur d'un trait, suivi d'une ombre d'un pixel
# Codes des pixels : vide, ombre, trait gris, trait rouge
_COLORS = [(0, 0, 0, 0), (14, 14, 20, 110), (222, 222, 228, 225), (240, 48, 40, 240)]
_SHADOW = 1
OWN, FOREIGN = 2, 3


def hatch_codes(kinds, step: int = 1):
    """Code de chaque pixel dans _COLORS.

    Args:
        kinds: par pixel, 0, OWN ou FOREIGN
        step: grossissement des traits, pour une carte affichée en réduction
    """
    rows, columns = np.ogrid[: kinds.shape[0], : kinds.shape[1]]
    codes = np.zeros(kinds.shape, dtype=np.uint8)
    for kind, diagonal in ((OWN, columns + rows), (FOREIGN, columns - rows)):
        inside = kinds == kind
        stripe = diagonal // step % _PERIOD
        codes[inside & (stripe < _LINE)] = kind
        codes[inside & (stripe == _LINE)] = _SHADOW
    rim = neighbour_differs(kinds) & (kinds > 0)
    codes[rim] = kinds[rim]
    return codes


class CitySites:
    """Hachures de la carte, refaites seulement quand les tuiles interdites changent."""

    def __init__(self):
        self._stale = True  # les villes ou les tuiles connues ont pu changer
        self._owner = None
        self._map = None
        self._sites = (set(), set())
        self._image = None  # (surface, position dans l'image du monde), None : à refaire
        self._step = 1
        self._scaled = None  # (vue, surface, position à l'écran)

    def mark_stale(self) -> None:
        """À appeler quand l'état du jeu a pu changer."""
        self._stale = True

    def _refresh(self, state, owner: int) -> None:
        if not self._stale and owner == self._owner:
            return
        sites = forbidden_city_sites(
            state.map, state.cities, owner, lambda tile_id: is_tile_known(state, tile_id)
        )
        if sites != self._sites or state.map is not self._map:
            self._image = None
        self._stale, self._owner, self._map, self._sites = False, owner, state.map, sites

    def _paint(self, ids, step: int) -> None:
        """Dessine les hachures dans le rectangle de l'image du monde qui les contient."""
        kind_of = np.zeros(max(self._map.tiles) + 1, dtype=np.uint8)
        for kind, sites in zip((OWN, FOREIGN), self._sites):
            kind_of[list(sites)] = kind
        kinds = kind_of[ids]
        rows, columns = (np.nonzero(kinds.any(axis=axis))[0] for axis in (1, 0))
        top, left = int(rows[0]), int(columns[0])
        codes = hatch_codes(kinds[top : rows[-1] + 1, left : columns[-1] + 1], step)
        surface = pygame.Surface(codes.shape[::-1], pygame.SRCALPHA)
        paint_codes(surface, codes, _COLORS)
        self._image, self._step, self._scaled = (surface, (left, top)), step, None

    def draw(self, screen, state, ids, view, owner: int) -> None:
        """Dessine les hachures vues par un colon du royaume `owner`.

        Args:
            ids: tuile de chaque pixel de l'image du monde
            view: vue de la carte (ui.renderer.View)
        """
        self._refresh(state, owner)
        if not any(self._sites):
            return
        step = max(1, math.ceil(1 / view.scale))  # garder des traits d'un pixel au moins
        if self._image is None or step != self._step:
            self._paint(ids, step)
        if self._scaled is None or self._scaled[0] != view.key:
            surface, origin = self._image
            placement = view.place(surface.get_size(), origin)
            if placement is None:
                return
            source, position, size = placement
            image = pygame.transform.scale(surface.subsurface(source), size)
            self._scaled = (view.key, image, position)
        _, image, position = self._scaled
        screen.blit(image, position)
