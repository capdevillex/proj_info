"""
Hachures des tuiles où un colon ne peut pas fonder de ville, à cause d'une ville voisine.

Grises et montantes pour les villes de son royaume, rouges et descendantes pour les autres :
le sens des traits suffit à les distinguer. La règle est celle de core/placement.py.
"""

import numpy as np

from core.memory import known_state
from core.placement import forbidden_city_sites
from ui.tile_pattern import TilePattern
from ui.view_mode import is_tile_known
from ui.world_image import neighbour_differs

_PERIOD = 8  # écart entre deux traits, en pixels de l'image du monde
_LINE = 1  # épaisseur d'un trait, suivi d'une ombre d'un pixel
# Codes des pixels : vide, ombre, trait gris, trait rouge
_COLORS = [(0, 0, 0, 0), (14, 14, 20, 110), (222, 222, 228, 225), (240, 48, 40, 240)]
_SHADOW = 1
OWN, FOREIGN = 2, 3  # sortes de hachures, et codes de leurs traits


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


class CitySites(TilePattern):
    """Tuiles interdites à un colon du royaume donné à draw()."""

    COLORS = _COLORS

    def find(self, state, owner: int) -> tuple:
        state = known_state(state)
        return forbidden_city_sites(
            state.map, state.cities, owner, lambda tile_id: is_tile_known(state, tile_id)
        )

    def codes(self, kinds, origin, step: int):
        return hatch_codes(np.where(kinds > 0, kinds + OWN - 1, 0), step)
