"""
Minicarte : le monde tel que le joueur courant le connaît, et la partie qu'il en voit.

Elle ne lit que les couches déjà préparées par ui/world_image.py, terra incognita et brouillard
compris : elle ne peut donc rien montrer de plus que la carte. Son image n'est refaite que si
celle du monde change ; seul le rectangle de la vue est dessiné à chaque image.

Les clics lui parviennent par ui/map_input.py.
"""

import numpy as np
import pygame

from config import GameConfig as gc
from core.memory import known_cities
from ui.frames import panel
from ui.palette import C_TEXT_BRIGHT, SHADOW
from ui.renderer import View
from ui.terrain import PIXELS_PER_CELL
from ui.ui_utils import compute_tile_size
from ui.view_mode import is_tile_known
from ui.world_image import HIDDEN, UNKNOWN, neighbour_differs
from world.biome import Biome

_WIDTHS = (200, 300)  # largeur du cadre dans une petite fenêtre, et au plus
_SHARE = 0.16  # part de la largeur de la fenêtre, entre les deux
_FRAME = 6  # épaisseur du cadre
_GAP = 8  # écart avec les boutons du dessus et du dessous
_MIN_HEIGHT = 60  # avec moins de place, elle s'efface
_OVERVIEW = 0.7  # part visible du monde au-delà de laquelle déplacer la vue ne sert plus à rien
_CLICK_ZOOM = 3.0  # zoom que prend alors un clic

_COLORS = {
    Biome.PLAIN: (153, 195, 96), Biome.FOREST: (79, 128, 69), Biome.MOUNTAIN: (142, 139, 134),
    Biome.DESERT: (228, 205, 148), Biome.WATER: (44, 104, 156), Biome.BLANK: (0, 0, 0),
}
_UNKNOWN_COLOR = (24, 29, 43)
_COAST = (222, 226, 196)
_TERRITORY = 0.62  # part de la couleur du royaume sur ses terres
_FOG = ((12, 18, 40), 0.42)  # voile des tuiles hors de vue : couleur, opacité
_CITY = 5  # côté du repère d'une ville, contour compris
_LIGHT = C_TEXT_BRIGHT  # cadre de la vue, et contour des villes du joueur


class Minimap:
    """Petite carte posée au-dessus du bouton du menu."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.rect = pygame.Rect(0, 0, 0, 0)  # cadre, vide quand la place manque
        self._key = self._image = None

    # ---------- Place ----------

    @property
    def area(self) -> pygame.Rect:
        """Emprise de la carte, sans son cadre."""
        return self.rect.inflate(-2 * _FRAME, -2 * _FRAME)

    def layout(self, right: int, top: int, bottom: int) -> None:
        """Se place contre `right` et `bottom`, sans dépasser `top`, aux proportions du monde."""
        world = self._ui.game_engine.state.map
        width = max(_WIDTHS[0], min(_WIDTHS[1], round(self._ui.screen_width * _SHARE)))
        room = bottom - top - 2 * _GAP
        scale = min((width - 2 * _FRAME) / world.width, (room - 2 * _FRAME) / world.height)
        size = [round(side * scale) + 2 * _FRAME for side in (world.width, world.height)]
        self.rect = pygame.Rect(0, 0, *size) if size[1] >= _MIN_HEIGHT else pygame.Rect(0, 0, 0, 0)
        self.rect.bottomright = right, bottom - _GAP

    @property
    def visible(self) -> bool:
        """Affichée : voulue par le joueur, et sans panneau ni leçon du tutoriel par-dessus."""
        ui = self._ui
        return bool(ui.renderer.show_minimap and self.rect.width
                    and not ui.is_covered(self.rect) and not ui.tutorial.covers(self.rect))

    def contains(self, pos) -> bool:
        return self.rect.collidepoint(pos) and self.visible

    def reacts_at(self, pos) -> bool:
        """Un clic à cet endroit lui revient, et non à ce qui la recouvre ou bloque la partie."""
        ui = self._ui
        if not self.contains(pos) or ui.menu_covers(pos):
            return False
        covers = ui.sound_rect, ui.end_cover
        return not (ui.handoff.visible or ui.diplomacy.dialog.visible or ui.stats_screen.visible
                    or any(cover is not None and cover.colliderect(self.rect) for cover in covers))

    # ---------- Caméra ----------

    def _tile_size(self) -> int:
        ui = self._ui
        return compute_tile_size(ui.screen_width, ui.screen_height, ui.game_engine.state.map)

    def look_at(self, pos) -> None:
        """Centre la caméra sur l'endroit désigné, ramené au bord si le curseur est sorti."""
        ui, area, world = self._ui, self.area, self._ui.game_engine.state.map
        if not area.width:
            return
        x = max(0, min(pos[0] - area.x, area.width)) / area.width * world.width
        y = max(0, min(pos[1] - area.y, area.height)) / area.height * world.height
        size, zoom = self._tile_size(), ui.camera.zoom
        shown = ui.map_area()
        if min(shown.width / world.width, shown.height / world.height) > _OVERVIEW * size * zoom:
            zoom = _CLICK_ZOOM
        ui.camera.center_on(x * size, y * size, ui.screen_width, ui.screen_height, zoom)

    def view_rect(self) -> pygame.Rect:
        """Partie du monde visible à l'écran, reportée sur la minicarte."""
        ui, area, world = self._ui, self.area, self._ui.game_engine.state.map
        view = View(ui.camera, self._tile_size(), (ui.screen_width, ui.screen_height))
        ratio = area.width / (world.width * PIXELS_PER_CELL)
        left, top = area.x + view.left * ratio, area.y + view.top * ratio
        right = left + view.area.width / view.scale * ratio
        bottom = top + view.area.height / view.scale * ratio
        rect = pygame.Rect(round(left), round(top), round(right) - round(left),
                           round(bottom) - round(top))
        return rect.clip(area)

    # ---------- Dessin ----------

    def draw(self, screen) -> None:
        world = self._ui.renderer.world
        if world.surface is None or not self.visible:
            return
        key = world.version, self._ui.game_engine.state.current_player, self.area.size
        if key != self._key:
            self._key, self._image = key, self._build(world, self.area.size)
        panel(screen, self.rect)
        screen.blit(self._image, self.area)
        view = self.view_rect()
        if view.width < 3 or view.height < 3:
            view = view.inflate(4, 4).clip(self.area)
        pygame.draw.rect(screen, SHADOW, view.inflate(2, 2).clip(self.area), 1)
        pygame.draw.rect(screen, _LIGHT, view, 1)

    def _build(self, world, size) -> pygame.Surface:
        """Image du monde connu à cette taille."""
        state = self._ui.game_engine.state
        width, height = size
        rows = ((np.arange(height) + 0.5) * world.ids.shape[0] / height).astype(int)
        columns = ((np.arange(width) + 0.5) * world.ids.shape[1] / width).astype(int)
        ids = world.ids[rows[:, None], columns]
        biomes, owners, fog = (layer[ids] for layer in world.tile_layers())
        unknown = fog == UNKNOWN

        palette = np.zeros((len(Biome), 3), dtype=np.float32)
        for biome, color in _COLORS.items():
            palette[biome.value] = color
        pixels = palette[biomes]
        # Rien de ce qui touche une tuile inconnue ne doit dire ce qu'elle est
        water = biomes == Biome.WATER.value
        shore = np.pad(water & ~unknown, 1)
        shore = shore[2:, 1:-1] | shore[:-2, 1:-1] | shore[1:-1, 2:] | shore[1:-1, :-2]
        pixels[shore & ~water] = _COAST

        owners = np.where(unknown, 0, owners)
        colors = np.array([(0, 0, 0), *world.owner_colors(state)], dtype=np.float32)
        owned = owners > 0
        tint = colors[owners]
        pixels[owned] += (tint[owned] - pixels[owned]) * _TERRITORY
        border = neighbour_differs(owners) & owned
        pixels[border] = tint[border]
        hidden = fog == HIDDEN
        veil, opacity = _FOG
        pixels[hidden] += (np.array(veil, dtype=np.float32) - pixels[hidden]) * opacity
        pixels[unknown] = _UNKNOWN_COLOR

        image = pygame.surfarray.make_surface(pixels.astype(np.uint8).swapaxes(0, 1))
        self._draw_cities(image, state)
        return image

    def _draw_cities(self, image, state) -> None:
        """Repère de chaque ville connue ; celles du joueur, cernées de clair, passent dessus."""
        width, height = image.get_size()
        for city in sorted(known_cities(state), key=lambda city: city.owner == state.current_player):
            if not is_tile_known(state, city.center_tile_id):
                continue
            x, y = state.map.tiles[city.center_tile_id].center
            mark = pygame.Rect(0, 0, _CITY, _CITY)
            mark.center = int(x / state.map.width * width), int(y / state.map.height * height)
            mark.clamp_ip(image.get_rect())
            own = city.owner == state.current_player
            pygame.draw.rect(image, _LIGHT if own else SHADOW, mark)
            pygame.draw.rect(image, self._ui.renderer.get_owner_color(state, city.owner),
                             mark.inflate(-2, -2))
