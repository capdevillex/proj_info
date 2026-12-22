"""Ports et routes maritimes sur la carte : où les placer, et dessin du tracé en cache."""

import math

import pygame

from core.systems.sea_routes import SeaRoute, sea_routes
from ui.view_mode import is_tile_known

# Du dessous vers le dessus : (couleur, largeur en cellules de la carte)
_LAYERS = (((18, 44, 84), 1.25), ((250, 246, 226), 0.75))
_DASH, _GAP = 1.5, 1.25  # longueurs en cellules : une tuile en fait environ 6


def is_route_known(state, route: SeaRoute) -> bool:
    """Le joueur connaît ses routes maritimes, et celles dont il a découvert tout le trajet."""
    return route.cities[0].owner == state.current_player or all(
        is_tile_known(state, tile_id) for tile_id in route.tile_ids
    )


def port_place(tiles, tile) -> tuple[tuple[float, float], str]:
    """Position d'un port sur le rivage de sa tuile, en cellules, et côté de son ponton.

    Elle ne dépend que de la carte : à garder en mémoire, car les tuiles d'eau sont grandes.
    """
    center_x, center_y = tile.center
    places = []
    for n in sorted(tile.neighbors):
        if tiles[n].is_water():
            water = set(tiles[n].cells)
            shore = [
                (x + 0.5, y + 0.5) for x, y in tile.cells
                if not water.isdisjoint(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
            ]
            if shore:
                middle = [sum(axis) / len(shore) for axis in zip(*shore)]
                places.append(min(shore, key=lambda cell: math.dist(cell, middle)))
    # Le rivage le plus de côté : le port s'écarte ainsi du bâtiment, et son ponton mène à l'eau
    x, y = max(places, key=lambda p: abs(p[0] - center_x), default=(center_x, center_y))
    return (x, y), "ouest" if x < center_x else "est"


def sea_lanes(state, place_of) -> list[tuple]:
    """Lignes brisées des routes maritimes connues, d'un port à l'autre par les tuiles d'eau.

    `place_of` donne la position d'un port d'après sa tuile (voir port_place).
    """
    tiles = state.map.tiles
    lanes = []
    for route in sea_routes(state):
        if not is_route_known(state, route):
            continue
        start, end = (place_of(tiles[port])[0] for port in route.ports)
        lanes.append((start, *(tiles[t].center for t in route.water), end))
    return lanes


def _dashes(start: tuple, end: tuple) -> list[tuple]:
    """Tirets réguliers le long d'un segment, qui commence et finit par un demi-intervalle."""
    length = math.dist(start, end)
    count = max(1, round(length / (_DASH + _GAP)))

    def at(distance):
        ratio = distance / count
        return tuple(a + (b - a) * ratio for a, b in zip(start, end))

    margin = _GAP / (_DASH + _GAP) / 2
    return [(at(i + margin), at(i + 1 - margin)) for i in range(count)]


def draw_sea_lanes(surface, lanes: list[tuple], cell_size: float) -> None:
    """Dessine les tracés sur une surface où une cellule de la carte mesure `cell_size` pixels."""
    # Des tracés peuvent partager une traversée : la dessiner une fois garde ses tirets nets
    legs = {tuple(sorted(leg)) for lane in lanes for leg in zip(lane, lane[1:])}
    dashes = [
        tuple((round(x * cell_size), round(y * cell_size)) for x, y in dash)
        for leg in sorted(legs) for dash in _dashes(*leg)
    ]
    for color, width in _LAYERS:
        width_px = max(1, round(width * cell_size))
        for start, end in dashes:
            pygame.draw.line(surface, color, start, end, width_px)
            for point in (start, end):
                pygame.draw.circle(surface, color, point, width_px // 2)
