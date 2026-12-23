"""
Image du monde : tout ce qui ne bouge pas entre deux actions, réuni en une seule surface.

De bas en haut : terrain, territoires, routes de terre et de mer, ressources, bâtiments, ports
et villes, ruines, brouillard.
Dessiner la carte ne coûte alors qu'un agrandissement par image, quel que soit le nombre de
couches.
"""

import numpy as np
import pygame

from core.memory import known_state
from core.ruins import EXPLORED, appearance
from core.systems.sea_routes import has_port
from ui.roads import draw_roads, road_paths
from ui.sea_lanes import draw_cut_lanes, draw_sea_lanes, port_place, sea_lanes
from ui.sprites import load_image, team_image
from ui.terrain import PIXELS_PER_CELL, Terrain
from ui.view_mode import is_tile_known
from world.resources import Resource

# Images des bâtiments, par nom de construction. Un nom absent reçoit un repli générique.
BUILDING_SPRITES = {
    "Ferme": "buildings/ferme",
    "Mine": "buildings/mine",
    "Scierie": "buildings/scierie",
    "Université": "buildings/universite",
    "Fort": "buildings/fort",
    "Port": "buildings/port_est",
}
RUIN_SPRITES = {EXPLORED: "ruins/fouillee", None: "ruins/ruine"}
# Images des villes : (population minimale, image)
CITY_SPRITES = (
    (1, "buildings/ville1"), (3, "buildings/ville2"),
    (6, "buildings/ville3"), (10, "buildings/ville4"),
)
_NO_OWNER = (188, 139, 77)  # toits d'un bâtiment hors de tout territoire

_TERRITORY_ALPHA = 44
_INNER_LINE_ALPHA = 130  # limite entre deux villes d'un même royaume
_BORDER_OUTLINE = (16, 16, 22, 235)
HIDDEN, UNKNOWN = 1, 2  # brouillard d'une tuile : hors de vue, inconnue
_FOG = (12, 18, 40, 120)  # tuile découverte mais hors de vue
_UNKNOWN = ((21, 25, 37), (23, 27, 40), (24, 29, 43), (26, 31, 46))  # terra incognita
_UNKNOWN_RIM = (64, 72, 98)  # liseré de la terra incognita

# Débordements, en pixels de l'image du monde
_LINE_REACH = 4  # traits de frontière et de brouillard autour de leur tuile
_OBJECT_REACH = 26  # demi-côté de la plus grande image posée sur une tuile


def city_sprite(population: int) -> str:
    """Image d'une ville selon sa population."""
    return [name for minimum, name in CITY_SPRITES if population >= minimum or minimum == 1][-1]


def neighbour_differs(values):
    """Pixels dont l'un des quatre voisins a une autre valeur."""
    differs = np.zeros(values.shape, dtype=bool)
    rows = values[1:] != values[:-1]
    columns = values[:, 1:] != values[:, :-1]
    differs[1:] |= rows
    differs[:-1] |= rows
    differs[:, 1:] |= columns
    differs[:, :-1] |= columns
    return differs


def _grow(mask):
    """Étend un masque d'un pixel dans les quatre directions."""
    grown = mask.copy()
    grown[1:] |= mask[:-1]
    grown[:-1] |= mask[1:]
    grown[:, 1:] |= mask[:, :-1]
    grown[:, :-1] |= mask[:, 1:]
    return grown


def paint_codes(surface, codes, colors) -> None:
    """Donne à chaque pixel d'une surface transparente la couleur RGBA `colors[code]`."""
    table = np.array([surface.map_rgb(c) & 0xFFFFFFFF for c in colors], dtype=np.uint32)
    pixels = pygame.surfarray.pixels2d(surface)
    pixels[...] = table[codes].T
    del pixels  # rend la surface à pygame


def _mask_bits(mask: int, size: int):
    """Bits d'un masque de tuiles (GameState.visibility...) sous forme de tableau de booléens."""
    data = (mask & ((1 << size) - 1)).to_bytes(size // 8 + 1, "little")
    return np.unpackbits(np.frombuffer(data, np.uint8), bitorder="little")[:size].astype(bool)


def territory_codes(owner_of, city_of, ids):
    """Code de chaque pixel : 0 vide, 1 contour sombre, puis (teinte, limite, frontière) par royaume.

    Args:
        owner_of, city_of: par tuile, numéro du propriétaire et de la ville (0 : aucun)
        ids: tuile de chaque pixel
    """
    owner = owner_of[ids]
    owned = owner > 0
    outline = neighbour_differs(owner) & owned
    border = _grow(_grow(outline)) & owned
    line = neighbour_differs(city_of[ids]) & owned
    codes = np.where(owned, owner * 3 - 1, 0).astype(np.uint16)
    codes += line & ~border
    codes[border] += 2
    codes[outline] = 1
    return codes


def territory_colors(colors: list) -> list:
    """Couleurs RGBA des codes de territory_codes(), pour ces couleurs de royaume."""
    table = [(0, 0, 0, 0), _BORDER_OUTLINE]
    for color in colors:
        table += [(*color, _TERRITORY_ALPHA), (*color, _INNER_LINE_ALPHA), (*color, 255)]
    return table


_FOG_COLORS = [(0, 0, 0, 0), _FOG, *_UNKNOWN, _UNKNOWN_RIM]


def fog_codes(fog_of, ids, texture):
    """Code de chaque pixel dans _FOG_COLORS.

    Args:
        fog_of: par tuile, 0 visible, 1 hors de vue, 2 inconnue
        ids: tuile de chaque pixel
        texture: bruit de 0 à 255 donnant son grain à la terra incognita
    """
    codes = fog_of[ids]
    unknown = codes == 2
    rim = neighbour_differs(unknown) & unknown
    codes += (texture >> 6) * unknown
    codes[rim] = len(_FOG_COLORS) - 1
    return codes


class WorldImage:
    """Surface du monde d'une partie, tenue à jour là où elle change.

    Chaque couche compare ce dont elle dépend à la fois précédente, tuile par tuile, et
    n'est refaite que dans le rectangle qui entoure les différences.
    """

    def __init__(self, get_color):
        """
        Args:
            get_color: fonction (état, propriétaire) -> couleur RGB
        """
        self._get_color = get_color
        self._map = None
        self.surface = None
        self.version = 0  # change avec le contenu de la surface

    @property
    def ids(self):
        """Tuile de chaque pixel de l'image, [ligne, colonne]."""
        return self._terrain.ids

    def patch(self, tile_id: int, biome):
        """Aspect d'une tuile avec un autre biome, voir Terrain.patch()."""
        return self._terrain.patch(tile_id, biome)

    def tile_layers(self) -> tuple:
        """Par tuile, comme sur la surface : biome, numéro du propriétaire (0 : aucun), brouillard."""
        return self._terrain.biomes, self._owner_of, self._fog_of

    def owner_colors(self, state) -> list:
        """Couleur de chaque propriétaire, dans l'ordre des numéros, à partir de 1."""
        return [tuple(self._get_color(state, owner)) for owner in self._slots]

    def _open_map(self, game_map) -> None:
        """Repart de zéro pour une autre carte."""
        self._map = game_map
        self._terrain = Terrain(game_map)
        self.surface = self._terrain.surface.copy()
        size = self.surface.get_size()
        self._territory = pygame.Surface(size, pygame.SRCALPHA)
        self._fog = pygame.Surface(size, pygame.SRCALPHA)
        count = max(game_map.tiles) + 1
        self._owner_of = np.zeros(count, dtype=np.uint8)
        self._city_of = np.zeros(count, dtype=np.uint16)
        self._fog_of = np.zeros(count, dtype=np.uint8)
        self._slots = {}  # propriétaire -> numéro, à partir de 1
        self._objects = []
        self._roads = []
        self._sea_lanes = []
        self._cut_lanes = []  # liaisons coupées par un blocus
        self._port_places = {}  # tuile -> position du port, qui ne dépend que de la carte
        self._road_layer = None

    def update(self, state) -> None:
        """Refait ce qui a changé depuis le dernier appel."""
        zones = []
        if state.map is not self._map:
            self._open_map(state.map)
            zones.append(self.surface.get_rect())
        terrain_changes = self._terrain.refresh()
        zones += terrain_changes
        known = known_state(state)  # hors de vue, le dernier état vu
        zones += self._update_territory(known)
        previous_roads = self._roads, self._sea_lanes, self._cut_lanes
        zones += self._update_objects(known)
        if previous_roads != (self._roads, self._sea_lanes, self._cut_lanes) or terrain_changes:
            self._road_layer = self._draw_links()
        zones += self._update_fog(state)
        if zones:
            self._compose(zones[0].unionall(zones[1:]).clip(self.surface.get_rect()))
            self.version += 1

    def _draw_links(self):
        """Couche des routes de terre et de mer, None s'il n'y en a pas."""
        if not (self._roads or self._sea_lanes or self._cut_lanes):
            return None
        size, water = self.surface.get_size(), self._terrain.water_pixels().T
        layers = []
        # Même sur une côte concave, chaque tracé reste sur son élément
        for links, draw, outside in (
            (self._roads, draw_roads, water), (self._sea_lanes, draw_sea_lanes, ~water),
            (self._cut_lanes, draw_cut_lanes, ~water),
        ):
            if links:
                layer = pygame.Surface(size, pygame.SRCALPHA)
                draw(layer, links, PIXELS_PER_CELL)
                alpha = pygame.surfarray.pixels_alpha(layer)
                alpha[outside] = 0
                del alpha
                layers.append(layer)
        for layer in layers[1:]:
            layers[0].blit(layer, (0, 0))
        return layers[0]

    def _repaint(self, surface, changed, make_codes, colors) -> list:
        """Repeint une couche autour des tuiles changées (booléens par tuile).

        Returns:
            la zone touchée, dans une liste vide ou d'un élément
        """
        tile_ids = np.nonzero(changed)[0]
        if not len(tile_ids):
            return []
        # Les contours s'étendent de quelques pixels, et sont faux au bord de la fenêtre lue
        zone = self._terrain.zone_of(tile_ids, margin=_LINE_REACH)
        window = zone.inflate(2 * _LINE_REACH, 2 * _LINE_REACH).clip(surface.get_rect())
        codes = make_codes(np.s_[window.top : window.bottom, window.left : window.right])
        inner = codes[
            zone.top - window.top : zone.bottom - window.top,
            zone.left - window.left : zone.right - window.left,
        ]
        paint_codes(surface.subsurface(zone), inner, colors)
        return [zone]

    def _update_territory(self, state) -> list:
        owner_of, city_of = np.zeros_like(self._owner_of), np.zeros_like(self._city_of)
        for number, city in enumerate(state.cities, start=1):
            slot = self._slots.setdefault(city.owner, len(self._slots) + 1)
            tile_ids = [tile_id for tile_id in city.tile_ids if tile_id < len(owner_of)]
            owner_of[tile_ids] = slot
            city_of[tile_ids] = number
        changed = (owner_of != self._owner_of) | (city_of != self._city_of)
        self._owner_of, self._city_of = owner_of, city_of
        return self._repaint(
            self._territory, changed,
            lambda window: territory_codes(owner_of, city_of, self.ids[window]),
            territory_colors(self.owner_colors(state)),
        )

    def _update_fog(self, state) -> list:
        size = len(self._fog_of)
        fog_of = np.zeros(size, dtype=np.uint8)
        if state.use_fow:
            fog_of[~_mask_bits(state.visibility, size)] = HIDDEN
        if state.use_ti:
            fog_of[~_mask_bits(state.discovered, size)] = UNKNOWN
        changed = fog_of != self._fog_of
        self._fog_of = fog_of
        return self._repaint(
            self._fog, changed,
            lambda window: fog_codes(fog_of, self.ids[window], self._terrain.texture[window]),
            _FOG_COLORS,
        )

    def _port_place(self, tile) -> tuple:
        if tile.id not in self._port_places:
            self._port_places[tile.id] = port_place(self._map.tiles, tile)
        return self._port_places[tile.id]

    def _update_objects(self, state) -> list:
        """Liste ce qui est posé sur les tuiles connues, du fond vers l'avant."""
        owner_of = {t: city.owner for city in state.cities for t in city.tile_ids}
        centers = {city.center_tile_id: city for city in state.cities if city.center_seen}
        objects = []
        for tile in state.map.tiles.values():
            if tile.constructions and has_port(tile) and is_tile_known(state, tile.id):
                (x, y), side = self._port_place(tile)
                owner = owner_of.get(tile.id)
                color = _NO_OWNER if owner is None else tuple(self._get_color(state, owner))
                objects.append((round(y * PIXELS_PER_CELL), round(x * PIXELS_PER_CELL),
                                f"buildings/port_{side}", "Port", color))
            building = tile.building
            city = centers.get(tile.id)
            has_resource = tile.resource and tile.resource != Resource.NONE
            ruin = appearance(state, tile.id)
            if not (building or city or has_resource or ruin) or not is_tile_known(state, tile.id):
                continue
            if city or building:
                owner = city.owner if city else owner_of.get(tile.id)
                color = _NO_OWNER if owner is None else tuple(self._get_color(state, owner))
                if city:
                    item = (city_sprite(city.population), city.name, color)
                else:
                    name = building.name
                    item = (BUILDING_SPRITES.get(name, f"buildings/{name}"), name, color)
            elif ruin:  # recouverte par une ville ou un bâtiment, elle ne se voit plus
                item = (RUIN_SPRITES.get(ruin, RUIN_SPRITES[None]), "Ruine", None)
            else:
                item = (f"resources/{tile.resource.value}", tile.resource.value, None)
            x, y = (round(value * PIXELS_PER_CELL) for value in tile.center)
            objects.append((y, x, *item))
        objects.sort(key=lambda item: item[:2])
        roads = road_paths(state)
        lanes, cut_lanes = sea_lanes(state, self._port_place)

        zones = [
            pygame.Rect(x - _OBJECT_REACH, y - _OBJECT_REACH, 2 * _OBJECT_REACH, 2 * _OBJECT_REACH)
            for y, x, *_ in set(objects).symmetric_difference(self._objects)
        ]
        changed = set(lanes).symmetric_difference(self._sea_lanes)
        changed |= set(cut_lanes).symmetric_difference(self._cut_lanes)
        for lane in changed | set(roads).symmetric_difference(self._roads):
            left, top = (min(axis) * PIXELS_PER_CELL for axis in zip(*lane))
            right, bottom = (max(axis) * PIXELS_PER_CELL for axis in zip(*lane))
            zones.append(pygame.Rect(left, top, right - left, bottom - top).inflate(16, 16))
        self._objects, self._roads = objects, roads
        self._sea_lanes, self._cut_lanes = lanes, cut_lanes
        return zones

    def _compose(self, zone) -> None:
        """Superpose les couches dans une zone de la surface finale."""
        self.surface.set_clip(zone)
        self.surface.blit(self._terrain.surface, zone, zone)
        self.surface.blit(self._territory, zone, zone)
        if self._road_layer is not None:
            self.surface.blit(self._road_layer, zone, zone)
        nearby = zone.inflate(2 * _OBJECT_REACH, 2 * _OBJECT_REACH)
        for y, x, name, label, color in self._objects:
            if nearby.collidepoint(x, y):
                image = load_image(name, label) if color is None else team_image(name, label, color)
                self.surface.blit(image, image.get_rect(center=(x, y)))
        self.surface.blit(self._fog, zone, zone)
        self.surface.set_clip(None)


def highlight_surface(ids, tiles, fill, edge):
    """Surbrillance d'un groupe de tuiles : fond translucide et contour net.

    Returns:
        (surface, (x, y)) : l'image et sa position dans l'image du monde
    """
    size = PIXELS_PER_CELL
    xs = [x for tile in tiles for x, _ in tile.cells]
    ys = [y for tile in tiles for _, y in tile.cells]
    # Les contours arrondis débordent d'au plus une cellule
    left, top = max(0, min(xs) - 1) * size, max(0, min(ys) - 1) * size
    window = ids[top : (max(ys) + 2) * size, left : (max(xs) + 2) * size]

    inside = np.isin(window, [tile.id for tile in tiles])
    per_tile = np.where(inside, window, -1)
    codes = inside.astype(np.uint8)
    codes[neighbour_differs(per_tile) & inside] = 2
    codes[neighbour_differs(inside) & inside] = 3
    inner = (*edge[:3], (fill[3] + edge[3]) // 2)
    surface = pygame.Surface(codes.shape[::-1], pygame.SRCALPHA)
    paint_codes(surface, codes, [(0, 0, 0, 0), fill, inner, edge])
    return surface, (left, top)
