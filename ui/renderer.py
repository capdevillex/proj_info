"""
Rendu de la carte : image du monde agrandie, puis unités, noms de villes et surbrillances.

Tout ce qui est immobile est déjà réuni dans une seule surface (voir ui/world_image.py).
"""

import math

import pygame

from config import GameConfig as gc
from core.memory import known_cities
from core.occupation import occupier
from core.relations import are_hostile
from core.systems.logistics import Logistics
from ui.animation import Animator, idle_lift, unit_shift
from ui.animation_sprites import TransformCache, effect_image
from ui.camera import world_to_screen
from ui.city_sites import CitySites
from ui.control_marks import ControlMarks
from ui.event_effects import EventEffects
from ui.glyphs import glyph
from ui.labels import kingdom_map_label
from ui.palette import C_GOLD, SHADOW
from ui.sprites import load_image, scaled_team_image, shade, team_image
from ui.terrain import PIXELS_PER_CELL
from ui.view_mode import is_kingdom_known, is_tile_known, visible_units
from ui.world_image import WorldImage, highlight_surface
from world.unit import UnitType

# Images des unités, par nom de UnitType. Un type absent reçoit un repli générique.
UNIT_SPRITES = {
    "SOLDIER": "units/soldier",
    "ARCHER": "units/archer",
    "CAVALRY": "units/cavalry",
    "COLON": "units/colon",
    "BABY": "units/baby",
    "PLANE": "units/plane",
    "BOAT": "units/boat",
    "ARTILLERY": "units/artillery",
    "PHALANX": "units/phalanx",
}

_UNKNOWN_OWNER_COLOR = (150, 150, 150)  # propriétaire sans royaume enregistré

# Surbrillances : (fond, contour), en RGBA
_HOVER = ((255, 255, 255, 60), (255, 255, 255, 190))
_REACHABLE = ((90, 160, 255, 95), (190, 222, 255, 230))
_ATTACKABLE = ((255, 70, 60, 105), (255, 170, 150, 240))
_ARRIVAL = ((158, 214, 116, 70), (214, 246, 180, 235))  # arrivées des unités envoyées au loin
_GUIDE = ((244, 196, 92, 70), (255, 224, 130, 255))  # tuiles que désigne le tutoriel

# Dimensions liées aux unités, en pixels de l'image du monde
_BASE_SIZE = (16, 7)  # socle à la couleur du royaume
_FOOT = 7  # le bas du sprite est sous le centre de la tuile
CITY_LABEL_Y = 15  # hauteur du nom au-dessus du centre d'une ville
_SELECTION_SIZE = 22  # côté du cadre de l'unité sélectionnée
_SELECTION_PERIOD = 0.9  # secondes, sautillement de l'unité sélectionnée

_HP_BAR_WIDTH = 13  # pour une unité de _HP_REFERENCE points de vie
_HP_REFERENCE = 75
_HP_BAR_MAX = 26  # largeur de la plus robuste, pour ne pas déborder de sa tuile
_HP_GOOD, _HP_MEDIUM, _HP_LOW = (96, 214, 92), (236, 190, 60), (226, 62, 52)
_HP_BACK = (23, 23, 23)
_EXHAUSTED_ALPHA = 0.5  # voir Unit.get_opacity()

# Agrandissement de l'image du monde
_SETTLED_FRAMES = 4  # images sans mouvement avant de soigner un agrandissement non entier
_CAREFUL_SCALE = 4  # au-delà, les pixels inégaux ne se voient plus
_OUTSIDE = (44, 104, 156)  # au-delà de la carte


class View:
    """Correspondance entre l'image du monde et la zone de carte de l'écran."""

    def __init__(self, cam, tile_size: int, screen_size):
        self.scale = tile_size * cam.zoom / PIXELS_PER_CELL  # pixels d'écran par pixel du monde
        self.left = cam.x * PIXELS_PER_CELL / tile_size
        self.top = cam.y * PIXELS_PER_CELL / tile_size
        self.area = pygame.Rect(
            gc.SIDEBAR_WIDTH, 0, screen_size[0] - gc.SIDEBAR_WIDTH, screen_size[1] - gc.STATUS_H
        )

    @property
    def key(self) -> tuple:
        """Identifie la vue : deux vues de même clé donnent la même image."""
        return self.scale, self.left, self.top, self.area.size

    def place(self, size, origin=(0, 0)):
        """Partie visible d'une surface du monde de taille `size` posée en `origin`.

        Returns:
            (rectangle source, position à l'écran, taille à l'écran), ou None si rien n'est visible
        """
        spans = []
        for axis, camera in enumerate((self.left, self.top)):
            start = camera - origin[axis]
            first = max(0, math.floor(start))
            last = min(size[axis], math.ceil(start + self.area.size[axis] / self.scale))
            if last <= first:
                return None
            position = round((first - start) * self.scale) + self.area.topleft[axis]
            length = max(1, round((last - first) * self.scale))
            spans.append((first, last - first, position, length))
        (x, w, sx, sw), (y, h, sy, sh) = spans
        return pygame.Rect(x, y, w, h), (sx, sy), (sw, sh)


class RenderPipeline:
    def __init__(self, font, biome_colors=None):
        """
        Args:
            font: police des noms de villes
            biome_colors: sans effet, les teintes du terrain sont dans ui/terrain.py

        Author : Victor
        """
        self.font = font
        self.show_centers = False
        self.show_minimap = True  # réglage mémorisé, voir ui/settings_panel.py

        self.world = WorldImage(self.get_owner_color)
        self.version = 0  # change avec chaque clear_cache()
        self._stale = True  # l'état du jeu a pu changer depuis la dernière image
        self._buffer = None  # dernière image du monde agrandie, réutilisée d'une image à l'autre
        self._buffer_key = None
        self._view_key = None
        self._still_frames = 0

        self.framed_units = frozenset()  # unités sélectionnées ensemble (ui/march_desk.py)
        self.march_tiles = frozenset()  # leurs tuiles d'arrivée
        self.guide_tiles = frozenset()  # tuiles désignées par le tutoriel
        self._highlights = {}  # usage -> (clé, surface, position)
        self._city_sites = CitySites()  # hachures affichées avec un colon sélectionné
        self._control_marks = ControlMarks()  # zones de contrôle ennemies
        self._labels = {}  # (nom, couleur, petite) -> surface
        self._units = {}  # (type, couleur, facteur, épuisée) -> (image, socle)
        self._supply_icons = {}  # facteur -> icône « hors ravitaillement »
        self._supplied_tiles = None  # tuiles ravitaillées du joueur, None : à recalculer
        self._time = 0.0

        self.animator = Animator()
        self.events = EventEffects()  # effets des événements (tempêtes, famines...)
        self._transforms = TransformCache()

        self.damage_numbers = []   # [{world_x, world_y, surf, delay, ttl, max_ttl}]
        self._dmg_font_cache = {}

    def clear_cache(self):
        """
        Signale que l'état du jeu a pu changer. Seules les couches réellement modifiées
        seront refaites, à la prochaine image.
        Author : Victor
        """
        self.version += 1
        self._stale = True
        self._supplied_tiles = None
        self._city_sites.mark_stale()
        self._control_marks.mark_stale()

    def clear_effects(self):
        """Oublie les animations et les dégâts affichés, qui trahiraient la partie d'avant."""
        self.animator.clear()
        self.events.clear()
        self.damage_numbers.clear()

    def get_owner_color(self, game_state, owner_id):
        """
        Retourne la couleur associée à un propriétaire : celle de son royaume.
        Author : Victor
        """
        kingdom = game_state.get_kingdom(owner_id)
        return kingdom.color if kingdom else _UNKNOWN_OWNER_COLOR

    # --- Image complète ---

    def render(self, screen, game_state, cam, tile_size, hovered_tile, dt, selector=None):
        """
        Dessine la carte. `selector` (UnitSelector) ajoute les surbrillances de l'unité choisie.
        Author : Victor
        """
        self._time += dt
        if self._stale or self.world.surface is None:
            self.world.update(game_state)
            self._stale = False

        view = View(cam, tile_size, screen.get_size())
        screen.set_clip(view.area)
        self.render_world(screen, view)
        self.render_highlights(screen, game_state, view, hovered_tile, selector)
        self.animator.update(dt)
        selected = selector.selected_unit if selector else None
        self.events.update(screen, game_state, self.world, view, dt, self.animator.enabled)
        self.events.draw_ground()
        self.render_units(screen, game_state, cam, tile_size, selected)
        self.render_effects(screen, cam, tile_size)
        self.events.draw_sky()
        self.render_cities(screen, game_state, cam, tile_size)
        self.render_damage_numbers(screen, cam, dt)
        screen.set_clip(None)

    def render_world(self, screen, view):
        """
        Agrandit la partie visible de l'image du monde, ou réutilise le dernier agrandissement.
        Author : Victor
        """
        placement = view.place(self.world.surface.get_size())
        if placement is None:
            return
        source, position, size = placement
        if not pygame.Rect(position, size).contains(view.area):
            screen.fill(_OUTSIDE, view.area)

        self._still_frames = self._still_frames + 1 if view.key == self._view_key else 0
        self._view_key = view.key
        # En mouvement, un agrandissement non entier élargit certains pixels plus que d'autres.
        # Une fois la caméra posée, il est refait avec soin.
        careful = (
            self._still_frames >= _SETTLED_FRAMES
            and view.scale < _CAREFUL_SCALE and view.scale != int(view.scale)
        )
        key = (view.key, self.world.version, careful)
        if key != self._buffer_key:
            self._scale_world(source, size, careful or view.scale < 1)
            self._buffer_key = key
        screen.blit(self._buffer, position, (0, 0, *size))

    def _scale_world(self, source, size, careful: bool) -> None:
        """Agrandit une partie de l'image du monde dans le tampon."""
        if self._buffer is None or any(b < s for b, s in zip(self._buffer.get_size(), size)):
            self._buffer = pygame.Surface(size).convert(self.world.surface)
        target = self._buffer.subsurface((0, 0, *size))
        image = self.world.surface.subsurface(source)
        if not careful:
            pygame.transform.scale(image, size, target)
            return
        # Agrandi au facteur entier supérieur puis réduit : bords nets, pixels égaux
        factor = math.ceil(size[0] / source.width)
        if factor > 1:
            image = pygame.transform.scale_by(image, factor)
        pygame.transform.smoothscale(image, size, target)

    # --- Surbrillances ---

    def render_highlights(self, screen, game_state, view, hovered_tile, selector=None):
        """
        Dessine les tuiles accessibles, attaquables, contrôlées par un ennemi, interdites à un
        colon, et survolée.
        """
        tiles = game_state.map.tiles
        if selector is not None and selector.is_unit_selected():
            for usage, tile_ids, colors in (
                ("reachable", selector.get_reachable_tiles(), _REACHABLE),
                ("attackable", selector.get_attackable_tiles(), _ATTACKABLE),
            ):
                self._draw_highlight(screen, view, usage, frozenset(tile_ids), tiles, colors)
            unit = selector.selected_unit
            if unit.can_move():
                self._control_marks.draw(screen, game_state, self.world.ids, view, unit)
            if unit.unit_type is UnitType.COLON:
                self._city_sites.draw(screen, game_state, self.world.ids, view, unit.owner)
        if self.march_tiles:
            self._draw_highlight(screen, view, "march", self.march_tiles, tiles, _ARRIVAL)
        if self.guide_tiles:
            self._draw_highlight(screen, view, "guide", self.guide_tiles, tiles, _GUIDE)
        if hovered_tile is not None and is_tile_known(game_state, hovered_tile.id):
            self._draw_highlight(
                screen, view, "hover", frozenset((hovered_tile.id,)), tiles, _HOVER
            )

    def _draw_highlight(self, screen, view, usage, tile_ids, tiles, colors) -> None:
        """Dessine un groupe de tuiles, dont l'image n'est refaite que si le groupe change."""
        if not tile_ids:
            return
        cached = self._highlights.get(usage)
        if cached is None or cached[0] != (id(tiles), tile_ids):
            image, origin = highlight_surface(self.world.ids, [tiles[i] for i in tile_ids], *colors)
            cached = self._highlights[usage] = ((id(tiles), tile_ids), image, origin)
        _, image, origin = cached
        placement = view.place(image.get_size(), origin)
        if placement is not None:
            source, position, size = placement
            screen.blit(pygame.transform.scale(image.subsurface(source), size), position)

    # --- Unités ---

    def get_unit_image(self, unit_type, color, factor: int, exhausted: bool = False):
        """
        Retourne (sprite, socle) d'un type d'unité à la couleur d'un royaume.

        Args:
            factor: agrandissement entier
            exhausted: unité ayant déjà bougé, dessinée translucide

        Author : Victor
        """
        key = (unit_type, color, factor, exhausted)
        if key not in self._units:
            name = unit_type.name
            sprite = scaled_team_image(UNIT_SPRITES.get(name, f"units/{name}"), name, color, factor)
            base = pygame.Surface(_BASE_SIZE, pygame.SRCALPHA)
            pygame.draw.ellipse(base, _HP_BACK, base.get_rect())
            pygame.draw.ellipse(base, shade(color, -0.25), base.get_rect().inflate(-2, -2))
            pygame.draw.ellipse(base, color, base.get_rect().inflate(-2, -3).move(0, -1))
            base = pygame.transform.scale_by(base, factor)
            if exhausted:
                sprite = sprite.copy()
                for image in (sprite, base):
                    image.fill((255, 255, 255, int(255 * _EXHAUSTED_ALPHA)),
                               special_flags=pygame.BLEND_RGBA_MULT)
            self._units[key] = (sprite, base)
        return self._units[key]

    def is_out_of_supply(self, game_state, unit) -> bool:
        """
        Indique si une unité du joueur est hors ravitaillement.

        Les tuiles ravitaillées ne sont recalculées qu'après clear_cache(), appelé à
        chaque action et fin de tour. L'ensemble est vide pour un royaume sans ville,
        qui est exempté d'attrition, comme les unités volantes.
        """
        if unit.owner != game_state.current_player or unit.FLY or unit.SELF_SUPPLIED:
            return False
        if self._supplied_tiles is None:
            self._supplied_tiles = Logistics.get_supplied_tiles(game_state, unit.owner)
        return bool(self._supplied_tiles) and unit.tile_id not in self._supplied_tiles

    def _draw_supply_icon(self, screen, unit_rect, factor: int):
        """Signale une unité hors ravitaillement, dans le coin haut droit de son image."""
        if factor not in self._supply_icons:
            icon = load_image("icons/ravitaillement", "!")
            self._supply_icons[factor] = pygame.transform.scale_by(icon, factor)
        icon = self._supply_icons[factor]
        screen.blit(icon, icon.get_rect(center=(unit_rect.right, unit_rect.top + factor)))

    @staticmethod
    def _draw_order_mark(screen, game_state, unit, unit_rect, factor: int):
        """Signale un ordre du joueur, dans le coin haut gauche : flèches en marche, barres en halte."""
        order = game_state.orders.get(unit.id)
        if (order is None or unit.owner != game_state.current_player
                or order.target == unit.tile_id):  # arrivée, elle n'attend que les siennes
            return
        name = "pause" if order.halt or order.cut else "march"
        center = unit_rect.left, unit_rect.top + factor
        for color, shift in ((SHADOW, factor), (C_GOLD, 0)):
            icon = glyph(name, color, factor)
            screen.blit(icon, icon.get_rect(center=(center[0] + shift, center[1] + shift)))

    def _draw_hp_bar(self, screen, cx, top, unit, factor: int, is_enemy, hp=None):
        """
        Dessine une barre d'HP centrée en `cx`, sous une unité.

        `hp` remplace les points de vie de l'unité pendant une animation.
        Author : Victor
        """
        ratio = max(0.0, (unit.hp if hp is None else hp) / unit.BASE_HP)
        if is_enemy or ratio <= 0.25:
            color = _HP_LOW
        else:
            color = _HP_GOOD if ratio > 0.5 else _HP_MEDIUM
        width = min(_HP_BAR_MAX, round(_HP_BAR_WIDTH * unit.BASE_HP / _HP_REFERENCE)) * factor
        back = pygame.Rect(cx - width // 2, top, width, 3 * factor)
        pygame.draw.rect(screen, _HP_BACK, back)
        inside = back.inflate(-2 * factor, -2 * factor)
        inside.width = max(1, round(inside.width * ratio))
        pygame.draw.rect(screen, color, inside)

    def _draw_selection(self, screen, center, factor: int):
        """Encadre l'unité sélectionnée de quatre coins."""
        frame = pygame.Rect(0, 0, _SELECTION_SIZE * factor, _SELECTION_SIZE * factor)
        frame.center = center
        length = 5 * factor
        for color, grow in ((_HP_BACK, factor), ((255, 236, 150), 0)):
            for x, y in ((0, 0), (1, 0), (0, 1), (1, 1)):
                for size in ((length, factor), (factor, length)):
                    arm = pygame.Rect((0, 0), size)
                    arm.x = frame.right - arm.width if x else frame.x
                    arm.y = frame.bottom - arm.height if y else frame.y
                    pygame.draw.rect(screen, color, arm.inflate(grow, grow))

    # Méthode pour dessiner les unités
    def render_units(self, screen, game_state, cam, tile_size, selected=None):
        """
        Dessine toutes les unités de la carte.
        Author : Victor and Xavier (modified multiples times)
        """
        factor = max(1, round(tile_size * cam.zoom / PIXELS_PER_CELL))
        city_tiles = {city.center_tile_id for city in known_cities(game_state)}
        visible_area = screen.get_clip().inflate(40 * factor, 40 * factor)
        actors, slots = self.animator.actors, self.animator.slots
        idle = self.animator.enabled
        slots.clear()
        for tile in game_state.map.tiles.values():
            if not tile.units:
                continue
            x, y = world_to_screen(
                tile.center[0] * tile_size, tile.center[1] * tile_size, cam.x, cam.y, cam.zoom
            )
            shift = unit_shift(tile, tile.id in city_tiles)
            x += shift[0] * factor
            y += shift[1] * factor
            if not visible_area.collidepoint(x, y) and not actors:
                continue
            units = visible_units(game_state, tile)
            # Éventer la pile autour du centre et garder la sélection au premier plan.
            spacing = min(10, 16 / max(1, len(units) - 1)) * factor
            center = x
            for index, unit in sorted(
                enumerate(units), key=lambda pair: pair[1] is selected or pair[1] in self.framed_units
            ):
                offset = (index - (len(units) - 1) / 2) * spacing
                if offset:
                    slots[unit] = offset / factor
                if unit in actors:
                    continue
                x = round(center + offset)
                foot = y + _FOOT * factor
                color = tuple(self.get_owner_color(game_state, unit.owner))
                sprite, base = self.get_unit_image(
                    unit.unit_type, color, factor, exhausted=unit.get_opacity() < 1
                )
                screen.blit(base, base.get_rect(center=(x, foot - factor)))
                bottom = foot
                if unit is selected or unit in self.framed_units:
                    self._draw_selection(screen, (x, y), factor)
                    bottom -= factor * int(self._time % _SELECTION_PERIOD * 2 < _SELECTION_PERIOD)
                elif idle and not unit.has_moved and unit.owner == game_state.current_player:
                    bottom -= factor * idle_lift(unit, self._time)
                rect = sprite.get_rect(midbottom=(x, bottom))
                screen.blit(sprite, rect)
                self._draw_hp_bar(
                    screen, x, foot + 2 * factor, unit, factor,
                    is_enemy=are_hostile(game_state, game_state.current_player, unit.owner),
                )
                if self.is_out_of_supply(game_state, unit):
                    self._draw_supply_icon(screen, rect, factor)
                self._draw_order_mark(screen, game_state, unit, rect, factor)
        if actors:
            self._render_actors(screen, game_state, cam, tile_size, factor, selected)

    # --- Animations (voir ui/animation.py) ---

    @staticmethod
    def _on_screen(place, cam, tile_size, factor: int):
        """Position à l'écran d'un point d'animation."""
        x, y = world_to_screen(place.x * tile_size, place.y * tile_size, cam.x, cam.y, cam.zoom)
        return x + place.dx * factor, y + place.dy * factor

    def _render_actors(self, screen, game_state, cam, tile_size, factor: int, selected):
        """Dessine les unités en mouvement, y compris celles qui viennent de quitter le jeu."""
        area = screen.get_clip().inflate(80 * factor, 80 * factor)
        animator = self.animator
        poses = []
        for actor in animator.actors.values():
            pose = actor.pose(animator.now)
            if pose is None:
                continue
            slot = actor.slot if actor.gone else animator.slots.get(actor.unit, 0)
            x, y = self._on_screen(pose.place, cam, tile_size, factor)
            x += (pose.slot + pose.arrival * slot) * factor
            if area.collidepoint(x, y):
                poses.append((y, round(x), actor.unit, pose))
        for y, x, unit, pose in sorted(poses, key=lambda entry: entry[0]):
            foot = round(y) + _FOOT * factor
            color = tuple(self.get_owner_color(game_state, unit.owner))
            if pose.grounded:
                _, base = self.get_unit_image(unit.unit_type, color, factor)
                screen.blit(base, base.get_rect(center=(x, foot - factor)))
                if unit is selected or unit in self.framed_units:
                    self._draw_selection(screen, (x, round(y)), factor)
            name = unit.unit_type.name
            source = team_image(UNIT_SPRITES.get(name, f"units/{name}"), name, color)
            image, height = self._transforms.get(
                source, factor, pose.squash, pose.angle, pose.scale, pose.flip, pose.flash
            )
            center = x + round(pose.sway * factor), foot - round(pose.lift * factor) - height // 2
            self._blit_faded(screen, image, center, pose.alpha)
            if pose.grounded:
                self._draw_hp_bar(
                    screen, x, foot + 2 * factor, unit, factor,
                    is_enemy=are_hostile(game_state, game_state.current_player, unit.owner), hp=pose.hp,
                )
                if self.is_out_of_supply(game_state, unit):
                    self._draw_supply_icon(screen, image.get_rect(center=center), factor)

    @staticmethod
    def _blit_faded(screen, image, center, alpha: float):
        """Pose une image partagée en réglant son opacité, sans la copier."""
        image.set_alpha(max(0, min(255, round(255 * alpha))))
        screen.blit(image, image.get_rect(center=center))

    def render_effects(self, screen, cam, tile_size):
        """Dessine étoiles, poussières, projectiles et onomatopées."""
        animator = self.animator
        if not animator.effects:
            return
        factor = max(1, round(tile_size * cam.zoom / PIXELS_PER_CELL))
        area = screen.get_clip().inflate(20 * factor, 20 * factor)
        for effect in animator.effects:
            if animator.now < effect.start:
                continue
            spot = effect.spot((animator.now - effect.start) / effect.duration)
            center = self._on_screen(spot.place, cam, tile_size, factor)
            if area.collidepoint(center):
                image, _ = self._transforms.get(
                    effect_image(effect.image, effect.color), factor, 0, spot.angle, spot.scale
                )
                self._blit_faded(screen, image, center, spot.alpha)

    # --- Villes ---

    def _city_label(self, city, color, owner_label: str = "", occupied: bool = False):
        """Étiquette d'une ville : son nom sur fond sombre, souligné à la couleur du royaume.

        Occupée, elle le dit en toutes lettres, entre deux épées.
        """
        caption = f"{city.name} — {owner_label}" if owner_label else city.name
        if occupied:
            caption = f"{caption} · OCCUPÉE"
        key = (caption, color)
        if key not in self._labels:
            text = self.font.render(caption, False, (244, 240, 226))
            mark = glyph("swords", C_GOLD) if occupied else None
            left = mark.get_width() + 8 if mark else 5
            label = pygame.Surface((text.get_width() + left + 5, text.get_height() + 1),
                                   pygame.SRCALPHA)
            label.fill((14, 17, 26, 215))
            label.fill((*color, 255), (0, label.get_height() - 3, label.get_width(), 3))
            label.blit(text, (left, -2))
            if mark:
                label.blit(mark, mark.get_rect(midleft=(4, label.get_height() // 2 - 1)))
            self._labels[key] = label
        return self._labels[key]

    def render_cities(self, screen, game_state, cam, tile_size):
        """
        Dessine les noms des villes sur la carte.
        Author : Victor
        """
        scale = tile_size * cam.zoom / PIXELS_PER_CELL
        area = screen.get_clip()
        for city in known_cities(game_state):
            # Récupérer la tuile centrale de la ville
            tile = game_state.map.tiles.get(city.center_tile_id)
            if not tile or not is_tile_known(game_state, tile.id):
                continue
            x, y = world_to_screen(
                tile.center[0] * tile_size, tile.center[1] * tile_size, cam.x, cam.y, cam.zoom
            )
            color = tuple(self.get_owner_color(game_state, city.owner))
            known = is_kingdom_known(game_state, city.owner)
            kingdom = game_state.get_kingdom(city.owner) if known else None
            label = self._city_label(city, color, owner_label=kingdom_map_label(kingdom),
                                     occupied=occupier(game_state, city) is not None)
            rect = label.get_rect(midbottom=(x, y - int(CITY_LABEL_Y * scale)))
            if area.collidepoint(x, y):
                rect.clamp_ip(area)
            if rect.colliderect(area):
                screen.blit(label, rect)

    # --- Dégâts ---

    def add_damage_number(self, tile_id, damage, game_map, tile_size, cam_zoom=1.0, delay=0.0):
        """
        Enregistre un nombre de dégâts flottant centré sur la tuile cible.
        La surface texte est pré-rendue une seule fois ici. `delay` : secondes d'attente, le
        temps que le coup porte à l'écran.
        Author : Victor
        """
        tile = game_map.tiles.get(tile_id)
        if not tile:
            return
        cx, cy = tile.center

        font_size = max(10, int(16 * cam_zoom))
        if font_size not in self._dmg_font_cache:
            self._dmg_font_cache[font_size] = pygame.font.SysFont(None, font_size)
        surf = self._dmg_font_cache[font_size].render(
            f"-{max(1, round(damage))}", True, (255, 50, 50)  # une riposte peut valoir moins de 1
        )

        self.damage_numbers.append({
            "world_x": cx * tile_size,
            "world_y": cy * tile_size,
            "surf": surf,
            "delay": delay,
            "ttl": 1.2,
            "max_ttl": 1.2,
        })

    def render_damage_numbers(self, screen, cam, dt):
        """
        Dessine et fait monter les nombres de dégâts flottants.
        Author : Victor
        """
        if not self.damage_numbers:
            return
        remaining = []
        for entry in self.damage_numbers:
            if entry["delay"] > 0:
                entry["delay"] -= dt
                remaining.append(entry)
                continue
            entry["ttl"] -= dt
            if entry["ttl"] <= 0:
                continue
            remaining.append(entry)

            ratio = entry["ttl"] / entry["max_ttl"]
            elapsed = entry["max_ttl"] - entry["ttl"]

            screen_x, screen_y = world_to_screen(
                entry["world_x"], entry["world_y"], cam.x, cam.y, cam.zoom
            )
            screen_y -= int(elapsed * 40 * cam.zoom)

            surf = entry["surf"]
            surf.set_alpha(int(255 * ratio))
            screen.blit(surf, surf.get_rect(center=(int(screen_x), int(screen_y))))

        self.damage_numbers = remaining
