"""Ports et routes maritimes sur la carte : où les placer, et dessin du tracé en cache."""

import math

import pygame

from core.memory import known_state
from core.systems.sea_routes import SeaRoute, all_sea_routes, cut_routes, sea_routes_from
from ui.view_mode import is_tile_known, is_tile_visible

# Du dessous vers le dessus : (couleur, largeur en cellules de la carte)
_LAYERS = (((18, 44, 84), 1.25), ((250, 246, 226), 0.75))
_DASH, _GAP = 1.5, 1.25  # longueurs en cellules : une tuile en fait environ 6
# Liaison coupée : points espacés et croix
_CUT_LAYERS = (((18, 44, 84), 1.25), ((255, 150, 120), 0.75))
_DOT_STEP = 2.5
_CROSS = 1.5  # demi-largeur de la croix, en cellules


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


def known_routes(state, port: int | None = None) -> list[tuple[SeaRoute, bool]]:
    """Liaisons que le joueur connaît, toutes ou celles d'un port : [(liaison, coupée)].

    Il sait toujours si les siennes sont coupées, mais les navires qui bloquent (route.blockers)
    et le détour qu'ils imposent ne sont que ceux qu'il voit. La liaison d'un autre royaume lui
    semble donc ouverte tant qu'aucun bloqueur n'est en vue.
    """
    state = known_state(state)

    def sees(tile_id):
        return is_tile_visible(state, tile_id)

    routes = all_sea_routes(state, sees) if port is None else sea_routes_from(state, port, sees)
    routes = [route for route in routes if is_route_known(state, route)]
    if not routes:
        return []
    cut = {
        frozenset(route.ports) for route in cut_routes(state)
        if route.cities[0].owner == state.current_player
    }
    return [(route, bool(route.blockers) or frozenset(route.ports) in cut) for route in routes]


def lane_of(state, route: SeaRoute, place_of) -> tuple:
    """Ligne brisée d'une liaison, d'un port à l'autre par les tuiles d'eau.

    `place_of` donne la position d'un port d'après sa tuile (voir port_place).
    """
    tiles = state.map.tiles
    start, end = (place_of(tiles[port])[0] for port in route.ports)
    return (start, *(tiles[t].center for t in route.water), end)


def sea_lanes(state, place_of) -> tuple[list[tuple], list[tuple]]:
    """Tracés des liaisons connues : (ouvertes, coupées)."""
    lanes = [], []
    for route, cut in known_routes(state):
        lanes[cut].append(lane_of(state, route, place_of))
    return lanes


def _middle(lane: tuple) -> tuple:
    """Milieu d'une ligne brisée."""
    left = sum(math.dist(a, b) for a, b in zip(lane, lane[1:])) / 2
    for a, b in zip(lane, lane[1:]):
        length = math.dist(a, b)
        if left <= length:
            return tuple(p + (q - p) * left / (length or 1) for p, q in zip(a, b))
        left -= length
    return lane[-1]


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


def draw_cut_lanes(surface, lanes: list[tuple], cell_size: float) -> None:
    """Dessine les liaisons coupées : des points espacés, et une croix au milieu.

    La croix ne montre pas où est le navire, que le joueur ne voit peut-être pas.
    """
    dots = set()
    for lane in lanes:
        for start, end in zip(lane, lane[1:]):
            count = max(1, round(math.dist(start, end) / _DOT_STEP))
            dots.update(
                tuple(round((a + (b - a) * (i + 0.5) / count) * cell_size) for a, b in zip(start, end))
                for i in range(count)
            )
    crosses = [_middle(lane) for lane in lanes]
    for color, width in _CUT_LAYERS:
        width_px = max(1, round(width * cell_size))
        for dot in sorted(dots):
            pygame.draw.circle(surface, color, dot, max(1, width_px // 2))
        for x, y in crosses:
            for side in (-1, 1):
                ends = [((x - k * _CROSS) * cell_size, (y - k * side * _CROSS) * cell_size)
                        for k in (-1, 1)]
                pygame.draw.line(surface, color, *ends, width_px)
