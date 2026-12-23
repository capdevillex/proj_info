"""
Tracé des routes : une courbe douce entre chaque paire de tuiles voisines, et son dessin.

Une courbe de Bézier relie les deux centres. En chaque centre, les routes qui se font le plus
face partagent la même tangente : la route traverse la tuile sans angle, et les autres
embranchements la rejoignent. Le tracé ne s'écarte jamais beaucoup de la ligne droite, donc ni
boucle ni dépassement, et il ne dépend que des routes connues : il est toujours le même.
"""

import math
from functools import lru_cache

import pygame

from core.memory import known_state
from core.systems.movement import Movement
from ui.view_mode import is_tile_known

# Du dessous vers le dessus : (couleur, largeur en cellules de la carte)
_LAYERS = (((62, 44, 28), 1.0), ((214, 182, 132), 0.5))
_STUB_LENGTH = 4.5  # longueur du tronçon d'une route isolée, en cellules (une tuile en fait ~6)
_STEPS = 10  # segments droits qui composent une courbe
_HANDLE = 0.36  # longueur d'une tangente, en part de la distance entre les deux centres
_MAX_BEND = math.radians(48)  # écart maximal entre une tangente et la ligne droite
# Poids des quatre points d'une courbe de Bézier, en chaque point intermédiaire
_WEIGHTS = tuple(
    ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
    for t in (i / _STEPS for i in range(1, _STEPS))
)


def _direction(start, end) -> float:
    return math.atan2(end[1] - start[1], end[0] - start[0])


def _difference(angle, other) -> float:
    """Écart signé entre deux directions, entre -pi et pi."""
    return (angle - other + math.pi) % (2 * math.pi) - math.pi


def _tangents(center, others: dict) -> dict:
    """Direction dans laquelle la route quitte un centre, vers chacune de ses voisines.

    Les voisines sont appariées de la paire la plus alignée à la moins alignée ; une paire
    partage une tangente. À un simple coude, les deux routes le sont toujours ; à un
    carrefour, seulement si elles se font à peu près face.
    """
    angles = {key: _direction(center, point) for key, point in others.items()}
    pairs = sorted(
        (abs(_difference(angles[a], angles[b] + math.pi)), a, b)
        for a in angles for b in angles if a < b
    )
    tangents, free = dict(angles), set(angles)
    for bend, a, b in pairs:
        if a in free and b in free and (bend < math.pi / 2 or len(angles) == 2):
            free -= {a, b}
            # Chacune cède la moitié de l'angle qui les sépare d'une ligne droite
            turn = _difference(angles[b] + math.pi, angles[a]) / 2
            turn = max(-_MAX_BEND, min(_MAX_BEND, turn))
            tangents[a], tangents[b] = angles[a] + turn, angles[b] - turn
    return tangents


def _curve(start, end, leaving: float, arriving: float) -> tuple:
    """Points d'une courbe de Bézier qui part dans la direction `leaving` de `start`, et quitte
    `end` dans la direction `arriving`."""
    handle = _HANDLE * math.dist(start, end)
    (ax, ay), (dx, dy) = start, end
    bx, by = ax + handle * math.cos(leaving), ay + handle * math.sin(leaving)
    cx, cy = dx + handle * math.cos(arriving), dy + handle * math.sin(arriving)
    middle = [(a * ax + b * bx + c * cx + d * dx, a * ay + b * by + c * cy + d * dy)
              for a, b, c, d in _WEIGHTS]
    return (start, *middle, end)


def road_paths(state) -> list[tuple]:
    """Tracés des routes connues du joueur : des suites de points, en cellules de la carte.

    Chaque paire de tuiles voisines ayant une route est reliée une seule fois, d'un centre à
    l'autre. Une route sans voisine reçoit un court tronçon, pour rester visible.
    """
    state = known_state(state)
    roads = {
        tile.id: tile
        for tile in state.map.tiles.values()
        if Movement.has_road(tile) and not tile.is_water() and is_tile_known(state, tile.id)
    }
    return list(_trace(tuple(
        (tile_id, tuple(tile.center), tuple(sorted(n for n in tile.neighbors if n in roads)))
        for tile_id, tile in roads.items()
    )))


@lru_cache(maxsize=2)  # la carte est relue après chaque action, les routes changent rarement
def _trace(network: tuple) -> tuple:
    """Courbes d'un réseau : (tuile, centre, voisines reliées) pour chaque tuile routée."""
    centers = {tile_id: center for tile_id, center, _ in network}
    tangents = {
        tile_id: _tangents(center, {n: centers[n] for n in linked})
        for tile_id, center, linked in network
    }
    paths = []
    for tile_id, center, linked in network:
        paths += [
            _curve(center, centers[n], tangents[tile_id][n], tangents[n][tile_id])
            for n in linked if n > tile_id
        ]
        if not linked:
            x, y = center
            paths.append(((x - _STUB_LENGTH / 2, y), (x + _STUB_LENGTH / 2, y)))
    return tuple(paths)


def draw_roads(surface, paths: list[tuple], cell_size: float) -> None:
    """Dessine des tracés sur une surface où une cellule de la carte mesure `cell_size` pixels."""
    paths = [[(round(x * cell_size), round(y * cell_size)) for x, y in path] for path in paths]
    for color, width in _LAYERS:
        width_px = max(1, round(width * cell_size))
        for path in paths:
            for start, end in zip(path, path[1:]):
                pygame.draw.line(surface, color, start, end, width_px)
            for point in path:  # coudes et jonctions arrondis
                pygame.draw.circle(surface, color, point, width_px // 2)
