"""
Textures du terrain : une image de toute la carte, peinte une fois puis seulement agrandie.

Une cellule de la carte y mesure PIXELS_PER_CELL pixels, soit la même finesse que les
sprites. Tout part d'une grille « tuile de chaque pixel » aux contours arrondis, partagée
avec les autres couches (territoires, brouillard, surbrillances) : elles épousent donc
exactement le terrain. L'aléa ne dépend que de la seed et ne touche pas au générateur
global, dont dépendent les règles du jeu.
"""

import numpy as np
import pygame
from scipy import ndimage

from ui.sprites import load_image
from world.biome import Biome
from world.resources import Resource

PIXELS_PER_CELL = 4

# Quatre teintes par biome, de la plus sombre à la plus claire
_SHADES = {
    Biome.BLANK: ((0, 0, 0),) * 4,
    Biome.PLAIN: ((136, 178, 86), (145, 187, 91), (153, 195, 96), (163, 203, 104)),
    Biome.FOREST: ((66, 112, 62), (72, 120, 65), (79, 128, 69), (87, 136, 74)),
    Biome.MOUNTAIN: ((122, 119, 116), (132, 129, 125), (142, 139, 134), (153, 150, 144)),
    Biome.DESERT: ((214, 188, 130), (221, 197, 139), (228, 205, 148), (235, 214, 160)),
    Biome.WATER: ((44, 104, 156), (44, 104, 156), (47, 109, 161), (50, 114, 166)),
}
# Eau près des côtes : (distance maximale à la terre en pixels, couleur)
_SHALLOWS = (
    (1.5, (222, 240, 232)), (4.5, (116, 196, 202)), (9, (84, 166, 194)), (16, (62, 134, 180)),
)
_BEACH = (238, 220, 164)
_BEACH_WIDTH = 2.6  # pixels, variés par le bruit
_CLIFF = (98, 94, 94)  # littoral des montagnes
_TILE_LINE = {Biome.WATER: 0.93}  # assombrissement du trait entre deux tuiles
_TILE_LINE_DEFAULT = 0.80

# Petits motifs dispersés : (biome, pas de la grille, teinte, pixels (x, y))
_MARKS = (
    (Biome.PLAIN, 13, (118, 164, 76), ((0, 0), (1, 1), (2, 0), (3, 1), (4, 0))),
    (Biome.PLAIN, 23, (178, 214, 116), ((0, 1), (1, 0), (2, 1))),
    (Biome.PLAIN, 41, (244, 240, 214), ((0, 0), (3, 2))),
    (Biome.FOREST, 11, (56, 100, 56), ((0, 0), (1, 1), (2, 0))),
    (Biome.MOUNTAIN, 13, (108, 104, 104), ((0, 0), (1, 1), (2, 1), (3, 2))),
    (Biome.MOUNTAIN, 17, (168, 165, 158), ((0, 0), (1, 0), (2, 1))),
    (Biome.DESERT, 17, (202, 174, 116), ((0, 1), (1, 0), (2, 0), (3, 0), (4, 1), (5, 1))),
    (Biome.DESERT, 29, (244, 226, 178), ((0, 1), (1, 0), (2, 0), (3, 1))),
    (Biome.WATER, 27, (72, 140, 190), ((0, 1), (1, 0), (2, 0), (3, 1), (4, 1), (5, 0))),
)
# Décor : (biome, pas de la grille, part des emplacements occupés, images)
_PROPS = (
    (Biome.FOREST, 7, 0.9, ("arbre1", "arbre2", "arbre3", "sapin")),
    (Biome.PLAIN, 34, 0.35, ("arbre1", "arbre3")),
    (Biome.MOUNTAIN, 19, 0.35, ("sapin",)),
    (Biome.DESERT, 24, 0.4, ("cactus1", "cactus2", "palmier", "buisson")),
)
_CLEARING = (9, 8)  # demi-emprise laissée libre au centre des tuiles, pour ce qui s'y pose
_PEAK_OFFSET = 5  # le pied du pic est sous le centre de sa tuile

_MARGIN = 40  # pixels recalculés autour d'une zone modifiée


def _double(grid):
    """Double une grille d'identifiants en arrondissant les marches (algorithme Scale2x)."""
    padded = np.pad(grid, 1, mode="edge")
    up, down = padded[:-2, 1:-1], padded[2:, 1:-1]
    left, right = padded[1:-1, :-2], padded[1:-1, 2:]
    corner = (up != down) & (left != right)
    result = np.empty((grid.shape[0] * 2, grid.shape[1] * 2), grid.dtype)
    result[::2, ::2] = np.where(corner & (left == up), left, grid)
    result[::2, 1::2] = np.where(corner & (up == right), right, grid)
    result[1::2, ::2] = np.where(corner & (left == down), left, grid)
    result[1::2, 1::2] = np.where(corner & (down == right), right, grid)
    return result


def tile_id_pixels(game_map):
    """Identifiant de la tuile de chaque pixel de l'image du monde, [ligne, colonne]."""
    grid = np.array(game_map.grid, dtype=np.intp)
    for _ in range(PIXELS_PER_CELL.bit_length() - 1):
        grid = _double(grid)
    return grid


def _smooth_noise(rng, shape, period: int):
    """Bruit continu entre 0 et 255, dont les taches mesurent environ `period` pixels."""
    coarse = rng.random((shape[0] // period + 3, shape[1] // period + 3), dtype=np.float32)
    noise = ndimage.zoom(coarse, period, order=1)[: shape[0], : shape[1]]
    noise = ndimage.uniform_filter(noise, period)
    low, high = np.percentile(noise[::7, ::7], (2, 98))
    return (np.clip((noise - low) / (high - low), 0, 1) * 255).astype(np.uint8)


def _scatter(rng, shape, step: int):
    """Points (xs, ys) d'une grille de pas `step`, déplacés au hasard dans leur case."""
    ys, xs = np.mgrid[0 : shape[0] : step, 0 : shape[1] : step]
    xs = xs.ravel() + rng.integers(0, step, xs.size)
    ys = ys.ravel() + rng.integers(0, step, ys.size)
    inside = (xs < shape[1]) & (ys < shape[0])
    return xs[inside], ys[inside]


class Terrain:
    """Image du terrain d'une carte, sans rien de ce qui change au fil des tours."""

    def __init__(self, game_map):
        self.ids = tile_id_pixels(game_map)
        self._map = game_map
        shape = self.ids.shape
        rng = np.random.default_rng(game_map.seed)
        # Grandes taches et grain, réunis en un seul bruit
        self.texture = (
            _smooth_noise(rng, shape, 28) // 2 + _smooth_noise(rng, shape, 6) // 2
        )
        self._biomes = self._biome_table()
        self._resources = self._resource_table()
        self._bounds = np.zeros((len(self._biomes), 4), dtype=int)  # par tuile, en pixels
        for tile_id, place in enumerate(ndimage.find_objects(self.ids + 1)):
            if place is not None:
                rows, columns = place
                self._bounds[tile_id] = (columns.start, rows.start, columns.stop, rows.stop)
        self._marks = [(*mark, _scatter(rng, shape, mark[1])) for mark in _MARKS]
        self._props = self._place_props(rng)

        self.surface = pygame.Surface(shape[::-1])
        if pygame.display.get_surface() is not None:
            self.surface = self.surface.convert()
        self._paint(pygame.Rect(0, 0, shape[1], shape[0]))

    def _biome_table(self):
        """Biome (valeur) de chaque tuile, indexé par identifiant."""
        tiles = self._map.tiles
        table = np.zeros(max(tiles) + 1, dtype=np.uint8)
        for tile_id, tile in tiles.items():
            table[tile_id] = tile.biome.value
        return table

    def _resource_table(self):
        return {t.id: t.resource for t in self._map.tiles.values()
                if t.resource and t.resource != Resource.NONE}

    @property
    def biomes(self):
        """Biome (valeur) de chaque tuile, indexé par identifiant."""
        return self._biomes

    def water_pixels(self):
        return self._biomes[self.ids] == Biome.WATER.value

    def zone_of(self, tile_ids, margin: int = 0):
        """Rectangle de l'image qui contient ces tuiles, élargi de `margin` pixels."""
        left, top, right, bottom = self._bounds[tile_ids].T
        zone = pygame.Rect(left.min(), top.min(), 0, 0)
        zone.size = (right.max() - zone.left, bottom.max() - zone.top)
        return zone.inflate(2 * margin, 2 * margin).clip(self.surface.get_rect())

    def refresh(self) -> list:
        """Repeint les tuiles dont le biome ou la ressource a changé. Retourne les zones modifiées."""
        table = self._biome_table()
        changed = set(np.nonzero(table != self._biomes)[0])
        resources = self._resource_table()
        changed.update(i for i, _ in resources.items() ^ self._resources.items())
        self._resources = resources
        self._biomes = table
        zones = [self.zone_of([tile_id], margin=_MARGIN) for tile_id in changed]
        for zone in zones:
            self._paint(zone)
        return zones

    def patch(self, tile_id: int, biome: Biome):
        """Aspect qu'aurait une tuile avec un autre biome, l'image restant inchangée.

        Sert à montrer un instant une forêt qui vient de brûler (ui/event_fire.py).

        Returns:
            (surface transparente hors de la tuile, (x, y) dans l'image du monde)
        """
        zone = self.zone_of([tile_id], margin=_MARGIN)
        before = self.surface.subsurface(zone).copy()
        biomes = self._biomes
        self._biomes = biomes.copy()
        self._biomes[tile_id] = biome.value
        self._paint(zone)
        image = pygame.Surface(zone.size, pygame.SRCALPHA)
        image.blit(self.surface, (0, 0), zone)
        self._biomes = biomes
        # La tuile, et le feuillage qui en dépasse
        keep = self.ids[zone.top : zone.bottom, zone.left : zone.right].T == tile_id
        keep |= (pygame.surfarray.array3d(image) != pygame.surfarray.array3d(before)).any(axis=2)
        alpha = pygame.surfarray.pixels_alpha(image)
        alpha[~keep] = 0
        del alpha  # rend la surface à pygame
        self.surface.blit(before, zone)
        return image, zone.topleft

    # --- Décor ---

    def _place_props(self, rng) -> list:
        """Emplacements possibles du décor : (pied x, pied y, biome requis, image), triés par y."""
        shape = self.ids.shape
        centers = np.full((len(self._biomes), 2), -1000.0)
        for tile_id, tile in self._map.tiles.items():
            centers[tile_id] = tile.center
        centers *= PIXELS_PER_CELL

        props = []
        for biome, step, density, names in _PROPS:
            xs, ys = _scatter(rng, shape, step)
            offset = np.abs(np.stack((xs, ys), 1) - centers[self.ids[ys, xs]])
            free = (offset[:, 0] > _CLEARING[0]) | (offset[:, 1] > _CLEARING[1])
            keep = free & (rng.random(xs.size) < density)
            choice = rng.integers(0, len(names), xs.size)
            props += [
                (int(x), int(y), biome.value, names[c])
                for x, y, c in zip(xs[keep], ys[keep], choice[keep])
            ]
        for tile in self._map.tiles.values():
            shift = int(rng.integers(-2, 3))
            x, y = (int(value * PIXELS_PER_CELL) for value in tile.center)
            props.append((x + shift, y + _PEAK_OFFSET, Biome.MOUNTAIN.value, "pic"))
        return sorted(props, key=lambda prop: prop[1])

    def _draw_props(self, zone) -> None:
        """Pose le décor qui touche la zone, là où tout son pied est dans le bon biome."""
        height, width = self.ids.shape
        images = {}
        # Le pied peut être hors de la clairière alors que le feuillage couvre le minerai.
        reserved = []
        nearby = zone.inflate(2 * _MARGIN, 2 * _MARGIN)
        for tile_id, resource in self._resources.items():
            center = tuple(round(v * PIXELS_PER_CELL) for v in self._map.tiles[tile_id].center)
            if nearby.collidepoint(center):
                icon = load_image(f"resources/{resource.value}", resource.value)
                reserved.append(icon.get_rect(center=center).inflate(-4, -4))
        self.surface.set_clip(zone)
        for x, y, biome, name in self._props:
            if not nearby.collidepoint(x, y):
                continue
            left, right = max(0, x - 4), min(width - 1, x + 4)
            low, high = max(0, y - 5), min(height - 1, y + 2)
            corners = self.ids[[low, low, high, high], [left, right, left, right]]
            if (self._biomes[corners] != biome).any():
                continue
            if name not in images:
                images[name] = load_image(f"terrain/{name}", name)
            image = images[name]
            rect = image.get_rect(midbottom=(x, y + 1))
            if name == "pic" or rect.collidelist(reserved) == -1:
                self.surface.blit(image, rect)
        self.surface.set_clip(None)

    # --- Peinture ---

    def _paint(self, zone) -> None:
        """Peint un rectangle de l'image, décor compris."""
        around = zone.inflate(_MARGIN, _MARGIN).clip(self.surface.get_rect())
        window = np.s_[around.top : around.bottom, around.left : around.right]
        ids, noise = self.ids[window], self.texture[window]
        biomes = self._biomes[ids]

        palette = np.zeros((len(Biome), 4, 3), dtype=np.uint8)
        for biome, shades in _SHADES.items():
            palette[biome.value] = shades
        colors = palette[biomes, noise >> 6]

        for biome, _, color, pixels, (xs, ys) in self._marks:
            for dx, dy in pixels:
                px, py = xs + dx - around.left, ys + dy - around.top
                inside = (px >= 0) & (py >= 0) & (px < around.width) & (py < around.height)
                px, py = px[inside], py[inside]
                same = biomes[py, px] == biome.value
                colors[py[same], px[same]] = color

        self._paint_shore(colors, biomes, noise)
        self._paint_tile_lines(colors, ids, biomes)

        inner = np.s_[
            zone.top - around.top : zone.bottom - around.top,
            zone.left - around.left : zone.right - around.left,
        ]
        pixels = pygame.surfarray.pixels3d(self.surface)
        pixels[zone.left : zone.right, zone.top : zone.bottom] = colors[inner].swapaxes(0, 1)
        del pixels  # rend la surface à pygame
        self._draw_props(zone)

    @staticmethod
    def _paint_shore(colors, biomes, noise) -> None:
        """Écume, hauts-fonds et plage, d'une largeur irrégulière."""
        water = biomes == Biome.WATER.value
        if not water.any() or water.all():
            return
        jitter = noise.astype(np.float32) / 255 - 0.5
        depth = ndimage.distance_transform_edt(water) + jitter * 5
        for limit, color in reversed(_SHALLOWS):
            colors[water & (depth <= limit)] = color
        colors[water & (ndimage.binary_dilation(~water))] = _SHALLOWS[0][1]

        inland = ndimage.distance_transform_edt(~water)
        beach = ~water & (inland <= _BEACH_WIDTH + jitter * 3)
        colors[beach] = _BEACH
        colors[beach & (biomes == Biome.MOUNTAIN.value)] = _CLIFF

    @staticmethod
    def _paint_tile_lines(colors, ids, biomes) -> None:
        """Assombrit le trait d'un pixel qui sépare deux tuiles."""
        line = np.zeros(ids.shape, dtype=bool)
        line[:, :-1] |= ids[:, :-1] != ids[:, 1:]
        line[:-1] |= ids[:-1] != ids[1:]
        strength = np.full(len(Biome), _TILE_LINE_DEFAULT, dtype=np.float32)
        for biome, value in _TILE_LINE.items():
            strength[biome.value] = value
        colors[line] = (colors[line] * strength[biomes[line]][:, None]).astype(np.uint8)
