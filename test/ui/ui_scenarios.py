"""Scénarios d'interface joués avec le vrai pygame (sans écran).

Le reste de la suite remplace pygame par un mock : ces scénarios sont donc lancés
dans un processus séparé par test_ui_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/ui_scenarios.py [nom_du_scenario]
"""
import os
import sys
from enum import Enum

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(_ROOT)
sys.path.insert(0, _ROOT)

import pygame

from config import GameConfig as gc
from core.game_engine import GameEngine
from core.game_state import GameState
from ui.camera import Camera
from ui.renderer import RenderPipeline
from ui.sprites import SPRITE_SIZE
from ui.ui_manager import UIManager
from world.biome import Biome
from world.construction import Construction
from world.unit import UnitType

SCREEN_SIZE = (1280, 720)


class Game:
    """Partie réelle sur une petite carte, avec son interface."""

    def __init__(self):
        self.screen = pygame.display.set_mode(SCREEN_SIZE)
        self.state = GameState(80, 60, seed=3, tile_area=35, log=False)
        self.engine = GameEngine(self.state)
        self.engine.setup_start_units()
        self.camera = Camera()
        self.renderer = RenderPipeline(pygame.font.SysFont(None, 15), gc.BIOME_COLORS)
        self.ui = UIManager(
            self.engine, self.renderer, pygame.font.SysFont(None, 15), self.camera
        )
        self.ui.update_positions(*SCREEN_SIZE)

    def click(self, pos):
        return self.ui.handle_click(pos, self.state.map, UnitType.SOLDIER)

    def draw(self, hovered_tile=None):
        self.renderer.render(self.screen, self.state, self.camera, 2, hovered_tile, 0.016)
        self.ui.draw(self.screen, UnitType.SOLDIER, (0, 0))

    def free_land_tiles(self):
        return [
            t for t in self.state.map.tiles.values()
            if t.biome != Biome.WATER and not t.has_units()
        ]

    def found_player_city(self):
        """Fonde la ville du colon de départ et retourne cette ville."""
        assert self.engine.found_city(self.state.units[0])
        return self.state.cities[0]


def menu_background_click_is_consumed():
    """Un clic entre deux entrées du menu contextuel n'atteint pas la carte."""
    game = Game()
    city = game.found_player_city()
    game.ui.open_construction_menu(game.state.map.tiles[city.center_tile_id])
    rect = game.ui._get_context_menu_rect()
    background = (rect.x + 2, rect.y + 2)
    assert game.click(background) is None
    assert game.ui.is_mouse_over_ui(background)
    assert game.ui._context_menu_visible


def draw_smoke():
    """Un rendu complet, menu contextuel ouvert, ne plante pas."""
    game = Game()
    city = game.found_player_city()
    tile = game.state.map.tiles[city.center_tile_id]
    game.ui.open_construction_menu(tile)
    game.draw(tile)


def units_share_the_same_footprint():
    """Tous les sprites remplissent le même carré, sans marge sur leur grand côté."""
    game = Game()
    for unit_type in UnitType:
        sprite = game.renderer.get_unit_sprite(unit_type)
        assert sprite.get_size() == (SPRITE_SIZE, SPRITE_SIZE), unit_type
        assert max(sprite.get_bounding_rect().size) >= SPRITE_SIZE * 0.98, unit_type


def unit_without_image_gets_a_placeholder():
    """Un type d'unité inconnu du rendu s'affiche avec un repli, sans exception."""
    game = Game()
    game.state.units[0].unit_type = Enum("FutureType", ["CATAPULT"]).CATAPULT
    game.draw()


def building_without_image_gets_a_placeholder():
    """Un bâtiment inconnu du rendu s'affiche avec un repli, sans exception."""
    game = Game()
    names = ["Ferme", "Université", "Fort", "Tour de guet"]
    for tile, name in zip(game.free_land_tiles(), names):
        tile.constructions.append(Construction(name, {}, tile))
    game.renderer.clear_cache()
    game.draw()
    assert sorted(n for _, n in game.renderer._building_tiles) == sorted(names)


SCENARIOS = {
    f.__name__: f
    for f in (
        menu_background_click_is_consumed,
        draw_smoke,
        units_share_the_same_footprint,
        unit_without_image_gets_a_placeholder,
        building_without_image_gets_a_placeholder,
    )
}

if __name__ == "__main__":
    for name in sys.argv[1:] or SCENARIOS:
        SCENARIOS[name]()
        print("OK", name)
