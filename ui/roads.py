"""Tracé des routes : segments entre tuiles voisines, et dessin sur une surface en cache."""

import pygame

from core.systems.movement import Movement
from ui.view_mode import is_tile_known

# Du dessous vers le dessus : (couleur, largeur en cellules de la carte)
_LAYERS = (((62, 44, 28), 1.0), ((214, 182, 132), 0.5))
_STUB_LENGTH = 4.5  # longueur du tronçon d'une route isolée, en cellules (une tuile en fait ~6)


def road_segments(state) -> list[tuple]:
    """Segments (début, fin) des routes connues du joueur, en cellules de la carte.

    Chaque paire de tuiles voisines ayant une route est reliée une seule fois, par les
    centres. Une route sans voisine reçoit un court tronçon, pour rester visible.
    """
    roads = {
        tile.id: tile
        for tile in state.map.tiles.values()
        if Movement.has_road(tile) and not tile.is_water() and is_tile_known(state, tile.id)
    }
    segments = []
    for tile_id, tile in roads.items():
        linked = [n for n in tile.neighbors if n in roads]
        segments += [(tile.center, roads[n].center) for n in sorted(linked) if n > tile_id]
        if not linked:
            x, y = tile.center
            segments.append(((x - _STUB_LENGTH / 2, y), (x + _STUB_LENGTH / 2, y)))
    return segments


def draw_roads(surface, segments: list[tuple], cell_size: float) -> None:
    """Dessine des segments sur une surface où une cellule de la carte mesure `cell_size` pixels."""
    segments = [
        tuple((round(x * cell_size), round(y * cell_size)) for x, y in segment)
        for segment in segments
    ]
    for color, width in _LAYERS:
        width_px = max(1, round(width * cell_size))
        for start, end in segments:
            pygame.draw.line(surface, color, start, end, width_px)
            for point in (start, end):  # jonctions arrondies
                pygame.draw.circle(surface, color, point, width_px // 2)
