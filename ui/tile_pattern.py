"""Motif dessiné sur un groupe de tuiles de la carte, refait seulement quand il change."""

import math

import numpy as np
import pygame

from ui.world_image import paint_codes


class TilePattern:
    """Motifs posés sur la carte. Les sous-classes choisissent les tuiles et le dessin."""

    COLORS = [(0, 0, 0, 0)]  # couleur RGBA de chaque code

    def __init__(self):
        self._stale = True  # l'état du jeu a pu changer
        self._subject = None  # ce pour quoi les tuiles ont été choisies
        self._map = None
        self._sites = (set(), set())  # tuiles de chaque sorte, dans l'ordre de `kinds()`
        self._image = None  # (surface, position dans l'image du monde), None : à refaire
        self._step = 1
        self._scaled = None  # (vue, surface, position à l'écran)

    def find(self, state, subject) -> tuple:
        """Tuiles à couvrir, un ensemble par sorte de motif."""
        raise NotImplementedError

    def codes(self, kinds, origin, step: int):
        """Code de chaque pixel dans COLORS.

        Args:
            kinds: par pixel, 0 ou le numéro de sorte (à partir de 1)
            origin: position (x, y) du premier pixel dans l'image du monde
            step: grossissement du motif, pour une carte affichée en réduction
        """
        raise NotImplementedError

    def mark_stale(self) -> None:
        """À appeler quand l'état du jeu a pu changer."""
        self._stale = True

    def _refresh(self, state, subject) -> None:
        if not self._stale and subject == self._subject:
            return
        sites = self.find(state, subject)
        if sites != self._sites or state.map is not self._map:
            self._image = None
        self._stale, self._subject, self._map, self._sites = False, subject, state.map, sites

    def _paint(self, ids, step: int) -> None:
        """Dessine le motif dans le rectangle de l'image du monde qui le contient."""
        kind_of = np.zeros(max(self._map.tiles) + 1, dtype=np.uint8)
        for kind, sites in enumerate(self._sites, 1):
            kind_of[list(sites)] = kind
        kinds = kind_of[ids]
        rows, columns = (np.nonzero(kinds.any(axis=axis))[0] for axis in (1, 0))
        top, left = int(rows[0]), int(columns[0])
        window = kinds[top : rows[-1] + 1, left : columns[-1] + 1]
        codes = self.codes(window, (left, top), step)
        surface = pygame.Surface(codes.shape[::-1], pygame.SRCALPHA)
        paint_codes(surface, codes, self.COLORS)
        self._image, self._step, self._scaled = (surface, (left, top)), step, None

    def draw(self, screen, state, ids, view, subject) -> None:
        """Dessine le motif.

        Args:
            ids: tuile de chaque pixel de l'image du monde
            view: vue de la carte (ui.renderer.View)
            subject: ce qui détermine les tuiles, transmis à find()
        """
        self._refresh(state, subject)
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
