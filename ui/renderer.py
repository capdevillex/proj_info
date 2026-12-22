from pathlib import Path
from typing import Optional

import pygame
from pygame import base

from core.game_state import GameState
from core.systems.logistics import Logistics
from ui.camera import world_to_screen
from ui.roads import draw_roads
from ui.sprites import crop_alpha, load_sprite, resize, supply_warning_icon
from ui.view_mode import is_tile_known, visible_units
from world.construction import Road
from world.map import Map
from world.resources import Resource
from world.tile import Tile
from world.unit import UnitType
from config import GameConfig as gc


img_path = Path(".") / "img"

resource_scaling = {
    "gold": 1.7,
    "iron": 1.7,
    "stone": 2.3,
    "wood": 2.2,
    "food": 2,
    "default": 1.0,
}


# Images des unités, par nom de UnitType. Un type absent reçoit un repli générique.
UNIT_SPRITE_FILES = {
    "SOLDIER": "soldat.png",
    "ARCHER": "archer.png",
    "CAVALRY": "cavalier.png",
    "COLON": "colon.png",
    "BABY": "baby.png",
    "PLANE": "plane.png",
    "BOAT": "boat.png",
    "ARTILLERY": "artillerie.png",
}

# Images des bâtiments, par nom de construction. Même repli que pour les unités.
BUILDING_SPRITE_FILES = {
    "Ferme": "farm2.png",
    "Mine": "mine.png",
    "Scierie": "scierie.png",
    "Université": "universite.png",
    "Fort": "fort.png",
}
BUILDING_SIZE = 2.6  # côté d'un bâtiment, en cellules de la carte (une tuile en fait ~6)

# Icône « hors ravitaillement »
_SUPPLY_ICON_RATIO = 0.45  # taille par rapport à celle de l'unité
_SUPPLY_ICON_MIN = 8  # pixels : lisible de loin sans masquer l'unité


class RenderPipeline:
    def __init__(self, font, biome_colors):
        """
        Author : Victor
        """
        self.show_centers = False

        self._overlay_sf = None
        self.map_sf = None
        self.border_sf = None
        self.resource_sf = None
        self.city_overlay_sf = None
        self.city_border_sf = None
        self.tile_highlights = {}
        self.map_dirty = True
        self.resource_dirty = True
        self.border_dirty = True
        self.city_dirty = True
        self.font = font
        self.biome_colors = biome_colors

        self.fps = 60

        # sprites des unités, tous à la même emprise
        self._unit_sprites = {}
        for unit_type in UnitType:
            self.get_unit_sprite(unit_type)
        self.unit_cache = {}
        self._supply_icons = {}  # taille -> icône « hors ravitaillement »
        self._supplied_tiles = None  # tuiles ravitaillées du joueur, None : à recalculer
        self.damage_numbers = []   # [{world_x, world_y, damage, ttl, max_ttl}]
        self._dmg_font_cache = {}

        # dico avec les images des ressources
        self.rsrc_img = {
            r: crop_alpha(pygame.image.load(img_path / (r.value + ".png")).convert_alpha())
            for r in Resource
            if r != Resource.NONE
        }

        self._scaled_cache = {}

        # sprites des bâtiments (hors routes), et tuiles bâties à dessiner
        self._building_sprites = {}
        for name in BUILDING_SPRITE_FILES:
            self.get_building_sprite(name)
        self._building_cache = {}
        self._building_tiles = []  # [(tuile, nom du bâtiment)]
        self.building_dirty = True

        # Couleurs pour les différents propriétaires de villes
        self.owner_colors = [
            (100, 150, 255),  # Bleu pour joueur 0
            (255, 100, 100),  # Rouge pour joueur 1
            (100, 255, 100),  # Vert pour joueur 2
            (255, 255, 100),  # Jaune pour joueur 3
            (255, 100, 255),  # Magenta pour joueur 4
            (100, 255, 255),  # Cyan pour joueur 5
        ]

    def clear_cache(self):
        """
        Vide les surfaces mises en cache pour forcer un recalcul total.
        Author : Victor
        """
        self.tile_highlights = {}
        self._scaled_cache = {}
        self.map_dirty = True
        self.border_dirty = True
        self.city_dirty = True
        self.resource_dirty = True
        self.building_dirty = True
        self._supplied_tiles = None
        self.map_sf = None
        self.resource_sf = None
        self.border_sf = None
        self.city_overlay_sf = None
        self.city_border_sf = None

    def get_owner_color(self, owner_id):
        """
        Retourne la couleur associée à un propriétaire.
        Author : Victor
        """
        return self.owner_colors[owner_id % len(self.owner_colors)]

    def _apply_red_tint(self, surface, strength=0.50):
        tinted = surface.copy()
        reduce = int(255 * (1 - strength))
        red_layer = pygame.Surface(tinted.get_size(), pygame.SRCALPHA)
        red_layer.fill((255, reduce, reduce, 255))
        tinted.blit(red_layer, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        return tinted

    def get_unit_sprite(self, unit_type):
        """Retourne le sprite d'un type d'unité, ou un repli s'il n'a pas d'image."""
        if unit_type not in self._unit_sprites:
            file_name = UNIT_SPRITE_FILES.get(unit_type.name)
            path = img_path / file_name if file_name else None
            self._unit_sprites[unit_type] = load_sprite(path, unit_type.name)
        return self._unit_sprites[unit_type]

    def get_building_sprite(self, name):
        """Retourne le sprite d'un bâtiment, ou un repli s'il n'a pas d'image."""
        if name not in self._building_sprites:
            file_name = BUILDING_SPRITE_FILES.get(name)
            path = img_path / "buildings" / file_name if file_name else None
            self._building_sprites[name] = load_sprite(path, name)
        return self._building_sprites[name]

    def get_unit_image(self, unit, size, red_tint=False):
        """
        Retourne l'image redimensionnée pour une unité donnée.
        Author : Victor
        """
        key = (unit.unit_type, size, red_tint)
        if key not in self.unit_cache:
            scaled_img = resize(self.get_unit_sprite(unit.unit_type), (size, size))
            if red_tint:
                scaled_img = self._apply_red_tint(scaled_img)
            self.unit_cache[key] = scaled_img
        return self.unit_cache[key]

    def is_out_of_supply(self, game_state, unit) -> bool:
        """
        Indique si une unité du joueur est hors ravitaillement.

        Les tuiles ravitaillées ne sont recalculées qu'après clear_cache(), appelé à
        chaque action et fin de tour. L'ensemble est vide pour un royaume sans ville,
        qui est exempté d'attrition, comme les unités volantes.
        """
        if unit.owner != game_state.current_player or unit.FLY:
            return False
        if self._supplied_tiles is None:
            self._supplied_tiles = Logistics.get_supplied_tiles(game_state, unit.owner)
        return bool(self._supplied_tiles) and unit.tile_id not in self._supplied_tiles

    def _draw_supply_icon(self, screen, img_rect):
        """Signale une unité hors ravitaillement, dans le coin haut droit de son image."""
        size = max(_SUPPLY_ICON_MIN, int(img_rect.width * _SUPPLY_ICON_RATIO))
        if size not in self._supply_icons:
            self._supply_icons[size] = supply_warning_icon(size)
        icon = self._supply_icons[size]
        screen.blit(icon, icon.get_rect(center=(img_rect.right, img_rect.top + size // 4)))

    def build_map_sf(self, game_state: GameState, game_map: Map, tile_size):
        """
        Méthode de pré-render, prépare la surface Pygame sur laquelle rendre la carte
        Author : Victor
        """
        width_px = game_map.width * tile_size
        height_px = game_map.height * tile_size
        surface = pygame.Surface((width_px, height_px))

        for tile in game_map.tiles.values():
            color = self.biome_colors[tile.biome]
            if game_state.use_fow and not (game_state.visibility & (1 << tile.id)):
                # assombrir les tuiles non visibles
                color = tuple(c // 2 for c in color)
            if game_state.use_ti and not (game_state.discovered & (1 << tile.id)):
                # rendre les tuiles non découvertes en gris foncé
                color = (30, 30, 30)
            for x, y in tile.cells:
                surface.fill(
                    color,
                    (x * tile_size, y * tile_size, tile_size, tile_size),
                )
        return surface

    def build_resource_sf(self, game_state, game_map, tile_size):
        """
        Méthode de pré-render, prépare la surface Pygame sur laquelle rendre les ressources des provinces
        Les routes y sont tracées en premier, sous les ressources.
        Author : Victor
        """
        scale = gc.RESOURCE_BASE_SCALE
        width_px = game_map.width * tile_size * scale
        height_px = game_map.height * tile_size * scale
        surface = pygame.Surface((width_px, height_px), pygame.SRCALPHA)
        draw_roads(surface, game_state, tile_size * scale)

        for tile in game_map.tiles.values():
            if not tile.resource or tile.resource == Resource.NONE:
                continue
            if game_state.use_ti and not (game_state.discovered & (1 << tile.id)):
                continue
            if any(not isinstance(c, Road) for c in tile.constructions):
                continue  # masquer la ressource si un bâtiment occupe la tuile
            try:
                scale_factor = resource_scaling.get(
                    tile.resource.value[:-1], resource_scaling["default"]
                )
                target_size = int(
                    tile_size * scale_factor * scale * int(tile.resource.value[-1]) ** 0.5
                )
                base_img = self.rsrc_img[tile.resource]
                img = pygame.transform.scale(
                    base_img,
                    (target_size, target_size * base_img.get_height() // base_img.get_width()),
                )
                world_x = tile.center[0] * tile_size * scale
                world_y = tile.center[1] * tile_size * scale
                surface.blit(
                    img,
                    (
                        int(world_x - target_size // 2),
                        int(
                            world_y
                            - target_size * base_img.get_height() // base_img.get_width() // 2
                        ),
                    ),
                )
            except Exception as e:
                print(f"Erreur ressource {tile.resource.value}: {e}")
        return surface

    def list_building_tiles(self, game_state):
        """Liste les (tuile, nom du bâtiment) à dessiner : routes et terra incognita exclues."""
        buildings = []
        for tile in game_state.map.tiles.values():
            building = next((c for c in tile.constructions if not isinstance(c, Road)), None)
            if building is None:
                continue
            if not is_tile_known(game_state, tile.id):
                continue
            buildings.append((tile, building.name))
        return buildings

    def render_buildings(self, screen, game_state, cam, tile_size):
        """Dessine les bâtiments (hors routes) à l'écran, centrés sur leur tuile."""
        if self.building_dirty:
            self._building_tiles = self.list_building_tiles(game_state)
            self.building_dirty = False

        # même quantification que les unités, pour limiter le nombre de tailles en cache
        size = max(4, int(BUILDING_SIZE * tile_size * cam.zoom // 4) * 4)
        screen_rect = screen.get_rect()
        for tile, name in self._building_tiles:
            center = world_to_screen(
                tile.center[0] * tile_size, tile.center[1] * tile_size, cam.x, cam.y, cam.zoom
            )
            rect = pygame.Rect(0, 0, size, size)
            rect.center = center
            if not rect.colliderect(screen_rect):
                continue
            key = (name, size)
            if key not in self._building_cache:
                self._building_cache[key] = resize(self.get_building_sprite(name), (size, size))
            screen.blit(self._building_cache[key], rect)

    def build_city_overlay_sf(self, game_map, game_state, tile_size):
        """
        Construit une surface avec les teintes de couleur pour les villes.
        Author : Victor
        """
        width_px = game_map.width * tile_size
        height_px = game_map.height * tile_size

        surface = pygame.Surface((width_px, height_px), pygame.SRCALPHA)

        # Pour chaque ville, teinter ses tuiles
        for city in game_state.cities:
            owner_color = self.get_owner_color(city.owner)

            # Créer une couleur semi-transparente pour la teinte
            tint_color = (*owner_color, 60)  # Alpha à 60 pour une teinte légère

            # Teinter toutes les tuiles de la ville
            for tile_id in city.tile_ids:
                if tile_id not in game_map.tiles:
                    continue

                if game_state.use_ti and not (game_state.discovered & (1 << tile_id)):
                    continue

                tile = game_map.tiles[tile_id]

                # Dessiner chaque cellule de la tuile avec la teinte
                for x, y in tile.cells:
                    pygame.draw.rect(
                        surface, tint_color, (x * tile_size, y * tile_size, tile_size, tile_size)
                    )

        return surface

    def build_city_border_sf(self, game_map, game_state, tile_size):
        """
        Construit une surface avec les contours colorés des villes.
        Author : Victor
        """
        width_px = game_map.width * tile_size
        height_px = game_map.height * tile_size

        surface = pygame.Surface((width_px, height_px), pygame.SRCALPHA)

        # Pour chaque ville, dessiner les contours de ses tuiles
        for city in game_state.cities:
            owner_color = self.get_owner_color(city.owner)

            # Créer un set des tuiles de la ville pour vérification rapide
            city_tile_ids = city.tile_ids

            # Parcourir toutes les cellules de toutes les tuiles de la ville
            for tile_id in city_tile_ids:
                if tile_id not in game_map.tiles:
                    continue

                if game_state.use_ti and not (game_state.discovered & (1 << tile_id)):
                    continue

                tile = game_map.tiles[tile_id]

                for x, y in tile.cells:
                    # Vérifier les 4 directions pour dessiner les bordures
                    for dx, dy in [(1, 0), (0, 1), (-1, 0), (0, -1)]:
                        nx, ny = x + dx, y + dy

                        # Si on sort de la carte ou si la cellule voisine n'appartient pas à la ville
                        if 0 <= nx < game_map.width and 0 <= ny < game_map.height:
                            neighbor_tile_id = game_map.grid[ny][nx]

                            # Dessiner une bordure si le voisin n'est pas dans la ville
                            if neighbor_tile_id not in city_tile_ids:
                                px = x * tile_size
                                py = y * tile_size

                                if dx == 1:  # Bordure droite
                                    pygame.draw.line(
                                        surface,
                                        owner_color,
                                        (px + tile_size, py),
                                        (px + tile_size, py + tile_size),
                                        2,
                                    )
                                elif dx == -1:  # Bordure gauche
                                    pygame.draw.line(
                                        surface, owner_color, (px, py), (px, py + tile_size), 2
                                    )
                                elif dy == 1:  # Bordure bas
                                    pygame.draw.line(
                                        surface,
                                        owner_color,
                                        (px, py + tile_size),
                                        (px + tile_size, py + tile_size),
                                        2,
                                    )
                                elif dy == -1:  # Bordure haut
                                    pygame.draw.line(
                                        surface, owner_color, (px, py), (px + tile_size, py), 2
                                    )
                        else:
                            # Bordure de la carte
                            px = x * tile_size
                            py = y * tile_size

                            if dx == 1 and nx >= game_map.width:
                                pygame.draw.line(
                                    surface,
                                    owner_color,
                                    (px + tile_size, py),
                                    (px + tile_size, py + tile_size),
                                    2,
                                )
                            elif dx == -1 and nx < 0:
                                pygame.draw.line(
                                    surface, owner_color, (px, py), (px, py + tile_size), 2
                                )
                            elif dy == 1 and ny >= game_map.height:
                                pygame.draw.line(
                                    surface,
                                    owner_color,
                                    (px, py + tile_size),
                                    (px + tile_size, py + tile_size),
                                    2,
                                )
                            elif dy == -1 and ny < 0:
                                pygame.draw.line(
                                    surface, owner_color, (px, py), (px + tile_size, py), 2
                                )

        return surface

    def build_border_sf(self, game_state, tile_size):
        """
        Méthode de pré-render, prépare la surface Pygame sur laquelle rendre les frontières des provinces
        Author : Victor
        """
        game_map = game_state.map
        width_px = game_map.width * tile_size
        height_px = game_map.height * tile_size

        surface = pygame.Surface((width_px, height_px), pygame.SRCALPHA)

        color = (20, 20, 20)

        for y in range(game_map.height):
            for x in range(game_map.width):
                tile_id = game_map.grid[y][x]

                if game_state.use_ti and not (game_state.discovered & (1 << tile_id)):
                    continue

                for dx, dy in [(1, 0), (0, 1)]:
                    nx, ny = x + dx, y + dy

                    if 0 <= nx < game_map.width and 0 <= ny < game_map.height:
                        if game_map.grid[ny][nx] != tile_id:
                            px = x * tile_size
                            py = y * tile_size

                            if dx == 1:
                                pygame.draw.line(
                                    surface,
                                    color,
                                    (px + tile_size, py),
                                    (px + tile_size, py + tile_size),
                                    1,
                                )
                            if dy == 1:
                                pygame.draw.line(
                                    surface,
                                    color,
                                    (px, py + tile_size),
                                    (px + tile_size, py + tile_size),
                                    1,
                                )
        return surface

    def build_tile_highlight(self, game_state, tile, tile_size):
        """
        Crée une surface unique pour la mise en évidence d'une tuile spécifique.
        Author : Victor, fixed by Xavier
        """
        min_x = min(c[0] for c in tile.cells)
        max_x = max(c[0] for c in tile.cells)
        min_y = min(c[1] for c in tile.cells)
        max_y = max(c[1] for c in tile.cells)

        width = (max_x - min_x + 1) * tile_size
        height = (max_y - min_y + 1) * tile_size

        surface = pygame.Surface((width, height), pygame.SRCALPHA)

        highlight_color = (255, 255, 255, 100)

        if game_state.use_ti and not (game_state.discovered & (1 << tile.id)):
            return surface, (min_x * tile_size, min_y * tile_size)

        for x, y in tile.cells:
            rect = ((x - min_x) * tile_size, (y - min_y) * tile_size, tile_size, tile_size)
            surface.fill(highlight_color, rect)

        return surface, (min_x * tile_size, min_y * tile_size)

    def add_damage_number(self, tile_id, damage, game_map, tile_size, cam_zoom=1.0):
        """
        Enregistre un nombre de dégâts flottant centré sur la tuile cible.
        La surface texte est pré-rendue une seule fois ici.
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

    def _draw_hp_bar(self, screen, cx, cy, unit, bar_w, is_enemy):
        """
        Dessine une barre d'HP sous une unité centrée en (cx, cy).
        Author : Victor
        """
        hp_ratio = max(0.0, unit.hp / unit.BASE_HP)
        bar_y = cy + bar_w // 2 + 2  # sous le sprite, quelle que soit la longueur de la barre
        bar_w *= unit.BASE_HP / 75
        bar_h = max(3, bar_w // 8)

        bg_rect = pygame.Rect(cx - bar_w // 2, bar_y, bar_w, bar_h)
        pygame.draw.rect(screen, (0, 0, 0) if is_enemy else (40, 40, 40), bg_rect)

        if is_enemy:
            color = (210, 40, 40)
        elif hp_ratio > 0.5:
            color = (60, 200, 60)
        elif hp_ratio > 0.25:
            color = (220, 180, 0)
        else:
            color = (210, 40, 40)

        fill_w = max(1, int(bar_w * hp_ratio))
        fill_rect = pygame.Rect(cx - bar_w // 2, bar_y, fill_w, bar_h)
        pygame.draw.rect(screen, color, fill_rect)

    # Méthode pour dessiner les unités
    def render_units(self, screen, game_state, cam, tile_size):
        """
        Dessine toutes les unités de la carte.
        Author : Victor and Xavier (modified multiples times)
        """
        game_map = game_state.map
        for tile in game_map.tiles.values():
            if not tile.has_units():
                continue

            # Position du centre de la tuile
            tile_center_x, tile_center_y = tile.center
            world_x = tile_center_x * tile_size
            world_y = tile_center_y * tile_size

            # Convertir en coordonnées écran
            screen_x, screen_y = world_to_screen(world_x, world_y, cam.x, cam.y, cam.zoom)

            # Arrondir pour mieux centrer
            screen_x = int(screen_x)
            screen_y = int(screen_y)

            # Dessiner chaque unité
            for unit in visible_units(game_state, tile):
                is_enemy = unit.owner != game_state.current_player
                # 1. Calculer la taille souhaitée
                base_diameter = unit.SIZE * 2
                # quantization pour améliorer les performances du cache et éviter les tailles d'image trop petites
                scaled_size = (base_diameter * cam.zoom // 4) * 4
                scaled_size = max(1, int(scaled_size))

                # 2. Récupérer l'image du type à cette taille
                scaled_img = self.get_unit_image(unit, scaled_size, red_tint=is_enemy)

                # 3. Centrer et afficher
                img_rect = scaled_img.get_rect(center=(screen_x, screen_y))

                # Pas de numéro ici, gestion de l'opacité
                opacity = unit.get_opacity()  # Retourne 1.0 ou 0.5
                alpha = int(255 * opacity)
                scaled_img.set_alpha(alpha)
                screen.blit(scaled_img, img_rect)

                # 4. Barre d'HP sous l'unité
                self._draw_hp_bar(screen, screen_x, screen_y, unit, scaled_size, is_enemy)

                # 5. Avertissement de ravitaillement
                if self.is_out_of_supply(game_state, unit):
                    self._draw_supply_icon(screen, img_rect)

    def render_cities(self, screen, game_state, cam, tile_size):
        """
        Dessine les noms des villes sur la carte.
        Author : Victor
        """
        for city in game_state.cities:
            # Récupérer la tuile centrale de la ville
            tile = game_state.map.tiles.get(city.center_tile_id)
            if not tile or not is_tile_known(game_state, tile.id):
                continue

            # Position du centre de la tuile
            tile_center_x, tile_center_y = tile.center
            world_x = tile_center_x * tile_size
            world_y = tile_center_y * tile_size

            # Convertir en coordonnées écran
            screen_x, screen_y = world_to_screen(world_x, world_y, cam.x, cam.y, cam.zoom)
            screen_x = int(screen_x)
            screen_y = int(screen_y)

            # Afficher le nom de la ville si le zoom est suffisant
            if cam.zoom > 0.6:
                city_name_sf = self.font.render(city.name, True, (255, 255, 255))
                name_rect = city_name_sf.get_rect(center=(screen_x, screen_y))

                # Fond semi-transparent pour le texte
                bg_rect = name_rect.inflate(6, 4)
                bg_sf = pygame.Surface((bg_rect.width, bg_rect.height), pygame.SRCALPHA)
                bg_sf.fill((0, 0, 0, 200))
                screen.blit(bg_sf, bg_rect)
                screen.blit(city_name_sf, name_rect)

    def render(self, screen, game_state, cam, tile_size, hovered_tile, dt):
        """
        Author : Victor
        """
        self.render_world(screen, game_state.map, game_state, cam, tile_size)
        self.render_buildings(screen, game_state, cam, tile_size)
        self.render_overlay(screen, game_state, cam, tile_size, hovered_tile)
        self.render_units(screen, game_state, cam, tile_size)
        self.render_cities(screen, game_state, cam, tile_size)
        self.render_damage_numbers(screen, cam, dt)
        # self.render_ui(screen, game_state.map, hovered_tile, dt)

    def render_world(self, screen, game_map, game_state, cam, tile_size):
        """
        Author : Victor
        """
        if self.map_sf is None or self.map_dirty:
            self.map_sf = self.build_map_sf(game_state, game_map, tile_size)
            self.map_dirty = False

        if self.resource_sf is None or self.resource_dirty:
            self.resource_sf = self.build_resource_sf(game_state, game_map, tile_size)
            self.resource_dirty = False

        if self.border_sf is None or self.border_dirty:
            self.border_sf = self.build_border_sf(game_state, tile_size)
            self.border_dirty = False

        # Construire les surfaces de villes si nécessaire
        if self.city_overlay_sf is None or self.city_dirty:
            self.city_overlay_sf = self.build_city_overlay_sf(game_map, game_state, tile_size)
            self.city_border_sf = self.build_city_border_sf(game_map, game_state, tile_size)
            self.city_dirty = False

        window_w, window_h = pygame.display.get_window_size()
        view_w = window_w - gc.SIDEBAR_WIDTH
        view_h = window_h - gc.STATUS_H
        view_rect = pygame.Rect(
            int(cam.x),
            int(cam.y),
            int(view_w / cam.zoom),
            int(view_h / cam.zoom),
        )
        map_rect = self.map_sf.get_rect()

        clipped = view_rect.clip(map_rect)
        if clipped.width <= 0 or clipped.height <= 0:
            return

        offset_x = (clipped.x - view_rect.x) * cam.zoom + gc.SIDEBAR_WIDTH
        offset_y = (clipped.y - view_rect.y) * cam.zoom

        sub = self.map_sf.subsurface(clipped)
        cache_key = (round(cam.zoom, 3), clipped.topleft, clipped.size)
        target_size = (int(clipped.width * cam.zoom), int(clipped.height * cam.zoom))
        if cache_key not in self._scaled_cache:
            self._scaled_cache[cache_key] = pygame.transform.scale(sub, target_size)
        scaled = self._scaled_cache[cache_key]
        screen.blit(scaled, (offset_x, offset_y))

        # Rendu des ressources (pré-render)
        scale = gc.RESOURCE_BASE_SCALE

        # convertir le clipped en coordonnées haute résolution
        clipped_scaled = pygame.Rect(
            clipped.x * scale,
            clipped.y * scale,
            clipped.width * scale,
            clipped.height * scale,
        )
        sub_res = self.resource_sf.subsurface(clipped_scaled)
        scaled_res = pygame.transform.scale(
            sub_res,
            (
                int(clipped.width * cam.zoom),
                int(clipped.height * cam.zoom),
            ),
        )
        screen.blit(scaled_res, (offset_x, offset_y))

        # Dessiner la teinte des villes
        if self.city_overlay_sf:
            sub_city = self.city_overlay_sf.subsurface(clipped)
            scaled_city = pygame.transform.scale(
                sub_city,
                (
                    int(clipped.width * cam.zoom),
                    int(clipped.height * cam.zoom),
                ),
            )
            screen.blit(scaled_city, (offset_x, offset_y))

        self.last_view_rect = view_rect
        self.last_clipped = clipped
        self.last_offset = (offset_x, offset_y)

        # Dessiner les bordures de tuiles normales
        if cam.zoom > 1.2:
            sub_b = self.border_sf.subsurface(clipped)
            scaled_b = pygame.transform.scale(
                sub_b,
                (
                    int(clipped.width * cam.zoom),
                    int(clipped.height * cam.zoom),
                ),
            )
            screen.blit(scaled_b, (offset_x, offset_y))

        # Dessiner les bordures de villes (toujours visibles)
        if self.city_border_sf:
            sub_city_border = self.city_border_sf.subsurface(clipped)
            scaled_city_border = pygame.transform.scale(
                sub_city_border,
                (
                    int(clipped.width * cam.zoom),
                    int(clipped.height * cam.zoom),
                ),
            )
            screen.blit(scaled_city_border, (offset_x, offset_y))

    def render_overlay(self, screen, game_state, cam, tile_size, hovered_tile):
        """
        Author : Victor
        """
        if not hovered_tile:
            return

        if hovered_tile.id not in self.tile_highlights:
            self.tile_highlights[hovered_tile.id] = self.build_tile_highlight(
                game_state, hovered_tile, tile_size
            )

        highlight_surf, (world_x, world_y) = self.tile_highlights[hovered_tile.id]
        view_rect = self.last_view_rect
        offset_x, offset_y = self.last_offset

        rel_x = world_x - view_rect.x
        rel_y = world_y - view_rect.y

        screen_x = rel_x * cam.zoom + offset_x
        screen_y = rel_y * cam.zoom + offset_y

        new_size = (
            int(highlight_surf.get_width() * cam.zoom),
            int(highlight_surf.get_height() * cam.zoom),
        )

        scaled_surf = pygame.transform.scale(highlight_surf, new_size)
        screen.blit(scaled_surf, (screen_x, screen_y))

    def render_reachable_tiles(self, screen, game_map, cam, tile_size, reachable_tile_ids):
        """
        Affiche un overlay bleu transparent sur les tuiles accessibles (mouvement).
        Author : Xavier
        """
        if not reachable_tile_ids:
            return

        view_rect = self.last_view_rect
        offset_x, offset_y = self.last_offset

        # Créer UNE surface overlay
        if self._overlay_sf is None or self._overlay_sf.get_size() != screen.get_size():
            self._overlay_sf = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        self._overlay_sf.fill((0, 0, 0, 0))

        for tile_id in reachable_tile_ids:
            tile = game_map.tiles[tile_id]

            # Pour CHAQUE cellule de la tuile
            for cell_x, cell_y in tile.cells:
                # Convertir en coordonnées monde
                world_x = cell_x * tile_size
                world_y = cell_y * tile_size

                # Convertir en coordonnées écran
                rel_x = world_x - view_rect.x
                rel_y = world_y - view_rect.y
                screen_x = rel_x * cam.zoom + offset_x
                screen_y = rel_y * cam.zoom + offset_y

                # Taille du rectangle
                rect_width = int(tile_size * cam.zoom)
                rect_height = int(tile_size * cam.zoom)

                # Dessiner LE RECTANGLE BLEU directement
                pygame.draw.rect(
                    self._overlay_sf,
                    (100, 150, 255, 80),
                    (int(screen_x), int(screen_y), rect_width, rect_height),
                )

        # Blitter l'overlay sur l'écran UNE SEULE FOIS
        screen.blit(self._overlay_sf, (0, 0))

    def render_attackable_tiles(self, screen, game_map, cam, tile_size, attackable_tile_ids):
        """
        Affiche un overlay rouge transparent sur les tuiles attaquables (combat avec unités ennemies).
        Author : Xavier, optimised by Victor
        """
        if not attackable_tile_ids:
            return

        view_rect = self.last_view_rect
        offset_x, offset_y = self.last_offset

        # Créer UNE surface overlay
        overlay_sf = pygame.Surface(screen.get_size(), pygame.SRCALPHA)

        for tile_id in attackable_tile_ids:
            tile = game_map.tiles[tile_id]

            # Pour CHAQUE cellule de la tuile
            for cell_x, cell_y in tile.cells:
                # Convertir en coordonnées monde
                world_x = cell_x * tile_size
                world_y = cell_y * tile_size

                # Convertir en coordonnées écran
                rel_x = world_x - view_rect.x
                rel_y = world_y - view_rect.y
                screen_x = rel_x * cam.zoom + offset_x
                screen_y = rel_y * cam.zoom + offset_y

                # Taille du rectangle
                rect_width = int(tile_size * cam.zoom)
                rect_height = int(tile_size * cam.zoom)

                # Dessiner LE RECTANGLE ROUGE directement (avec même opacité que le bleu)
                pygame.draw.rect(
                    overlay_sf,
                    (255, 100, 100, 80),  # RGBA: Rouge avec opacité 80
                    (int(screen_x), int(screen_y), rect_width, rect_height),
                )

        # Blitter l'overlay sur l'écran UNE SEULE FOIS
        screen.blit(overlay_sf, (0, 0))

    def render_ui(self, screen, game_map, hovered_tile: Tile, dt):
        """
        Author : Victor, enhanced by Xavier
        """
        if hovered_tile:
            text_info = self.font.render(
                f"Tile {hovered_tile.id:>5} | {hovered_tile.biome.name:>8} | {hovered_tile.resource.name:>7}| {hovered_tile.area}",
                True,
                (255, 255, 255),
            )
            screen.blit(text_info, (gc.SIDEBAR_WIDTH + 10, 70))

        self.fps = (self.fps * 0.85) + (1 / dt * (1 - 0.85))
        text_FPS = self.font.render(
            f"FPS : {self.fps:.1f} | seed {game_map.seed}",
            True,
            (255, 255, 255),
        )
        screen.blit(text_FPS, (gc.SIDEBAR_WIDTH + 10, 90))
