"""Scénarios d'interface joués avec le vrai pygame (sans écran).

Le reste de la suite remplace pygame par un mock : ces scénarios sont donc lancés
dans un processus séparé par test_ui_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/ui_scenarios.py [nom_du_scenario]
"""
import io
import math
import os
import shutil
import sys
import tempfile
import traceback
from enum import Enum
from itertools import chain
from pathlib import Path
from types import SimpleNamespace

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
# Ne pas lire ni changer les réglages de la personne qui lance les tests
_CONFIG = tempfile.TemporaryDirectory()
os.environ["XDG_CONFIG_HOME"] = _CONFIG.name

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(_ROOT)
sys.path.insert(0, _ROOT)

import numpy as np
import pygame

from config import GameConfig as gc
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import LIMITS, GameSettings
from core.persistence import load_game, save_game
from core.saves import QUICK_FILE
from core.relations import Proposal, Status, are_hostile
from core.systems.events import GameEvent
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from core.systems.networks import network_of
from core.systems.sea_routes import sea_reach
from ui import audio, end_screen, main, ui_manager
from ui.audio import TITLES, Audio
from ui.camera import Camera, world_to_screen
from ui.city_sites import FOREIGN, OWN, hatch_codes
from ui.control_marks import BY_FORT, BY_UNIT, mark_codes
from ui.end_screen import EndScreen
from ui.renderer import RenderPipeline, View
from ui.terrain import Terrain, PIXELS_PER_CELL
from ui.world_image import WorldImage
from ui.scale import SCALES, Display, logical_size
from ui.sound_panel import SoundPanel
from ui.start_screen import ROWS, StartScreen
from ui.status_bar import status_hints
from ui.fonts import HEADING, TITLE, text_width
from ui.ui_manager import UIManager
from ui.ui_utils import compute_tile_size, get_hovered_tile
from ui.tooltip_content import city_section
from ui.view_mode import ViewMode
from ui.widgets import keycap_width
from world.biome import Biome
from world.city import City
from world.construction import Construction, Fort, Port, Road
from world.resources import Resource
from world.kingdom import Kingdom
from world.selector import UnitSelector
from world.technology import TECH_TREE
from world.unit import UnitType

SCREEN_SIZE = (1280, 720)
main.SAVES = Path(_CONFIG.name) / "saves"  # jamais les vraies sauvegardes
_setup_game = main._setup_game


def _setup_at_war(*args, **kwargs):
    """Partie neuve où tous sont ennemis, comme le supposent les scénarios de combat."""
    state, engine = _setup_game(*args, **kwargs)
    state.diplomacy.default = Status.WAR
    return state, engine


main._setup_game = _setup_at_war


class Game:
    """Partie réelle sur une petite carte, avec son interface."""

    def __init__(self):
        self.screen = pygame.display.set_mode(SCREEN_SIZE)
        self.state = GameState(80, 60, seed=3, tile_area=35, log=False)
        self.state.diplomacy.default = Status.WAR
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

    def hover(self, pos, frames=20):
        """Laisse la souris immobile pendant quelques images."""
        for _ in range(frames):
            self.ui.update(pos, 0.05)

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


def kingdoms_are_drawn_in_their_own_color():
    """La bordure et la teinte d'une ville ont la couleur de son royaume, quel que soit son id."""
    game = Game()
    city = game.found_player_city()
    game.state.add_kingdom(Kingdom(7, "Nomades", (150, 240, 50), is_ai=True))
    for owner, color in ((0, game.state.kingdoms[0].color), (7, (150, 240, 50))):
        city.owner = owner
        world = game.renderer.world
        world.update(game.state)
        borders = world._territory
        colors = {borders.get_at((x, y))[:3] for x in range(borders.get_width()) for y in range(borders.get_height())}
        assert color in colors
    assert game.renderer.get_owner_color(game.state, 42)  # propriétaire non enregistré


def units_scale_without_blurring():
    game = Game()
    color = (150, 240, 50)
    for unit_type in UnitType:
        sprite, base = game.renderer.get_unit_image(unit_type, color, 1)
        enlarged = game.renderer.get_unit_image(unit_type, color, 3)
        for original, scaled in zip((sprite, base), enlarged):
            assert original.get_bounding_rect().width > 0
            expected = pygame.transform.scale_by(original, 3)
            assert pygame.image.tobytes(scaled, "RGBA") == pygame.image.tobytes(expected, "RGBA")


def terrain_refresh_matches_rebuild():
    state = Game().state
    terrain = Terrain(state.map)
    assert terrain.ids.shape == (60 * PIXELS_PER_CELL, 80 * PIXELS_PER_CELL)
    assert not terrain.refresh()
    tile = next(t for t in state.map.tiles.values() if t.biome == Biome.PLAIN)
    tile.resource = Resource.NONE if tile.resource != Resource.NONE else Resource.WOOD3
    assert terrain.refresh()
    assert pygame.image.tobytes(terrain.surface, "RGB") == pygame.image.tobytes(
        Terrain(state.map).surface, "RGB"
    )
    tile.biome = Biome.WATER
    assert terrain.refresh()
    assert pygame.image.tobytes(terrain.surface, "RGB") == pygame.image.tobytes(
        Terrain(state.map).surface, "RGB"
    )


def world_fog_matches_rebuild():
    game = Game()
    state, world = game.state, game.renderer.world
    state.use_fow = state.use_ti = True
    state.visibility = state.discovered = 0
    world.update(state)
    version = world.version
    world.update(state)
    assert world.version == version
    for tile_id in list(state.map.tiles)[::20]:
        state.visibility = 1 << tile_id
        state.discovered |= state.visibility
        world.update(state)
        fresh = WorldImage(game.renderer.get_owner_color)
        fresh.update(state)
        assert pygame.image.tobytes(world.surface, "RGB") == pygame.image.tobytes(
            fresh.surface, "RGB"
        )


def changes_out_of_sight_stay_hidden():
    """Découverte mais hors de vue, une tuile garde sur la carte ce qu'on y a vu en dernier."""
    game = Game()
    state, engine, world = game.state, game.engine, game.renderer.world
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    capital = game.found_player_city()
    far = max(game.free_land_tiles(), key=lambda t: state.map.dist(capital.center_tile_id, t.id))
    state.use_fow = state.use_ti = True
    state.discovered = (1 << (max(state.map.tiles) + 1)) - 1
    state.update_fow()
    assert not state.visibility >> far.id & 1
    world.update(state)
    before = pygame.image.tobytes(world.surface, "RGB")
    sites = game.renderer._city_sites.find(state, 0)

    state.add_city(City("Loin", 1, far.id, state))
    far.constructions.append(Fort(far))
    state.update_fow()
    world.update(state)
    assert pygame.image.tobytes(world.surface, "RGB") == before  # la minicarte lit cette image
    assert game.renderer._city_sites.find(state, 0) == sites

    engine.spawn_unit(UnitType.PLANE, far.id, 0)  # vue : la carte se met à jour
    state.update_fow()
    world.update(state)
    assert pygame.image.tobytes(world.surface, "RGB") != before


def roads_stay_on_land():
    game = Game()
    state, world = game.state, game.renderer.world
    state.use_ti = state.use_fow = False
    world.update(state)
    initial = pygame.image.tobytes(world.surface, "RGB")
    for tile in state.map.tiles.values():
        tile.constructions.append(Road(tile))
    world.update(state)
    water = world._terrain.water_pixels().T
    alpha = pygame.surfarray.array_alpha(world._road_layer)
    assert water.any() and alpha.any()
    assert not alpha[water].any()
    for tile in state.map.tiles.values():
        tile.constructions.pop()
    world.update(state)
    assert pygame.image.tobytes(world.surface, "RGB") == initial


def _two_shores(game):
    """Deux villes du joueur 0 aux territoires d'une tuile, séparées par une à trois tuiles d'eau."""
    tiles = game.state.map.tiles
    for start in sorted(tiles):
        if not tiles[start].is_water():
            for end, water in sea_reach(tiles, start).items():
                if end not in tiles[start].neighbors:
                    for name, tile_id in (("Rive", start), ("Large", end)):
                        game.state.add_city(City(name, 0, tile_id, game.state))
                    return tiles[start], tiles[end], water
    raise AssertionError("aucun détroit sur cette carte")


def sea_lanes_follow_the_ports():
    """Le tracé reste en mer, et suit construction, capture, brouillard et chargement."""
    game = Game()
    state, world = game.state, game.renderer.world
    state.use_ti = state.use_fow = False
    west, east, water = _two_shores(game)
    world.update(state)
    initial = pygame.image.tobytes(world.surface, "RGB")

    def matches_rebuild():
        world.update(state)
        fresh = WorldImage(game.renderer.get_owner_color)
        fresh.update(state)
        shown = pygame.image.tobytes(world.surface, "RGB")
        assert shown == pygame.image.tobytes(fresh.surface, "RGB")
        return shown

    west.constructions += [Road(west), Construction("Ferme", {}, west), Port(west)]
    matches_rebuild()
    assert not world._sea_lanes
    labels = [label for *_, label, _ in world._objects]
    assert labels.count("Port") == 1 and "Rive" in labels  # le port ne masque pas la ville
    east.constructions.append(Port(east))
    linked = matches_rebuild()
    [lane] = world._sea_lanes
    assert len(lane) == len(water) + 2
    west.constructions.pop(0)  # sans route, il ne reste que le tracé maritime
    world.update(state)
    alpha = pygame.surfarray.array_alpha(world._road_layer)
    sea = world._terrain.water_pixels().T
    assert alpha[sea].any() and not alpha[~sea].any()
    west.constructions.insert(0, Road(west))

    with tempfile.TemporaryDirectory() as folder:
        save_game(state, f"{folder}/partie.json")
        loaded = load_game(f"{folder}/partie.json")
    loaded.use_ti = loaded.use_fow = False
    fresh = WorldImage(game.renderer.get_owner_color)
    fresh.update(loaded)
    assert fresh._sea_lanes == world._sea_lanes

    state.cities[-1].owner = 1  # prise par un autre royaume
    assert matches_rebuild() != linked and not world._sea_lanes
    state.cities[-2].owner = 1
    matches_rebuild()
    assert len(world._sea_lanes) == 1
    state.use_ti = True  # liaison adverse : cachée tant qu'une tuile du trajet est inconnue
    state.discovered = ~(1 << water[0]) & (1 << len(state.map.tiles)) - 1
    matches_rebuild()
    assert not world._sea_lanes
    state.use_ti = False
    state.cities[-2].owner = state.cities[-1].owner = 0
    west.constructions.clear()
    east.constructions.clear()
    assert matches_rebuild() == initial


def port_is_offered_on_the_coast_and_links_two_cities():
    """Le menu propose le port au bord de l'eau, et l'infobulle dit ce qu'il relie."""
    game = Game()
    state = game.state
    state.use_ti = state.use_fow = False
    west, east, _ = _two_shores(game)
    for city in state.cities:
        city.stock.update(wood=20, stone=20)
    inland = next(
        t for t in game.free_land_tiles()
        if not any(state.map.tiles[n].is_water() for n in t.neighbors)
    )
    state.cities[-1].tile_ids.add(inland.id)

    def offered(tile):
        game.ui.open_construction_menu(tile)
        return [e for e in game.ui._context_all_btns if e[1:3] == ("build", "Port")]

    def tooltip(pos):
        lines = [text for s in game.ui._tooltip_sections(pos) for text, _ in s.lines]
        return "\n".join(lines)

    assert not offered(inland)
    for tile, expected in ((west, "Il faudra aussi un port à Large"), (east, "Reliera Rive")):
        [entry] = offered(tile)
        game.draw()
        assert expected in tooltip(entry[0].rect.center)
        action, name, target = game.click(entry[0].rect.center)
        assert action == "build" and game.engine.build_construction(target, name, 0)
        assert [c.name for c in tile.constructions] == ["Port"] and not offered(tile)
    game.ui.close_construction_menu()
    game.ui.hovered_tile = west
    assert "Route maritime vers Large" in tooltip((640, 5))
    assert len(network_of(state, state.cities[0]).cities) == 2


def stacked_units_have_distinct_positions():
    game = Game()
    state, renderer = game.state, game.renderer
    state.use_ti = state.use_fow = False
    first = state.units[0]
    second = game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 0)
    tile = state.map.tiles[first.tile_id]
    state.map.tiles[second.tile_id].remove_unit(second)
    tile.add_unit(second)
    renderer.clear_effects()  # sans l'animation d'arrivée
    positions = {}
    renderer._draw_hp_bar = lambda screen, x, y, unit, *args, **kwargs: positions.update(
        {id(unit): (x, y)}
    )
    renderer.render_units(game.screen, state, game.camera, 2, selected=first)
    assert positions[id(first)] != positions[id(second)]


def unit_without_image_gets_a_placeholder():
    """Un type d'unité inconnu du rendu s'affiche avec un repli, sans exception."""
    game = Game()
    game.state.units[0].unit_type = Enum("FutureType", ["CATAPULT"]).CATAPULT
    game.draw()


def building_without_image_gets_a_placeholder():
    """Un bâtiment inconnu du rendu s'affiche avec un repli, sans exception."""
    game = Game()
    game.ui.set_view_mode(ViewMode.ADMIN)
    names = ["Ferme", "Université", "Fort", "Tour de guet"]
    for tile, name in zip(game.free_land_tiles(), names):
        tile.constructions.append(Construction(name, {}, tile))
    game.renderer.clear_cache()
    game.draw()
    assert sorted(label for _, _, path, label, _ in game.renderer.world._objects
                  if path.startswith("buildings/")) == sorted(names)


def player_mode_by_default():
    """Mode Joueur par défaut : FoW et TI actifs, boutons Admin sans effet."""
    game = Game()
    assert game.ui.view_mode is ViewMode.PLAYER
    assert game.state.use_fow and game.state.use_ti
    for button in game.ui._admin_buttons:
        assert game.click(button.rect.center) is None
        assert game.ui.is_mouse_over_ui(button.rect.center)
    assert game.ui.get_placement_owner() is None
    assert game.state.use_fow and game.state.use_ti
    assert not game.ui.can_control(1)


def admin_mode_round_trip():
    """Le mode Admin voit tout, et le quitter rétablit l'état du mode Joueur."""
    game = Game()
    assert game.click(game.ui.view_mode_button.rect.center) == "toggle_view_mode"
    game.ui.set_view_mode(ViewMode.ADMIN)
    assert not game.state.use_fow and not game.state.use_ti
    assert game.ui.can_control(1)
    game.click(game.ui.toogle_fow_button.rect.center)
    assert game.state.use_fow and not game.state.use_ti
    game.click(game.ui.placement_button.rect.center)
    assert game.ui.get_placement_owner() == 0
    game.ui.set_view_mode(ViewMode.PLAYER)
    assert game.state.use_fow and game.state.use_ti
    assert game.ui.get_placement_owner() is None


def placing_enemy_creates_a_kingdom_once():
    """Placer un ennemi sans royaume adverse en crée un, réutilisé ensuite."""
    game = Game()
    game.ui.set_view_mode(ViewMode.ADMIN)
    assert len(game.state.kingdoms) == 1
    game.click(game.ui.placement_button_enn.rect.center)
    owner = game.ui.get_placement_owner()
    assert game.state.get_kingdom(owner) is not None and owner != 0
    assert game.ui.get_placement_owner() == owner
    assert len(game.state.kingdoms) == 2
    assert game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, owner)
    game.engine.end_turn()


def new_game_keeps_the_mode():
    """Changer de partie (R, F9) applique le mode courant au nouvel état."""
    game = Game()
    state = GameState(80, 60, seed=4, tile_area=35, log=False)
    game.ui.game_engine = GameEngine(state)
    assert state.use_fow and state.use_ti


def tooltips_draw_on_tile_and_menu():
    """L'infobulle attend le délai, puis s'affiche sur une tuile et sur le menu."""
    game = Game()
    city = game.found_player_city()
    tile = game.state.map.tiles[city.center_tile_id]
    ui = game.ui
    ui.hovered_tile = tile
    on_map = (300, 650)
    ui.update(on_map, 0.05)
    assert not ui.tooltip.visible
    game.hover(on_map)
    assert ui.tooltip.visible
    ui.draw(game.screen, UnitType.SOLDIER, on_map)

    ui.open_construction_menu(tile)
    game.hover(on_map)
    assert not ui.tooltip.visible
    on_entry = ui._context_all_btns[0][0].rect.center
    game.hover(on_entry)
    assert ui.tooltip.visible
    ui.draw(game.screen, UnitType.SOLDIER, on_entry)


def menu_covers_the_buttons_below():
    """Le menu ouvert reçoit les clics destinés aux boutons qu'il recouvre."""
    game = Game()
    city = game.found_player_city()
    game.ui.open_construction_menu(game.state.map.tiles[city.center_tile_id])
    entry = next(e[0] for e in game.ui._context_all_btns if e[1] == "build")
    game.ui.next_turn_button.rect.center = entry.rect.center
    action = game.click(entry.rect.center)
    assert isinstance(action, tuple) and action[0] == "build"


def end_screen_is_modal_until_the_player_continues():
    """L'écran de fin consomme les entrées, sauf nouvelle partie, sauvegarde et chargement."""
    game = Game()
    game.state.winner, game.state.victory_type, game.state.victory_turn = 0, "wealth", 42
    end_screen = EndScreen()
    assert game.engine.game_over_pending
    end_screen.draw(game.screen, game.state, dt=1.0)  # le délai d'apparition est passé

    def send(event_type, **attributes):
        return end_screen.handle_event(pygame.event.Event(event_type, attributes), game.engine)

    def click(pos):
        send(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)
        return send(pygame.MOUSEBUTTONUP, button=1, pos=pos)

    assert send(pygame.KEYDOWN, key=pygame.K_SPACE)
    assert click((0, 0))
    assert not any(send(pygame.KEYDOWN, key=k) for k in (pygame.K_r, pygame.K_F5, pygame.K_F9))
    assert not send(pygame.VIDEORESIZE)
    assert game.engine.game_over_pending

    pygame.event.clear()
    assert click(end_screen.new_game_button.rect.center)
    assert [e.key for e in pygame.event.get(pygame.KEYDOWN)] == [pygame.K_r]
    assert click(end_screen.continue_button.rect.center)
    assert not game.engine.game_over_pending


def hud_fits_every_window():
    """À toutes les échelles, rien ne se chevauche et chaque bouton répond là où il est dessiné."""
    game = Game()
    game.found_player_city()
    sizes = {logical_size(window, scale) for scale in SCALES
             for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))}
    for size in sorted(sizes):
        screen = pygame.Surface(size)
        for mode in ViewMode:
            ui = game.ui
            ui.set_view_mode(mode)
            ui.update_positions(*size)
            ui.draw(screen, UnitType.ARTILLERY, (0, 0))
            status = pygame.Rect(0, size[1] - gc.STATUS_H, size[0], gc.STATUS_H)
            rects = [b.rect for b in (*ui._sidebar_buttons(), ui.quit_button, ui.next_turn_button,
                                      ui.diplomacy_button, ui.victory_button, ui.help_button)]
            rects += [ui._turn_indicator_rect(), status]
            if ui._sidebar_hints:  # sinon les raccourcis passent dans la barre de statut
                top = ui._hints_top(len(ui._sidebar_hints))
                rects.append(pygame.Rect(0, top, gc.SIDEBAR_WIDTH, status.y - top))
            for i, rect in enumerate(rects):
                assert screen.get_rect().contains(rect), (size, mode, rect)
                assert rect.collidelist(rects[:i]) == -1, (size, mode, rect)
                for x, y in (rect.topleft, (rect.right - 1, rect.bottom - 1)):
                    assert ui.is_mouse_over_ui((x, y)), (size, mode, rect)
            assert not ui.is_mouse_over_ui((gc.SIDEBAR_WIDTH, size[1] // 2))  # déjà la carte
            assert not ui.is_mouse_over_ui((gc.SIDEBAR_WIDTH, status.y - 1))


def shortcuts_are_all_listed():
    """La liste nomme chaque touche une fois, sans rien couper, dès 1280 x 720 en mode Joueur."""
    game = Game()
    ui, screen = game.ui, pygame.Surface((1280, 720))
    ui.update_positions(1280, 720)
    ui.draw(screen, UnitType.ARTILLERY, (0, 0))
    hints = status_hints(ViewMode.PLAYER, "")
    assert ui._sidebar_hints == hints
    for mode in ViewMode:
        keys = [key for hint in status_hints(mode, "Artillerie")
                for key in hint.split(" : ", 1)[0].split("/")]
        assert len(keys) == len(set(keys))
        assert {"H", "T", "I", "P", "V", "R", "M", "F1", "F2", "F5", "F9", "F6", "F7", "F8"} <= set(keys)
    for hint in hints:
        key, action = hint.split(" : ", 1)
        assert keycap_width(key) + 6 + text_width(action[0].upper() + action[1:]) <= ui_manager._SIDE_BTN_W, hint


def sidebar_survives_large_numbers_and_long_names():
    """Nom, quantité et capacité d'une ressource gardent chacun leur place."""
    game = Game()
    ui, written = game.ui, []
    original = ui_manager.draw_text

    def spy(*args, **kwargs):
        written.append(original(*args, **kwargs))
        return written[-1]

    ui_manager.draw_text = spy
    try:
        game.state.kingdoms[0].name = "Saint-Empire de Constantinople"
        for value, capacity in ((0, 10), (749, 800), (144, 3325), (99999, 99999), (-12345.5, 99999)):
            ui._get_resources = lambda: SimpleNamespace(capacity=lambda name: capacity)
            written.clear()
            ui._draw_resource_row(game.screen, 196, "food", value, 100)
            assert all(196 >= r.right and r.left >= 0 for r in written)
            assert all(r.collidelist(written[:i]) == -1 for i, r in enumerate(written)), written
        written.clear()
        ui._draw_player_header(game.screen, gc.SIDEBAR_WIDTH)
        ui._draw_turn_indicator(game.screen)
        header, indicator = pygame.Rect(0, 0, gc.SIDEBAR_WIDTH, 60), ui._turn_indicator_rect()
        assert all(header.contains(r) or indicator.contains(r) for r in written), written
    finally:
        ui_manager.draw_text = original


def research_button_texts_never_touch():
    """Titre, technologie, avancement, durée et jauge gardent chacun leur place."""
    game = Game()
    ui, kingdom = game.ui, game.state.kingdoms[0]
    drawn, texts = [], []
    originals = ui_manager.draw_text, ui_manager.draw_glyph, ui_manager.gauge

    def spy_text(surface, text, *args, **kwargs):
        texts.append(text)
        drawn.append(originals[0](surface, text, *args, **kwargs))
        return drawn[-1]

    def spy_glyph(*args, **kwargs):
        drawn.append(originals[1](*args, **kwargs))
        return drawn[-1]

    def spy_gauge(surface, rect, *args):
        drawn.append(rect)
        originals[2](surface, rect, *args)

    sizes = {logical_size(window, scale) for scale in SCALES
             for window in ((888, 500), (1920, 1080), (3840, 2160))}
    ui_manager.draw_text, ui_manager.draw_glyph, ui_manager.gauge = spy_text, spy_glyph, spy_gauge
    science = ui_manager.Research.science_per_turn
    try:
        for size in sorted(sizes):
            screen = pygame.Surface(size)
            ui.update_positions(*size)
            for tech in TECH_TREE.values():
                kingdom.current_research, kingdom.research_progress = tech.id, tech.cost - 1
                for per_turn, progress in ((0, tech.cost - 1), (1, 0), (999, tech.cost - 1)):
                    kingdom.research_progress = progress
                    ui_manager.Research.science_per_turn = staticmethod(lambda *_: per_turn)
                    drawn.clear()
                    texts.clear()
                    ui._draw_research_button(screen)
                    assert tech.name in texts and len(drawn) == 6, texts  # rien n'est raccourci
                    for i, rect in enumerate(drawn):
                        assert ui.research_button.rect.contains(rect), (texts, rect)
                        near = [r for r in drawn[:i] if r.top < rect.bottom and rect.top < r.bottom]
                        for other in near:  # sur une même ligne : un vrai espace
                            same_line = abs(other.centery - rect.centery) < 8
                            assert not same_line or not other.inflate(6, 0).colliderect(rect), texts
                    gauge_rect = next(r for r in drawn if r.height == 8)
                    assert gauge_rect.width >= 60, texts
    finally:
        ui_manager.draw_text, ui_manager.draw_glyph, ui_manager.gauge = originals
        ui_manager.Research.science_per_turn = staticmethod(science)


def city_tooltip_fits_the_default_window():
    """L'infobulle la plus longue, une ville et son unité, reste entière en 888x500."""
    game = Game()
    city = game.found_player_city()
    tile = game.state.map.tiles[city.center_tile_id]
    size = gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT
    assert game.engine.spawn_unit(UnitType.SOLDIER, tile.id, 0)
    game.ui.update_positions(*size)
    game.ui.hovered_tile = tile
    game.ui.tooltip.draw(pygame.Surface(size), (400, 200), game.ui._tooltip_sections((400, 200)),
                         (4, 4, size[0] - 4, size[1] - gc.STATUS_H - 4))
    assert game.ui.tooltip._surface.get_height() <= size[1] - gc.STATUS_H - 8


def supply_is_computed_once_per_action():
    """L'icône de ravitaillement suit l'unité sans recalcul à chaque image."""
    game = Game()
    game.found_player_city()
    supplied = Logistics.get_supplied_tiles(game.state, 0)
    far = next(t for t in game.free_land_tiles() if t.id not in supplied)
    lost = game.engine.spawn_unit(UnitType.SOLDIER, far.id, 0)
    enemy = game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 1)
    calls = []
    original = Logistics.get_supplied_tiles
    Logistics.get_supplied_tiles = lambda *args: calls.append(args) or original(*args)
    game.renderer.clear_effects()  # unités déjà en place
    game.renderer.clear_cache()
    for _ in range(5):
        game.draw()
    assert len(calls) == 1
    assert game.renderer.is_out_of_supply(game.state, lost)
    assert not game.renderer.is_out_of_supply(game.state, enemy)
    # L'allié d'un royaume à ville, lui-même sans ville, est exempté d'attrition
    mine, game.state.cities[0].owner = game.state.cities[0], 1
    game.state.diplomacy.default = Status.ALLIANCE
    game.renderer.clear_cache()
    assert not game.renderer.is_out_of_supply(game.state, lost)
    mine.owner = 0
    game.state.diplomacy.default = Status.WAR
    game.state.cities.clear()  # un royaume sans ville est exempté
    game.renderer.clear_cache()
    assert not game.renderer.is_out_of_supply(game.state, lost)


def menu_fits_in_the_default_window():
    """Même complet, le menu tient dans la fenêtre par défaut, et suit son agrandissement."""
    game = Game()
    city = game.found_player_city()
    game.ui.update_positions(gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT)
    game.ui.open_construction_menu(game.state.map.tiles[city.center_tile_id])
    assert len(game.ui._context_categories) == 3
    map_area = pygame.Rect(
        gc.SIDEBAR_WIDTH, 0, gc.SCREEN_WIDTH - gc.SIDEBAR_WIDTH, gc.SCREEN_HEIGHT - gc.STATUS_H
    )
    rect = game.ui._get_context_menu_rect()
    assert map_area.contains(rect)
    buttons = [entry[0].rect for entry in game.ui._context_all_btns]
    assert all(rect.contains(button) for button in buttons)
    assert all(button.collidelist(buttons[:i]) == -1 for i, button in enumerate(buttons))

    game.ui.update_positions(*SCREEN_SIZE)
    game.ui.update((0, 0), 0.016)
    assert game.ui._get_context_menu_rect().height > rect.height  # revenu à une colonne
    assert len({entry[0].rect.x for entry in game.ui._context_all_btns}) == 1


def menu_offers_what_the_engine_accepts():
    """Chaque construction proposée est acceptée par le moteur, Université et Fort compris."""
    game = Game()
    city = game.found_player_city()
    game.state.player_resources[0] = dict.fromkeys(("food", "wood", "stone", "iron", "gold"), 99)
    tile = game.state.map.tiles[city.center_tile_id]
    tile.biome = Biome.PLAIN
    game.ui.open_construction_menu(tile)
    names = [payload for _, action, payload, _ in game.ui._context_all_btns if action == "build"]
    assert {"Route", "Université", "Fort"} <= set(names)
    for name in names:
        tile.constructions.clear()
        assert game.engine.build_construction(tile, name, 0), name


def shop_only_offers_units_the_engine_accepts():
    """La boutique suit le terrain : artillerie à terre, bateau sur l'eau."""
    game = Game()
    city = game.found_player_city()
    game.state.player_resources[0].update(gold=10_000, iron=100, wood=100, stone=100)
    tiles = game.state.map.tiles
    land = tiles[city.center_tile_id]
    water = next(t for t in tiles.values() if t.is_water() and any(
        not tiles[n].is_water() for n in t.neighbors
    ))
    city.tile_ids.add(next(n for n in water.neighbors if not tiles[n].is_water()))
    game.state.use_ti = False
    for tile, expected, excluded in (
        (land, UnitType.ARTILLERY, UnitType.BOAT),
        (water, UnitType.BOAT, UnitType.ARTILLERY),
    ):
        game.ui.open_construction_menu(tile)
        types = [
            payload for _, action, payload, _ in game.ui._context_all_btns if action == "buy_unit"
        ]
        assert expected in types and excluded not in types
        for unit_type in types:
            unit = game.engine.buy_unit(unit_type, tile.id, 0)
            assert unit is not None, unit_type
            game.engine.remove_unit(unit)


def soldier_crosses_a_strait():
    """Un soldat embarque puis débarque par l'interface, qui annonce le coût de l'eau."""
    game = Game()
    state, tiles = game.state, game.state.map.tiles
    west, _, water = _two_shores(game)
    sea = next(t for t in west.neighbors if t in water and not tiles[t].units)
    for unit in list(west.units):
        game.engine.remove_unit(unit)
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, west.id, 0)
    selector = UnitSelector()
    for goal in (sea, west.id):
        selector.select_unit(soldier, state)
        assert goal in selector.get_reachable_tiles()
        game.draw()
        main._move_unit(game.ui, selector, goal)
        assert soldier.tile_id == goal
        soldier.reset_turn()
    state.use_ti = state.use_fow = False
    game.ui.hovered_tile = tiles[sea]
    lines = [text for s in game.ui._tooltip_sections((300, 650)) for text, _ in s.lines]
    assert "Déplacement (à pied) : 2" in lines


def city_panel_manages_the_inventory():
    """Le panneau d'une ville règle les minimums et améliore son entrepôt, à ses frais."""
    game = Game()
    city = game.found_player_city()
    game.ui.update_positions(gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT)
    game.ui.open_construction_menu(game.state.map.tiles[city.center_tile_id])
    entry = next(e for e in game.ui._context_all_btns if e[1] == "manage_city")
    game.click(entry[0].rect.center)
    panel = game.ui.city_panel
    map_area = pygame.Rect(
        gc.SIDEBAR_WIDTH, 0, gc.SCREEN_WIDTH - gc.SIDEBAR_WIDTH, gc.SCREEN_HEIGHT - gc.STATUS_H
    )
    assert panel.visible and map_area.contains(panel.rect)
    boxes = [*panel.step_rects().values(), panel.warehouse_rect()]
    assert all(panel.rect.contains(box) for box in boxes)
    game.draw()

    minus, plus = panel.step_rects()["wood", -1].center, panel.step_rects()["wood", 1].center
    game.click(minus)
    assert panel.network.reserve("wood") == 15 and panel.network.reserve("stone") == 20
    for _ in range(9):
        game.click(minus)
    assert panel.network.reserve("wood") == 0
    for _ in range(9):
        game.click(plus)
    assert panel.network.reserve("wood") == 20 and "wood" not in city.reserves

    game.click(panel.warehouse_rect().center)
    assert city.warehouse == 0  # trop cher
    city.stock.update(wood=20, stone=20)
    game.click(panel.warehouse_rect().center)
    assert (city.warehouse, city.stock["wood"]) == (1, 5)
    city.warehouse = 3
    game.draw()

    assert game.click((panel.rect.right + 5, panel.rect.centery)) == "city_panel"
    assert not panel.visible
    panel.open(city)
    game.engine.capture_city(city, 1)
    game.draw()
    assert not panel.visible


def an_occupied_city_says_so_until_it_falls():
    """Étiquette, infobulle et annonces d'une ville occupée, puis sa prise au tour suivant."""
    game = Game()
    state, engine = game.state, game.engine
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    game.found_player_city()
    tiles = state.map.tiles
    target = next(
        t for t in game.free_land_tiles()
        if engine.found_city_error(t.id) is None and any(not tiles[n].is_water() for n in t.neighbors)
    )
    foe = City("Vieux-Bourg", 1, target.id, state)
    state.add_city(foe)
    beside = next(n for n in sorted(target.neighbors) if not tiles[n].is_water())
    soldier = engine.spawn_unit(UnitType.SOLDIER, beside, 0)
    state.turn = 2  # la guerre a plus d'un tour
    plain = game.renderer._city_label(foe, (190, 70, 60))
    assert engine.move_unit(soldier, target.id) and foe.owner == 1
    marked = game.renderer._city_label(foe, (190, 70, 60), occupied=True)
    assert marked.get_width() > plain.get_width()
    lines = [text for text, _ in city_section(state, foe).lines]
    assert "Vous l'occupez, prise au prochain tour" in lines
    game.ui.diplomacy.notify()
    assert any("Vous occupez" in text for text, _ in game.ui.notifications.messages)
    game.draw(target)
    while state.turn == 2:  # l'oubli de recherche demande une confirmation
        main._end_turn(game.ui, UnitSelector())
    assert foe.owner == 0
    assert any("est à vous" in text for text, _ in game.ui.notifications.messages)


def _kingdom_of(game, count, linked=False):
    """Donne au joueur `count` villes d'un même continent, toutes reliées ou toutes isolées."""
    tiles = game.state.map.tiles
    best = []
    for start in tiles:
        found, queue = {start}, [start]
        while queue and not tiles[start].is_water():
            for n in sorted(tiles[queue.pop()].neighbors - found):
                if not tiles[n].is_water():
                    found.add(n)
                    queue.append(n)
        best = max(best, sorted(found), key=len)
    for i, tile_id in enumerate(best[:count]):
        game.state.add_city(City(f"Ville {i + 1}", 0, tile_id, game.state))
    if linked:
        for tile_id in best:
            tiles[tile_id].constructions.append(Road(tiles[tile_id]))
    return game.state.get_cities_by_owner(0)


def _inventory_zone(game, *key):
    """Centre, à l'écran, d'une zone sensible du panneau des inventaires."""
    return game.ui.inventory_panel.zone_rect(key).center


def inventory_panel_manages_every_city():
    """Minimums et entrepôts se règlent par inventaire ou partout, sans toucher aux rivaux."""
    game = Game()
    first, second = _kingdom_of(game, 2)
    rival = City("Rivale", 1, max(game.state.map.tiles), game.state)
    game.state.add_city(rival)
    panel = game.ui.inventory_panel
    assert game.click(game.ui.inventory_button.rect.center) == "inventory_panel" and panel.visible
    assert list(panel._cities) == [first.id, second.id]
    game.draw()

    assert game.click(_inventory_zone(game, "step", second.id, "wood", -1)) == "inventory_panel"
    assert (first.reserve("wood"), second.reserve("wood")) == (20, 15)
    game.click(_inventory_zone(game, "keep", "wood", 0.5))
    assert (first.reserve("wood"), second.reserve("wood")) == (10, 10)
    game.click(_inventory_zone(game, "keep", "wood", 1))
    assert first.reserves == second.reserves == rival.reserves == {}

    first.stock.update(wood=20, stone=20)
    game.draw()
    game.click(_inventory_zone(game, "upgrade", second.id))
    assert second.warehouse == 0  # trop cher
    game.click(_inventory_zone(game, "upgrade_all"))
    assert (first.warehouse, second.warehouse, first.stock["wood"]) == (1, 0, 5)
    second.stock.update(wood=20, stone=20)
    game.draw()
    game.click(_inventory_zone(game, "upgrade", second.id))
    assert second.warehouse == 1 and rival.warehouse == 0

    game.click(_inventory_zone(game, "manage", second.id))
    assert game.ui.city_panel.city is second and not panel.visible
    game.ui.toggle_inventory_panel()
    assert not game.ui.city_panel.visible
    game.click(_inventory_zone(game, "center", second.id))
    x, y = game.state.map.tiles[second.center_tile_id].center
    size = compute_tile_size(*SCREEN_SIZE, game.state.map)
    camera = game.camera
    pos = world_to_screen(x * size, y * size, camera.x, camera.y, camera.zoom)
    assert not panel.visible and pygame.Rect((0, 0), SCREEN_SIZE).collidepoint(pos)


def inventory_panel_fits_every_window():
    """À toutes les échelles, chaque zone est dans le panneau, à part des autres, et répond."""
    sizes = sorted({logical_size(window, scale) for scale in SCALES
                    for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})
    for count, linked in ((0, False), (1, False), (15, False), (30, True)):
        game = Game()
        cities = _kingdom_of(game, count, linked)
        for i, city in enumerate(cities):
            city.warehouse = i % 4
            city.stock.update(food=0, wood=city.capacity("wood"), gold=100)
            city.production["wood"], city.population = 40, 1 + i % 5
        ui, panel = game.ui, game.ui.inventory_panel
        ui.toggle_inventory_panel()
        assert len(panel._networks) == (1 if linked else count)
        for size in sizes:
            screen = pygame.Surface(size)
            ui.update_positions(*size)
            area = pygame.Rect(
                gc.SIDEBAR_WIDTH, 0, size[0] - gc.SIDEBAR_WIDTH, size[1] - gc.STATUS_H)
            for expanded in (set(), set(panel._networks)):
                panel._expanded = expanded
                panel._layout()
                for notches in (100, -3, -100):
                    panel.scroll(notches)
                    ui.draw(screen, UnitType.SOLDIER, (0, 0))
                    assert area.contains(panel.rect), (size, panel.rect)
                    fixed = pygame.Rect((0, 0), panel.rect.size)
                    seen = []
                    for key, zone in panel._zones.items():
                        scrolls = key[0] in ("unfold", "step", "stock", "manage", "center", "upgrade")
                        visible = zone.clip(panel._view) if scrolls else zone
                        assert fixed.contains(visible), (size, key)
                        if visible.width and visible.height:
                            assert visible.collidelist(seen) == -1, (size, key)
                            seen.append(visible)
                            assert panel.zone_at(visible.move(panel.rect.topleft).center) == key
                            panel.tooltip(visible.move(panel.rect.topleft).center)
                if expanded and count:  # la dernière ville est atteinte en bas du défilement
                    assert ("manage", cities[-1].id) in panel._zones


def inventory_panel_texts_stay_in_their_place():
    """Même avec de grands nombres et de longs noms, aucun texte n'en recouvre un autre."""
    import ui.inventory_panel as module
    game = Game()
    for city in _kingdom_of(game, 30, linked=True):
        city.name = "Saint-Germain-les-Congères"
        city.warehouse = 2
        city.population = 12
        city.production.update(food=0, wood=60, stone=60, iron=60)
        city.stock.update(food=20, wood=40, stone=40, iron=40, gold=149)
    written, original = [], module.draw_text

    def spy(*args, **kwargs):
        written.append(original(*args, **kwargs))
        return written[-1]

    module.draw_text = spy
    try:
        game.ui.toggle_inventory_panel()
        panel = game.ui.inventory_panel
        for size in ((888, 500), (1366, 768), (1920, 1080)):
            game.ui.update_positions(*size)
            written.clear()
            game.ui.draw(pygame.Surface(size), UnitType.SOLDIER, (0, 0))
            inside = pygame.Rect((0, 0), panel.rect.size)
            assert written and all(inside.contains(r) for r in written)
            for i, rect in enumerate(written):
                rows = [r for r in written[:i] if abs(r.centery - rect.centery) < 4]
                assert rect.collidelist(rows) == -1, (size, rect)
    finally:
        module.draw_text = original


def inventory_panel_reports_problems():
    """Famine, surplus perdu et ville isolée sont comptés, et un clic y mène."""
    game = Game()
    cities = _kingdom_of(game, 15)
    for city in cities:
        city.stock["food"] = 10
    cities[-1].population, cities[-1].stock["food"] = 5, 4
    cities[7].stock["wood"], cities[7].production["wood"] = 20, 9
    game.ui.update_positions(888, 500)
    game.ui.toggle_inventory_panel()
    panel = game.ui.inventory_panel
    assert [panel._issue_count(issue) for issue in ("famine", "lost", "isolated")] == [1, 1, 15]
    assert ("unfold", cities[-1].id) not in panel._zones
    game.click(_inventory_zone(game, "jump", "famine"))
    assert ("unfold", cities[-1].id) in panel._zones
    pos = _inventory_zone(game, "stock", cities[-1].id, "food")
    game.hover(pos)
    assert game.ui.tooltip.visible
    game.ui.draw(pygame.Surface((888, 500)), UnitType.SOLDIER, pos)
    [section] = panel.tooltip(pos)
    assert "Famine dans 2 tours" in [text for text, _ in section.lines]


def inventory_panel_blocks_the_map():
    """Aucun clic ne traverse le panneau ; un clic à côté, la croix ou l'autre panneau le ferment."""
    game = Game()
    _kingdom_of(game, 3)
    ui, panel = game.ui, game.ui.inventory_panel
    ui.update_positions(1920, 1080)
    outside = (gc.SIDEBAR_WIDTH + 5, 700)
    assert not ui.is_mouse_over_ui(outside)
    ui.toggle_inventory_panel()
    assert ui.is_mouse_over_ui(outside)
    assert game.click((panel.rect.x + 2, panel.rect.bottom - 3)) == "inventory_panel"
    assert panel.visible
    assert game.click(outside) == "inventory_panel" and not panel.visible
    ui.toggle_inventory_panel()
    game.click(_inventory_zone(game, "close"))
    assert not panel.visible
    ui.toggle_inventory_panel()
    ui.toggle_research_panel()
    assert ui.research_panel.visible and not panel.visible
    ui.toggle_inventory_panel()
    assert panel.visible and not ui.research_panel.visible


def inventory_panel_is_redrawn_only_when_it_changes():
    game = Game()
    first, _ = _kingdom_of(game, 2)
    game.ui.toggle_inventory_panel()
    game.draw()
    panel = game.ui.inventory_panel
    picture = panel._surface
    game.draw()
    assert panel._surface is picture
    first.stock["wood"] += 3
    game.draw()
    assert panel._surface is not picture


def inventory_shortcuts():
    """I ouvre et ferme, Échap ferme, et la molette défile sans zoomer la carte."""
    game = Game()
    _kingdom_of(game, 15)
    seen = []

    def wheel(notches):
        return [pygame.event.Event(pygame.MOUSEWHEEL, y=notches)]

    def watch(ui):
        panel = ui.inventory_panel
        seen.append((panel.visible, panel._offset > 0, ui.camera.zoom > 1))

    key, escape = _key(pygame.K_i), _key(pygame.K_ESCAPE)
    _play([game], [key, wheel(-5), wheel(1), key, key, escape, wheel(1)], watch)
    assert [visible for visible, _, _ in seen] == [
        False, True, True, True, False, True, False, False]
    assert [scrolled for _, scrolled, _ in seen[:4]] == [False, False, True, True]
    assert [zoomed for _, _, zoomed in seen] == [False] * 7 + [True]

    games = [Game(), Game()]
    _kingdom_of(games[0], 2)
    ui = _play(games, [_key(pygame.K_i), _key(pygame.K_r)])
    assert not ui.inventory_panel.visible


def _link_a_second_city(game, city):
    """Fonde une ville à quelques tuiles et la relie : (ville, route sans ses deux bouts)."""
    tiles = game.state.map.tiles
    paths, queue = {city.center_tile_id: [city.center_tile_id]}, [city.center_tile_id]
    while queue:
        path = paths[queue.pop(0)]
        if len(path) == gc.CITY_MIN_SPACING + 1:
            break
        for n in sorted(tiles[path[-1]].neighbors):
            if n not in paths and not tiles[n].is_water():
                paths[n] = path + [n]
                queue.append(n)
    other = City("Voisine", 0, path[-1], game.state)
    game.state.add_city(other)
    for tile_id in path:
        tiles[tile_id].constructions.append(Road(tiles[tile_id]))
    return other, path[1:-1]


def city_panel_shows_the_shared_inventory():
    """Deux villes reliées montrent et règlent le même inventaire ; couper la route le partage."""
    game = Game()
    city = game.found_player_city()
    other, road = _link_a_second_city(game, city)
    city.stock.update(wood=10, stone=0, gold=20)
    other.stock.update(wood=14, stone=15, gold=30)
    panel = game.ui.city_panel
    panel.open(city)
    written = []
    write = panel._write
    panel._write = lambda screen, font, text, *args: (
        written.append(text), write(screen, font, text, *args)
    )
    game.draw()
    assert "Matériaux partagés avec Voisine" in written
    assert "24/40" in written and "50/200" in written  # bois du réseau, or du royaume

    game.click(panel.step_rects()["wood", -1].center)
    panel.open(other)
    assert panel.network.reserve("wood") == 30
    game.click(panel.warehouse_rect().center)  # payé avec le bois des deux villes
    assert other.warehouse == 1 and panel.network["wood"] == 9 and panel.network["stone"] == 0

    game.state.map.tiles[road[0]].constructions.clear()
    written.clear()
    game.draw()
    assert "Aucune ville reliée : matériaux non partagés" in written
    assert f"{other.stock['wood']}/30" in written and "50/225" in written
    assert city.reserve("wood") + other.reserve("wood") == 30


def prices_follow_the_network_that_pays():
    """Le menu compare chaque prix aux matériaux du réseau le plus proche et à l'or du royaume."""
    game = Game()
    city = game.found_player_city()
    rich = City("Riche", 0, max(game.free_land_tiles(), key=lambda t: t.id).id, game.state)
    game.state.add_city(rich)
    rich.stock.update(gold=100, wood=20)
    city.stock.update(gold=0, wood=0)
    game.ui.open_construction_menu(game.state.map.tiles[city.center_tile_id])
    for button, action, payload, cost in game.ui._context_all_btns:
        if cost:
            stock = game.ui._paying_stock(action, payload)
            assert stock.cities == [city] and stock["wood"] == 0 and stock["gold"] == 100
            game.hover(button.rect.center)
            [section] = game.ui._tooltip_sections(button.rect.center)
            texts = [text for text, _ in section.lines]
            payer = "le trésor du royaume" if set(cost) == {"gold"} else city.name
            assert f"Payé par {payer}" in texts
            assert ("manque" in " ".join(texts)) == any(stock[n] < a for n, a in cost.items())


def _duel(game, attacker_type, tile_ids):
    """Place un attaquant du joueur puis un soldat ennemi par tuile, et sélectionne l'attaquant."""
    game.ui.set_view_mode(ViewMode.ADMIN)
    attacker = game.engine.spawn_unit(attacker_type, tile_ids[0], 0)
    enemies = [game.engine.spawn_unit(UnitType.SOLDIER, i, 1) for i in tile_ids[1:]]
    selector = UnitSelector()
    selector.select_unit(attacker, game.state)
    return attacker, enemies, selector


def _land_neighbours(game):
    """Trois tuiles de terre libres : la deuxième est voisine des deux autres."""
    free = {t.id: t for t in game.free_land_tiles()}
    for tile in free.values():
        around = [i for i in sorted(tile.neighbors) if i in free]
        if len(around) >= 2:
            return [around[0], tile.id, around[1]]
    raise AssertionError("carte sans terre")


def attacker_killed_by_the_counter_is_deselected():
    """Une unité tuée par la riposte n'est plus sélectionnée, et la riposte s'affiche."""
    game = Game()
    tiles = _land_neighbours(game)[:2]
    attacker, _, selector = _duel(game, UnitType.SOLDIER, tiles)
    attacker.hp = 0.1
    main._attack_tile(game.ui, selector, tiles[1], 2)
    assert attacker not in game.state.units
    assert not selector.is_unit_selected()
    assert len(game.renderer.damage_numbers) == 2


def splash_damage_is_displayed():
    """Les dégâts de zone s'affichent, sauf sur une unité cachée par le brouillard."""
    for hidden in (False, True):
        game = Game()
        tiles = _land_neighbours(game)
        _, _, selector = _duel(game, UnitType.ARTILLERY, tiles)
        if hidden:
            game.state.use_fow = True
            game.state.visibility = (1 << tiles[0]) | (1 << tiles[1])
        victims = [t for t in tiles[1:] if not (hidden and t == tiles[2])]
        main._attack_tile(game.ui, selector, tiles[1], 2)
        shown = {(n["world_x"], n["world_y"]) for n in game.renderer.damage_numbers}
        centers = [game.state.map.tiles[t].center for t in tiles]
        points = dict(zip(tiles, ((x * 2, y * 2) for x, y in centers)))
        assert {t for t in tiles[1:] if points[t] in shown} == set(victims)


def _animate(game, frames=200, zoom=None):
    """Joue les animations en cours avec le vrai rendu, une image tous les soixantièmes."""
    if zoom is not None:
        x, y = game.state.map.tiles[game.state.units[0].tile_id].center
        game.camera.center_on(x * 2, y * 2, *SCREEN_SIZE, zoom)
    for _ in range(frames):
        if not game.renderer.animator.active:
            return
        game.renderer.render(game.screen, game.state, game.camera, 2, None, 1 / 60)
    raise AssertionError("animation sans fin")


def animations_are_drawn_from_start_to_end():
    """Déplacement, combat, mort, arrivée et fondation se dessinent à tous les zooms."""
    for zoom in (1, 6, 25):
        game = Game()
        tiles = _land_neighbours(game)
        attacker, enemies, selector = _duel(game, UnitType.ARTILLERY, tiles)
        enemies[0].hp = 1
        main._attack_tile(game.ui, selector, tiles[1], 2)
        assert enemies[0] not in game.state.units
        assert enemies[0] in game.renderer.animator.actors  # sort de scène après coup
        _animate(game, zoom=zoom)
        attacker.reset_turn()
        assert game.engine.move_unit(attacker, tiles[1])
        assert game.engine.found_city(next(u for u in game.state.units if u.unit_type == UnitType.COLON))
        _animate(game, zoom=zoom)
        assert not game.renderer.animator.actors
        assert game.renderer._transforms.bytes <= 32_000_000


def moving_unit_is_drawn_on_its_way():
    """L'unité part de son ancienne tuile alors que le jeu la connaît déjà sur la nouvelle."""
    game = Game()
    tiles = _land_neighbours(game)
    game.ui.set_view_mode(ViewMode.ADMIN)
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, tiles[0], 0)
    game.renderer.clear_effects()
    drawn = []
    game.renderer._draw_hp_bar = lambda screen, x, y, unit, *args, **kwargs: (
        drawn.append((x, y)) if unit is soldier else None
    )
    game.camera.center_on(*(c * 2 for c in game.state.map.tiles[tiles[0]].center), *SCREEN_SIZE, 6)
    game.draw()
    before = drawn[-1]
    assert game.engine.move_unit(soldier, tiles[1]) and soldier.tile_id == tiles[1]
    game.renderer.render(game.screen, game.state, game.camera, 2, None, 0)
    assert math.dist(drawn[-1], before) <= 2
    _animate(game)
    game.draw()
    after, moving = drawn[-1], drawn[-2]
    assert math.dist(before, after) > 20 and math.dist(moving, after) < 25
    # Une caméra déplacée en cours de route emporte aussi l'animation
    soldier.reset_turn()
    game.engine.move_unit(soldier, tiles[0])
    game.renderer.render(game.screen, game.state, game.camera, 2, None, 0)
    still = drawn[-1]
    game.camera.x += 10
    game.renderer.render(game.screen, game.state, game.camera, 2, None, 0)
    assert abs(still[0] - drawn[-1][0] - 60) <= 1 and still[1] == drawn[-1][1]


def damage_numbers_wait_for_the_blow():
    """Le nombre de dégâts apparaît à l'impact, celui de la riposte ensuite."""
    game = Game()
    tiles = _land_neighbours(game)[:2]
    _, _, selector = _duel(game, UnitType.SOLDIER, tiles)
    game.renderer.clear_effects()
    main._attack_tile(game.ui, selector, tiles[1], 2)
    hit, counter = (n["delay"] for n in game.renderer.damage_numbers)
    assert 0 < hit < counter < 2


def animations_can_be_turned_off():
    """F6 coupe les animations, et la partie suivante s'en souvient."""
    states = []
    for _ in range(2):
        ui = _play([Game()], [_key(pygame.K_F6)], lambda ui: states.append(ui.renderer.animator.enabled))
    assert states == [True, False, False, True]
    assert [text for text, _ in ui.notifications.messages] == ["Animations activées"]
    game = Game()
    game.renderer.animator.set_enabled(False)
    assert game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 0)
    assert not game.renderer.animator.active
    game.draw()


def sound_is_set_through_the_real_loop():
    """F2, la souris et M règlent le son sans rien faire d'autre, et le choix est retenu."""
    seen, uis = [], []

    def at(name, sign=None):
        def events():
            ui, panel = uis[-1], SoundPanel(None)
            quit_rect = ui.quit_button.rect
            panel.layout((ui.screen_width, ui.screen_height), quit_rect.left - 6, quit_rect.bottom)
            pos = panel.icon.center if name == "icon" else panel.step_rects()[name, sign].center
            return _mouse_event(ui, 1, pos)
        return events

    def watch(ui):
        uis.append(ui)
        seen.append((ui.audio.music, ui.audio.sounds, ui.audio.muted))

    game = Game()
    units = [(unit.id, unit.tile_id) for unit in game.state.units]
    ui = _play([game], [[], _key(pygame.K_F2), at("music", -1), at("sounds", 1),
                        _key(pygame.K_m), _key(pygame.K_m), at("icon"), []], watch)
    assert seen[0] == seen[2] == (50, 70, False)
    assert (40, 70, False) in seen and (40, 80, True) in seen and seen[-1] == (40, 80, False)
    assert [(unit.id, unit.tile_id) for unit in game.state.units] == units
    assert ui.audio.ready and ui.selected_unit is None and not ui._context_menu_visible
    # Commencée à l'accueil, la musique continue, si ses fichiers sont là
    assert bool(ui.audio.title) == bool(audio.list_pieces(audio.FOLDER))
    assert _play([Game()], []).audio.music == 40


def sound_panel_fits_every_window():
    """Le bouton et le panneau du son tiennent, sans cacher les commandes voisines."""
    game = Game()
    panel = SoundPanel(Audio())
    panel.audio.muted = panel.visible = True
    sizes = {logical_size(window, scale) for scale in SCALES
             for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))}
    for size in sorted(sizes):
        screen = pygame.Surface(size)
        game.ui.update_positions(*size)
        buttons = [game.ui.quit_button.rect, game.ui.next_turn_button.rect,
                   game.ui.diplomacy_button.rect]
        panel.layout(size, buttons[0].left - 6, buttons[0].bottom)
        assert screen.get_rect().contains(panel.rect) and screen.get_rect().contains(panel.icon)
        for rect in (panel.icon, panel.rect):
            assert rect.collidelist(buttons) == -1
            assert not rect.colliderect(game.ui._turn_indicator_rect())
        controls = [*panel.step_rects().values(), panel.mute_button.rect]
        assert all(panel.rect.contains(rect) for rect in controls)
        assert all(rect.collidelist(controls[:i]) == -1 for i, rect in enumerate(controls))
        panel.draw(screen, panel.rect.center)
        panel.layout(size)  # à l'accueil, dans le coin
        assert screen.get_rect().contains(panel.rect)
    plus = panel.step_rects()["music", 1]
    assert plus.right + 6 + text_width("100 %", HEADING) <= panel.rect.right - 14
    for title in TITLES.values():
        assert text_width(title) <= panel.rect.width - 32


def sound_button_leaves_room_to_the_panels():
    """Un grand panneau n'est jamais percé par le bouton du son, que F2 ouvre toujours."""
    game = _diplomatic_game(met=(1, 2, 3))
    ui, panel = game.ui, SoundPanel(Audio())
    size = (888, 500)
    ui.update_positions(*size)
    corner = ui.quit_button.rect.left - 6, ui.quit_button.rect.bottom
    panel.layout(size, *corner, ui.is_covered)
    assert panel.contains(panel.icon.center)
    hidden = []
    for toggle in (ui.toggle_diplomacy_panel, ui.toggle_inventory_panel, ui.toggle_research_panel):
        toggle()
        ui.draw(pygame.Surface(size), UnitType.SOLDIER, (0, 0))
        panel.layout(size, *corner, ui.is_covered)
        covered = ui.is_covered(panel.icon)
        hidden.append(covered)
        assert panel.contains(panel.icon.center) is not covered
        assert panel.handle_event(_key(pygame.K_F2)[0]) and panel.contains(panel.icon.center)
        assert panel.handle_event(_key(pygame.K_F2)[0]) and not panel.visible
        toggle()
    assert any(hidden)  # dans cette petite fenêtre, l'un d'eux au moins va jusque-là


def diplomacy_is_heard():
    """Les nouvelles diplomatiques ont leur son, et la guerre déclarée appelle son thème."""
    game = _diplomatic_game(met=(1,))
    state, ui, player = game.state, game.ui, Audio()
    heard = []
    player.play = lambda name, gain=1.0: heard.append(name)
    ui.audio, ui.notifications.on_push = player, player.announce
    state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    ui.diplomacy.ask_war(0, 1)
    assert not player.at_war and not heard
    ui.diplomacy.dialog.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    assert are_hostile(state, 0, 1) and player.at_war and heard == ["danger"]
    state.turn += gc.WAR_MIN_TURNS
    game.engine.register_ai(SimpleNamespace(kingdom_id=1, answer=lambda *_: None))
    ui.toggle_diplomacy_panel()
    game.click(_diplomatic_action(game, "Proposer la paix"))
    assert not are_hostile(state, 0, 1) and not player.at_war and heard == ["danger", "research"]


def game_runs_without_sound():
    """Sans mixer, la partie se joue en silence et le réglage le dit."""
    pygame.mixer.quit()
    try:
        ui = _play([Game()], [_key(pygame.K_F2), _key(pygame.K_m), _key(pygame.K_m),
                              _key(pygame.K_SPACE), _key(pygame.K_SPACE), []])
    finally:
        pygame.mixer.init()
    assert not ui.audio.ready and ui.game_engine.state.turn == 1


def every_sound_can_be_loaded():
    """Chaque nom de son utilisé par le jeu a ses fichiers, tous lisibles."""
    names = {*audio._WORLD, *audio._INTERFACE, *audio._NEWS.values(), "recruit", "found",
             "capture", "city_lost", "victory", "defeat"}
    player = Audio()
    assert all(player._load(name) for name in names)
    files = {path.stem.rstrip("0123456789").rstrip("_")
             for path in (audio.FOLDER / "sounds").iterdir()}
    assert files == names


def changing_the_point_of_view_clears_animations():
    """Rien de ce que voyait le mode Admin ou la partie précédente ne continue à se jouer."""
    game = Game()
    game.ui.set_view_mode(ViewMode.ADMIN)
    tile = game.free_land_tiles()[-1].id
    enemy = game.engine.spawn_unit(UnitType.SOLDIER, tile, 1)
    assert enemy in game.renderer.animator.actors
    game.ui.set_view_mode(ViewMode.PLAYER)
    assert not game.renderer.animator.active
    old = game.engine
    old.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 0)
    game.ui.game_engine = GameEngine(GameState(80, 60, seed=4, tile_area=35, log=False))
    assert not game.renderer.animator.active and old.on_action is None
    game.ui.game_engine.setup_start_units()
    assert game.renderer.animator.active


def attack_preview_in_the_tooltip():
    """L'infobulle d'une cible attaquable annonce l'issue du combat."""
    game = Game()
    tiles = _land_neighbours(game)[:2]
    attacker, _, selector = _duel(game, UnitType.SOLDIER, tiles)
    game.ui.hovered_tile = game.state.map.tiles[tiles[1]]
    game.ui.selected_unit = attacker
    assert not any("Attaquer" in s.title for s in game.ui._tooltip_sections((600, 400)))
    game.ui.attackable_tiles = selector.get_attackable_tiles()
    assert any("Attaquer" in s.title for s in game.ui._tooltip_sections((600, 400)))


def completed_research_is_announced():
    """Seules les technologies du joueur sont annoncées, sans gêner les clics."""
    game = Game()
    game.found_player_city()
    game.state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    for kingdom in game.state.kingdoms:
        kingdom.research_progress = 1000
    assert game.engine.start_research(0, "forge") and game.engine.start_research(1, "ecriture")
    main._end_turn(game.ui, UnitSelector())
    assert [level for _, level in game.ui.notifications.messages] == ["success"]
    assert "Forge" in game.ui.notifications.messages[0][0]
    game.draw()
    assert not game.ui.is_mouse_over_ui((640, 24))
    game.hover((0, 0), frames=400)
    assert not game.ui.notifications.messages


def visible_events_are_announced():
    """Un événement du joueur est annoncé, pas la famine cachée d'un rival."""
    game = Game()
    game.found_player_city()
    game.state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    game.engine.last_events = [
        GameEvent("famine", "Famine", "du joueur", 0, "danger"),
        GameEvent("famine", "Famine", "du rival", 1, "danger"),
    ]
    game.ui.notify_events()
    assert game.ui.notifications.messages == [("Famine : du joueur", "danger")]


def _card_center(game, tech_id):
    """Centre, à l'écran, de la carte d'une technologie."""
    panel = game.ui.research_panel
    return panel._cards[tech_id].move(panel.rect.topleft).center


def research_panel_starts_available_research():
    """Un clic lance une technologie disponible ; verrouillée, elle attend ses prérequis."""
    game = Game()
    kingdom = game.state.kingdoms[0]
    assert game.click(game.ui.research_button.rect.center) == "research_panel"
    assert game.ui.research_panel.visible
    game.click(_card_center(game, "forge"))
    assert kingdom.current_research == "forge" and not kingdom.research_queue
    assert game.click(_card_center(game, "armures")) == "research_panel"
    assert kingdom.current_research == "forge" and kingdom.research_queue == ["armures"]
    game.draw()
    game.hover(_card_center(game, "tactique"))
    assert game.ui.tooltip.visible
    game.ui.draw(game.screen, UnitType.SOLDIER, _card_center(game, "tactique"))


def research_choice_clears_end_turn_warning():
    game = Game()
    game.state.units[0].has_moved = True  # seule la recherche manque
    selector = UnitSelector()
    game.ui.toggle_research_panel()
    game.draw()
    panel = game.ui.research_panel.rect
    before = pygame.image.tobytes(game.screen.subsurface(panel), "RGB")
    main._end_turn(game.ui, selector)
    assert game.state.turn == 0 and game.ui.next_turn_button.text == "Confirmer"
    game.draw()
    assert pygame.image.tobytes(game.screen.subsurface(panel), "RGB") == before
    assert game.ui.is_mouse_over_ui((panel.centerx, SCREEN_SIZE[1] - gc.STATUS_H + 8))

    game.click(_card_center(game, "forge"))
    assert game.ui.next_turn_button.text == "Fin du tour"
    main._end_turn(game.ui, selector)
    assert game.state.turn == 1


def completed_tree_does_not_require_confirmation():
    game = Game()
    game.state.kingdoms[0].researched.update(TECH_TREE)
    game.state.units[0].has_moved = True
    main._end_turn(game.ui, UnitSelector())
    assert game.state.turn == 1


def idle_colon_requires_confirmation():
    """Un colon oublié bloque une fois la fin du tour, et se retrouve sélectionné à l'écran."""
    game = Game()
    ui, state, colon = game.ui, game.state, game.state.units[0]
    assert game.engine.start_research(0, "forge")
    selector = UnitSelector()
    x, y = state.map.tiles[colon.tile_id].center
    far = [0 if value > middle else 2 * middle for value, middle in ((x, 40), (y, 30))]
    game.camera.center_on(far[0] * 2, far[1] * 2, *SCREEN_SIZE, 20)
    main._end_turn(ui, selector)
    assert state.turn == 0 and ui.next_turn_button.text == "Confirmer"
    assert ui._end_turn_warning.startswith("Un colon n'a pas bougé.")
    assert selector.selected_unit is colon and game.camera.zoom == 20
    assert pygame.Rect((0, 0), SCREEN_SIZE).collidepoint(_tile_pos(ui, state.map.tiles[colon.tile_id]))
    game.draw()
    main._end_turn(ui, selector)
    assert state.turn == 1 and ui.next_turn_button.text == "Fin du tour"
    assert not selector.is_unit_selected()


def only_colons_able_to_move_require_confirmation():
    """Ni un colon déplacé, cerné, étranger, ni un colon devenu ville ne bloquent le tour."""
    game = Game()
    ui, state, colon = game.ui, game.state, game.state.units[0]
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    assert ui.idle_colons() == [colon]
    assert game.engine.move_unit(colon, min(Movement.get_reachable_tiles(state, colon)))
    assert not ui.idle_colons()
    colon.reset_turn()
    colon.owner = 1
    assert not ui.idle_colons()
    colon.owner = 0
    walls = []
    for tile_id in Movement.get_reachable_tiles(state, colon):
        water = state.map.tiles[tile_id].is_water()
        walls.append(game.engine.spawn_unit(UnitType.BOAT if water else UnitType.SOLDIER, tile_id, 0))
    assert walls and not colon.has_moved and not ui.idle_colons()
    for wall in walls:
        game.engine.remove_unit(wall)
    assert ui.idle_colons() == [colon]
    assert game.engine.found_city(colon) and not ui.idle_colons()
    assert game.engine.start_research(0, "forge")
    main._end_turn(ui, UnitSelector())
    assert state.turn == 1


def one_confirmation_for_every_reason():
    """Recherche et colon oubliés : une seule demande, entière dans la plus petite fenêtre."""
    game = Game()
    ui, state = game.ui, game.state
    game.engine.spawn_unit(UnitType.COLON, game.free_land_tiles()[-1].id, 0)
    ui.update_positions(888, 500)
    game.screen = pygame.display.set_mode((888, 500))
    game.camera.zoom, ui.fps_value = 25.0, 100
    main._end_turn(ui, UnitSelector())
    warning = ui._end_turn_warning
    assert "recherche" in warning and "2 colons n'ont pas bougé" in warning
    drawn, original = [], ui_manager.draw_text

    def spy(surface, text, *args, **kwargs):
        if text == warning:
            drawn.append(text_width(text) <= kwargs["max_width"])
        return original(surface, text, *args, **kwargs)

    ui_manager.draw_text = spy
    try:
        game.draw()
    finally:
        ui_manager.draw_text = original
        pygame.display.set_mode(SCREEN_SIZE)
    assert drawn == [True]
    main._end_turn(ui, UnitSelector())
    assert state.turn == 1


def idle_colon_through_the_real_loop():
    """Espace puis bouton : une autre touche annule, un second appui confirme."""
    game = Game()
    assert game.engine.start_research(0, "forge")
    managers, seen = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((game.state.turn, ui.next_turn_button.text == "Confirmer"))

    def click_turn():
        return _mouse_event(managers[0], 1, managers[0].next_turn_button.rect.center)

    _play([game], [_key(pygame.K_SPACE), _key(pygame.K_ESCAPE), click_turn, click_turn], watch)
    assert seen == [(0, False), (0, True), (0, False), (0, True), (1, False)]


def hotseat_only_checks_the_current_player():
    """Le colon de l'autre joueur humain ne retient pas le tour."""
    game = _hotseat_game()
    selector = UnitSelector()
    assert game.engine.start_research(0, "forge") and game.engine.start_research(1, "forge")
    assert game.engine.spawn_unit(UnitType.COLON, game.free_land_tiles()[-1].id, 1)
    main._end_turn(game.ui, selector)
    assert game.state.current_player == 1
    main._end_turn(game.ui, selector)
    assert game.state.current_player == 1 and game.ui._end_turn_warning
    main._end_turn(game.ui, selector)
    assert game.state.current_player == 0 and game.state.turn == 1


def research_tooltips_leave_the_card_visible():
    game = Game()
    game.ui.toggle_research_panel()
    panel = game.ui.research_panel
    for size in ((888, 500), SCREEN_SIZE):
        game.ui.update_positions(*size)
        for key in panel._cards:
            pos = _card_center(game, key)
            game.hover(pos)
            game.ui.draw(game.screen, UnitType.SOLDIER, pos)
            left, right = panel.tooltip_span(pos)
            bubble = game.ui.tooltip._surface
            assert bubble.get_width() <= max(left, size[0] - right) - 10
            assert bubble.get_height() <= size[1] - gc.STATUS_H - 8


def research_panel_blocks_the_map():
    """Panneau ouvert, aucun clic n'atteint la carte ; un clic à côté le ferme."""
    game = Game()
    outside = (game.ui.research_panel.rect.x - 4, 300)
    assert not game.ui.is_mouse_over_ui(outside)
    game.ui.toggle_research_panel()
    assert game.ui.is_mouse_over_ui(outside)
    assert game.click(outside) == "research_panel"
    assert not game.ui.research_panel.visible
    game.ui.toggle_research_panel()
    panel = game.ui.research_panel
    assert game.click(panel._close_rect.move(panel.rect.topleft).center) == "research_panel"
    assert not panel.visible
    # dans une grande fenêtre, le bouton de fin de tour reste à découvert et utilisable
    game.ui.update_positions(1920, 1080)
    game.ui.toggle_research_panel()
    assert game.click(game.ui.next_turn_button.rect.center) == "next_turn"
    assert panel.visible


def research_panel_fits_every_window():
    """Les cartes et les boutons tiennent dans la zone de carte, sans se chevaucher."""
    game = Game()
    panel = game.ui.research_panel
    for width, height in ((gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT), SCREEN_SIZE, (1920, 1080)):
        game.ui.update_positions(width, height)
        area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, width - gc.SIDEBAR_WIDTH, height - gc.STATUS_H)
        assert area.contains(panel.rect)
        cards = list(panel._cards.values())
        inside = pygame.Rect((0, 0), panel.rect.size)
        assert all(inside.contains(card) for card in cards)
        assert all(card.collidelist(cards[:i]) == -1 for i, card in enumerate(cards))
        # Nom, coût et état doivent rester lisibles.
        assert panel._viewport.bottom <= panel.rect.height and not panel._buttons  # sans défiler
        assert min(card.height for card in cards) >= 46
        buttons = [game.ui.research_button, game.ui.view_mode_button, *game.ui._admin_buttons]
        rects = [button.rect for button in buttons]
        assert all(rect.bottom <= height - gc.STATUS_H for rect in rects)
        assert all(rect.collidelist(rects[:i]) == -1 for i, rect in enumerate(rects))


def _key(code):
    """Une image de la boucle de jeu pendant laquelle une touche est pressée."""
    return [pygame.event.Event(pygame.KEYDOWN, key=code)]


def _play(games, frames, before_frame=lambda ui: None, start=pygame.K_RETURN):
    """Joue la vraie boucle de jeu avec des événements imposés, une liste par image.

    L'écran de démarrage est quitté d'emblée par la touche `start`. `frames` peut être un
    générateur, qui réagit alors à la partie. Les parties créées sont celles de `games`,
    dans l'ordre, pour ne pas générer de grande carte ; None laisse le jeu les créer.
    `before_frame` reçoit l'UIManager avant chaque image. Retourne cet UIManager.
    """
    managers = []
    games = games and iter(games)
    frames = chain([_key(start)], frames, [[pygame.event.Event(pygame.QUIT)]])
    originals = main.UIManager, main._setup_game, pygame.event.get, pygame.quit

    class SpyManager(main.UIManager):
        def __init__(self, *args):
            super().__init__(*args)
            managers.append(self)

    def scripted_events():
        if managers:
            before_frame(managers[0])
        events = next(frames)
        return events() if callable(events) else events

    def next_game(seed, settings):
        if games is None:
            return originals[1](seed, settings)
        game = next(games)
        return game.state, game.engine

    main.UIManager, main._setup_game, pygame.event.get = SpyManager, next_game, scripted_events
    pygame.quit = lambda: None  # les scénarios suivants ont encore besoin de pygame
    try:
        main.main()
    finally:
        main.UIManager, main._setup_game, pygame.event.get, pygame.quit = originals
    return managers[0]


def game_runs_on_a_poor_console():
    """Une sortie redirigée sous Windows (cp1252) n'interrompt ni la création ni le jeu."""
    original, raw = sys.stdout, io.BytesIO()
    sys.stdout = io.TextIOWrapper(raw, encoding="cp1252")
    try:
        ui = _play(None, [_key(pygame.K_SPACE), _key(pygame.K_SPACE)])
        sys.stdout.flush()
        text = raw.getvalue().decode("cp1252")
    finally:
        sys.stdout = original
    assert "? Unité COLON" in text and ui.game_engine.state.kingdoms


def refused_city_is_explained():
    """Un refus de fondation est annoncé et laisse le colon en place et sélectionné."""
    game = Game()
    colon = game.state.units[0]
    selector = UnitSelector()
    main._found_city(colon, game.ui, selector)
    assert len(game.state.cities) == 1 and not game.ui.notifications.messages
    other = game.engine.spawn_unit(UnitType.COLON, game.state.cities[0].center_tile_id, 0)
    selector.select_unit(other, game.state)
    main._found_city(other, game.ui, selector)
    assert len(game.state.cities) == 1 and selector.selected_unit is other
    assert [level for _, level in game.ui.notifications.messages] == ["danger"]


def _found_entry(ui):
    """Entrée « Fonder une ville » du menu ouvert, ou None."""
    if not ui._context_menu_visible:
        return None
    return next((entry for entry in ui._context_all_btns if entry[1] == "found_city"), None)


def _mouse_event(ui, button, pos):
    """Clic à une position de l'interface, convertie en position dans la fenêtre."""
    size = pygame.display.get_window_size()
    pos = [round((p + 0.5) * w / n) for p, w, n in zip(pos, size, (ui.screen_width, ui.screen_height))]
    return [pygame.event.Event(pygame.MOUSEBUTTONUP, button=button, pos=pos)]


def _tile_pos(ui, tile):
    size = compute_tile_size(ui.screen_width, ui.screen_height, ui.game_engine.state.map)
    camera = ui.camera
    return world_to_screen(
        tile.center[0] * size, tile.center[1] * size, camera.x, camera.y, camera.zoom
    )


def cities_are_founded_from_the_menu():
    """Dans la vraie boucle : le clic droit ouvre le menu, seul son bouton fonde la ville."""
    game = Game()
    state, colon = game.state, game.state.units[0]
    tile = state.map.tiles[colon.tile_id]
    colon.has_moved = True  # un colon fonde encore après son déplacement
    managers, seen = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((len(state.cities), _found_entry(ui) is not None))

    def right_click():
        return _mouse_event(managers[0], 3, _tile_pos(managers[0], tile))

    def click_entry():
        return _mouse_event(managers[0], 1, _found_entry(managers[0])[0].rect.center)

    _play([game], [right_click, [], click_entry, right_click], watch)
    assert seen == [(0, False), (0, True), (0, True), (1, False), (1, False)]
    assert colon not in state.units and state.cities[0].center_tile_id == tile.id
    assert managers[0]._context_menu_visible  # menu de la ville, sans colon


def _menu_actions(ui):
    """Actions proposées par le menu ouvert, sans doublon ; vide s'il est fermé."""
    return {entry[1] for entry in ui._context_all_btns} if ui._context_menu_visible else set()


def occupied_tiles_have_a_menu():
    """Dans la vraie boucle : une unité, amie ou ennemie, n'empêche pas d'aménager sa tuile."""
    game = Game()
    state = game.state
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    city = game.found_player_city()
    state.player_resources[0].update(gold=1000)
    state.map.tiles[city.center_tile_id].biome = Biome.PLAIN
    center = state.map.tiles[city.center_tile_id]
    foe_tile = next(t for t in (state.map.tiles[n] for n in sorted(center.neighbors))
                    if not t.is_water())
    city.tile_ids.add(foe_tile.id)
    friend = game.engine.spawn_unit(UnitType.SOLDIER, center.id, 0)
    foe = game.engine.spawn_unit(UnitType.SOLDIER, foe_tile.id, 1)
    managers, seen = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((_menu_actions(ui), ui.selected_unit, foe.hp < foe.BASE_HP))

    def click(button, tile):
        return lambda: _mouse_event(managers[0], button, _tile_pos(managers[0], tile))

    escape = _key(pygame.K_ESCAPE)
    _play([game], [
        click(3, center), escape, click(3, foe_tile), escape,
        click(1, center), click(3, foe_tile), [], click(1, foe_tile), [], [],
    ], watch)
    menus = [actions for actions, _, _ in seen]
    offered = {"manage_city", "build"}  # aucune recrue : la tuile est prise
    assert menus[1] == offered | {"disband", "phalanx"} and menus[3] == menus[6] == offered, menus
    assert menus[0] == menus[2] == menus[4] == set(), menus
    # Le clic droit n'attaque ni ne désélectionne ; le clic gauche attaque toujours
    assert seen[6][1] is friend and not seen[7][2], seen
    assert seen[-1][2], seen


def occupied_tiles_only_offer_what_is_allowed():
    """Le moteur accepte tout ce que propose une tuile occupée, et le brouillard reste muet."""
    game = Game()
    state, ui = game.state, game.ui
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    city = game.found_player_city()
    tiles = state.map.tiles
    for resource in ("food", "wood", "stone", "iron", "gold"):
        city.stock[resource] = 10_000
    state.player_resources[0]["gold"] = 10_000
    free = [t for t in game.free_land_tiles() if t.id not in city.tile_ids]
    border = next(t for t in free if t.neighbors & city.tile_ids
                  and state.map.dist(city.center_tile_id, t.id) <= gc.CITY_EXTENSION_RADIUS)
    game.engine.spawn_unit(UnitType.SOLDIER, border.id, 1)
    ui.open_construction_menu(border)
    assert _menu_actions(ui) == {"build", "buy_tile"}
    for _, action, payload, _ in list(ui._context_all_btns):
        if action == "build":
            assert game.engine.build_construction(border, payload, 0), payload
        else:
            assert game.engine.buy_tile(*payload, 0)

    # Territoire étranger : rien à y faire, donc pas de menu
    city.owner = 1
    ui.open_construction_menu(tiles[city.center_tile_id])
    assert not _menu_actions(ui)
    city.owner = 0

    # Une unité cachée ne change rien au menu ; en terre inconnue, il n'y en a pas
    hidden = next(t for t in free if t is not border)
    state.use_fow = state.use_ti = True
    state.visibility, state.discovered = 0, 1 << hidden.id
    ui.open_construction_menu(hidden)
    before = [(entry[0].text, entry[1]) for entry in ui._context_all_btns]
    game.engine.spawn_unit(UnitType.COLON, hidden.id, 1)
    state.visibility = 0
    ui.open_construction_menu(hidden)
    assert ui._context_menu_visible
    assert [(entry[0].text, entry[1]) for entry in ui._context_all_btns] == before
    ui.close_construction_menu()
    state.discovered = 0
    ui.open_construction_menu(hidden)
    assert not ui._context_menu_visible


def refused_foundation_stays_in_the_menu():
    """Indisponible, le bouton reste visible, sans effet, et l'infobulle dit pourquoi."""
    game = Game()
    city, ui = game.found_player_city(), game.ui
    tile = game.state.map.tiles[city.center_tile_id]
    ui.open_construction_menu(tile)
    assert _found_entry(ui) is None
    game.engine.spawn_unit(UnitType.COLON, tile.id, 0)
    ui.open_construction_menu(tile)
    game.draw(tile)
    button = _found_entry(ui)[0]
    assert button.muted
    assert not [entry for entry in ui._context_all_btns if entry[1] == "buy_unit"]  # tuile prise
    assert game.click(button.rect.center) is None and ui._context_menu_visible
    game.hover(button.rect.center)
    lines = [text for section in ui._tooltip_sections(button.rect.center) for text, _ in section.lines]
    assert ui.tooltip.visible and lines == [game.engine.found_city_error(tile.id)]
    # Rien ne dépasse de la plus petite fenêtre
    ui.update_positions(888, 500)
    ui.open_construction_menu(tile)
    area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, 888 - gc.SIDEBAR_WIDTH, 500 - gc.STATUS_H)
    assert area.contains(ui._get_context_menu_rect())


def the_menu_finds_the_colon_of_a_stack():
    """Pile d'unités, colon sélectionné, royaume voisin en mode Admin."""
    game = Game()
    state, ui = game.state, game.ui
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    first = state.units[0]
    tile = state.map.tiles[first.tile_id]
    others = [
        game.engine.spawn_unit(unit_type, free.id, 0)
        for unit_type, free in zip((UnitType.SOLDIER, UnitType.COLON), game.free_land_tiles())
    ]
    for unit in others:  # le moteur n'empile pas les unités de lui-même
        state.map.tiles[unit.tile_id].remove_unit(unit)
        tile.add_unit(unit)
    soldier, second = others
    tile.units[:] = [soldier, first, second]
    assert ui.colon_at(tile) is first
    ui.selected_unit = second
    assert ui.colon_at(tile) is second

    first.owner = second.owner = 1
    assert ui.colon_at(tile) is None  # le colon d'un autre ne se commande pas
    ui.set_view_mode(ViewMode.ADMIN)
    ui.open_construction_menu(tile)
    game.draw()
    action = game.click(_found_entry(ui)[0].rect.center)
    assert action == ("found_city", second)
    main._found_city(second, ui, UnitSelector())
    assert [city.owner for city in state.cities] == [1]


def _hatched_kinds(game, selector):
    """Dessine la carte et rend les sortes de hachures présentes sur chaque tuile."""
    renderer, sites = game.renderer, game.renderer._city_sites
    sites._scaled = None
    renderer.render(game.screen, game.state, game.camera, 2, None, 0.016, selector)
    if sites._scaled is None:  # rien n'a été dessiné
        return {}
    surface, (left, top) = sites._image
    ids = renderer.world.ids
    kinds = {}
    for y in range(surface.get_height()):
        for x in range(surface.get_width()):
            red, green, _, alpha = surface.get_at((x, y))
            if alpha > 200:
                kind = "rouge" if red > 2 * green else "gris"
                kinds.setdefault(int(ids[top + y, left + x]), set()).add(kind)
    return kinds


def forbidden_sites_are_hatched_for_a_colon():
    """Gris pour ses villes, rouge pour les autres, rien sur l'eau ni sans colon sélectionné."""
    game = Game()
    state, engine = game.state, game.engine
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    capital = game.found_player_city()
    tiles = game.free_land_tiles()
    far = max(tiles, key=lambda t: state.map.dist(capital.center_tile_id, t.id))
    foreign_city = City("Loin", 1, far.id, state)
    state.add_city(foreign_city)
    colon = engine.spawn_unit(UnitType.COLON, capital.center_tile_id, 0)
    selector = UnitSelector()
    main._select_unit(colon, game.ui, selector)

    # Mode Joueur : la ville étrangère, inconnue, ne se trahit pas
    game.renderer.clear_cache()
    kinds = _hatched_kinds(game, selector)
    assert kinds and all(kind == {"gris"} for kind in kinds.values())
    assert all(state.discovered >> tile_id & 1 for tile_id in kinds)

    # Mode Admin : toutes les terres refusées, et elles seules
    game.ui.set_view_mode(ViewMode.ADMIN)
    kinds = _hatched_kinds(game, selector)
    refused = {t.id for t in state.map.tiles.values()
               if not t.is_water() and engine.found_city_error(t.id)}
    assert set(kinds) == refused
    assert kinds[far.id] == {"rouge"} and {"gris"} in kinds.values()
    assert all(len(kind) == 1 for kind in kinds.values())

    # L'image ne change qu'avec les villes, et disparaît avec la sélection
    image = game.renderer._city_sites._image
    game.renderer.clear_cache()
    _hatched_kinds(game, selector)
    assert game.renderer._city_sites._image is image
    foreign_city.owner = 0
    game.renderer.clear_cache()
    assert _hatched_kinds(game, selector)[far.id] == {"gris"}
    selector.deselect_unit()
    assert not _hatched_kinds(game, selector)
    soldier = engine.spawn_unit(UnitType.SOLDIER, tiles[0].id, 0)
    selector.select_unit(soldier, state)
    assert not _hatched_kinds(game, selector)


def hatchings_differ_without_color():
    """Les deux hachures ont des traits de sens opposés, même sur une carte réduite."""
    for step in (1, 2):
        codes = {kind: hatch_codes(np.full((64, 64), kind, np.uint8), step) for kind in (OWN, FOREIGN)}
        rising, falling = codes[OWN] == OWN, codes[FOREIGN] == FOREIGN
        assert 0 < rising.mean() < 0.3 and 0 < falling.mean() < 0.3
        assert (rising[step:, :-step] == rising[:-step, step:]).all()
        assert (falling[step:, step:] == falling[:-step, :-step]).all()
        assert not (rising[step:, step:] == rising[:-step, :-step]).all()


def _facing_a_soldier(game):
    """Un cavalier du joueur et un soldat ennemi à trois tuiles, en terrain découvert."""
    state, engine = game.state, game.engine
    if state.get_kingdom(1) is None:
        state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    for unit in list(state.units):
        engine.remove_unit(unit)
    tiles = state.map.tiles
    for tile in tiles.values():
        tile.biome = Biome.PLAIN
    width, height = state.map.width, state.map.height
    center = min(tiles.values(), key=lambda t: abs(t.center[0] - width / 2) + abs(t.center[1] - height / 2))
    start = next(t for t in sorted(tiles) if state.map.dist(center.id, t) == 3)
    knight = engine.spawn_unit(UnitType.CAVALRY, start, 0)
    foe = engine.spawn_unit(UnitType.SOLDIER, center.id, 1)
    state.use_ti, state.discovered = True, (1 << max(tiles) + 1) - 1
    state.use_fow = True
    state.update_fow()
    return knight, foe


def _marked_tiles(game, selector):
    """Dessine la carte et rend les tuiles portant des marques de zone de contrôle."""
    marks = game.renderer._control_marks
    marks._scaled = None
    game.renderer.render(game.screen, game.state, game.camera, 2, None, 0.016, selector)
    return set() if marks._scaled is None else set.union(*marks._sites)


def enemy_zones_are_marked_and_explained():
    """Marques et infobulle d'une zone de contrôle, seulement pour des ennemis visibles."""
    game = Game()
    state, engine, tiles = game.state, game.engine, game.state.map.tiles
    knight, foe = _facing_a_soldier(game)
    selector = UnitSelector()
    around = tiles[foe.tile_id].neighbors
    state.use_fow = False

    def select(unit):
        game.renderer.clear_cache()
        selector.select_unit(unit, state)
        game.ui.selected_unit = unit

    def tooltip(tile_id):
        game.ui.hovered_tile = tiles[tile_id]
        return {s.title: [text for text, _ in s.lines] for s in game.ui._tooltip_sections((0, 0))}

    select(knight)
    assert _marked_tiles(game, selector) == around
    text = tooltip(min(around))["Zone de contrôle"]
    assert text == ["Soldat (Barbares)", "Y entrer arrête l'unité pour ce tour"]
    assert "Zone de contrôle" not in tooltip(foe.tile_id)

    # Un avion ignore les zones, et sans sélection rien n'est montré
    far = max(tiles, key=lambda t: state.map.dist(foe.tile_id, t))
    select(engine.spawn_unit(UnitType.PLANE, far, 0))
    assert not _marked_tiles(game, selector)
    assert "Zone de contrôle" not in tooltip(min(around))
    selector.deselect_unit()
    assert not _marked_tiles(game, selector)
    engine.remove_unit(tiles[far].units[0])

    # Dans le brouillard, ni marque, ni infobulle, ni tuile manquante ne trahissent l'ennemi
    state.use_fow = True
    state.update_fow()
    select(knight)
    assert not _marked_tiles(game, selector)
    assert "Zone de contrôle" not in tooltip(min(around))
    assert foe.tile_id in selector.get_reachable_tiles()

    # Un fort se voit même sans sa garnison ; en longer l'enceinte est interdit
    city = City("Bourg", 1, foe.tile_id, state)
    state.add_city(city)
    tiles[foe.tile_id].constructions.append(Fort(tiles[foe.tile_id]))
    engine.remove_unit(foe)
    select(knight)
    assert not _marked_tiles(game, selector)  # bâti hors de vue : rien ne le trahit
    engine.remember(0, 1 << foe.tile_id)
    select(knight)
    assert _marked_tiles(game, selector) == around | {foe.tile_id}
    assert tooltip(min(around))["Zone de contrôle"][0] == "Fort (inconnu)"
    state.diplomacy.met[0] = {1}
    assert tooltip(min(around))["Zone de contrôle"][0] == "Fort (Barbares)"
    ring = next(t for t in around if tiles[t].neighbors & around)
    engine.remove_unit(knight)
    soldier = engine.spawn_unit(UnitType.SOLDIER, ring, 0)
    soldier.max_distance = 1  # trop peu pour ressortir de la zone et y revenir
    select(soldier)
    barred = min(tiles[ring].neighbors & around)
    assert barred not in selector.get_reachable_tiles()
    assert "Pas de passage direct le long du fort" in tooltip(barred)["Zone de contrôle"]
    assert tooltip(ring)["Zone de contrôle"][-1] == "On peut en repartir à chaque tour"


def hidden_enemy_stops_and_is_announced():
    """Arrêté par ce qu'il ne voyait pas, le joueur l'apprend à l'arrivée."""
    game = Game()
    state, tiles = game.state, game.state.map.tiles
    knight, foe = _facing_a_soldier(game)
    selector = UnitSelector()
    selector.select_unit(knight, state)
    main._move_unit(game.ui, selector, foe.tile_id)
    assert knight.tile_id in tiles[foe.tile_id].neighbors
    assert state.visibility >> foe.tile_id & 1
    assert not selector.is_unit_selected()
    assert "jusque-là cachée" in game.ui.notifications.messages[-1][0]


def control_marks_have_their_own_shapes():
    """Points, croix et hachures se distinguent sans la couleur, même sur une carte réduite."""
    for step in (1, 2):
        dots, crosses = (
            mark_codes(np.full((80, 80), kind, np.uint8), step=step) == 2 for kind in (BY_UNIT, BY_FORT)
        )
        hatches = hatch_codes(np.full((80, 80), OWN, np.uint8), step) == OWN
        assert 0 < dots.mean() < crosses.mean() < 0.15
        for marks in (dots, crosses):
            assert not (marks == hatches).all()
            assert (~marks).all(axis=1).any()  # des lignes vides entre les marques


def research_shortcuts():
    """T ouvre le panneau, Échap ne ferme que lui, à travers la vraie boucle de jeu."""
    seen = []
    keys = (pygame.K_t, pygame.K_ESCAPE, pygame.K_t, pygame.K_t)
    _play([Game()], map(_key, keys), lambda ui: seen.append(ui.research_panel.visible))
    assert seen == [False, True, False, True, False]


def new_game_deselects_the_unit():
    """R abandonne la sélection de l'ancienne partie, et ses nombres de dégâts."""
    games = [Game(), Game()]
    state = games[0].state
    selector, selected = UnitSelector(), []

    def watch(ui):
        selected.append(ui.selected_unit)
        if len(selected) == 1:
            selector.select_unit(state.units[0], state)
        elif len(selected) == 2:
            ui.renderer.add_damage_number(state.units[0].tile_id, 5, state.map, 2)

    original = main.UnitSelector
    main.UnitSelector = lambda: selector
    try:
        ui = _play(games, [[], _key(pygame.K_r)], watch)
    finally:
        main.UnitSelector = original
    assert selected == [None, state.units[0], None]
    assert ui.game_engine is games[1].engine
    assert not ui.renderer.damage_numbers


def start_screen_with_the_mouse():
    """Les boutons changent les réglages dans leurs bornes, puis lancent la partie."""
    start = StartScreen()
    assert start.settings == GameSettings()
    start.layout((gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT))

    def click(button):
        event = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=button.rect.center)
        return start.handle_event(event)

    for name, (low, high) in LIMITS.items():
        for _ in range(high + 1):
            assert click(start.step_buttons[name, 1]) is None
        assert getattr(start.settings, name) == high
        for _ in range(high + 1):
            click(start.step_buttons[name, -1])
        assert getattr(start.settings, name) == low
    start = StartScreen(GameSettings(seed=12, city_states=5))
    start.layout((gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT))
    click(start.map_size_buttons[MapSize.MEDIUM])
    assert start.settings == GameSettings(seed=12, city_states=2, map_size=MapSize.MEDIUM)
    click(start.step_buttons["city_states", 1])  # sans effet : déjà au maximum
    click(start.map_size_buttons[MapSize.MEDIUM])
    assert start.settings.city_states == 2
    click(start.map_size_buttons[MapSize.LARGE])
    assert start.settings == GameSettings(seed=12, city_states=5)  # le choix précédent revient
    click(start.map_size_buttons[MapSize.MEDIUM])
    click(start.step_buttons["city_states", -1])
    click(start.map_size_buttons[MapSize.LARGE])
    assert start.settings.city_states == 1  # sauf s'il a été modifié entre-temps
    click(start.random_button)
    assert start.settings.seed is None
    assert click(start.start_button) == "start"
    assert click(start.tutorial_button) == "tutorial"
    assert click(start.quit_button) == "quit"


def start_screen_with_the_keyboard():
    """Flèches et chiffres règlent la partie, Entrée la lance avec ces réglages."""
    def key(code, unicode=""):
        return pygame.event.Event(pygame.KEYDOWN, key=code, unicode=unicode)

    screen = pygame.display.set_mode((gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT))
    frames = iter([
        [key(pygame.K_RIGHT), key(pygame.K_DOWN), key(pygame.K_LEFT)],
        [key(pygame.K_4, "4"), key(pygame.K_2, "2"), key(pygame.K_BACKSPACE)],
        [key(pygame.K_RIGHT), key(pygame.K_a, "a")],
        [key(pygame.K_UP), key(pygame.K_UP), key(pygame.K_LEFT)],
        [key(pygame.K_RETURN)],
    ])
    original = pygame.event.get
    pygame.event.get = lambda: next(frames)
    try:
        settings = StartScreen().run(screen, pygame.time.Clock())
    finally:
        pygame.event.get = original
    assert settings == GameSettings(
        humans=2, ai_kingdoms=1, seed=4, map_size=MapSize.MEDIUM, city_states=2
    )


def start_screen_fits_in_the_default_window():
    """Rien ne déborde du panneau ni ne se chevauche, même avec tous les royaumes."""
    size = (gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT)
    everything = {name: high for name, (_, high) in LIMITS.items()}
    start = StartScreen(GameSettings(seed=999999, **everything))
    start.draw(pygame.display.set_mode(size), (0, 0))
    assert pygame.Rect((0, 0), size).contains(start._panel)
    rects = [button.rect for button in start._buttons()]
    assert all(start._panel.contains(rect) for rect in rects)
    assert all(rect.collidelist(rects[:i]) == -1 for i, rect in enumerate(rects))
    assert not start._row_rect(len(ROWS) - 1).colliderect(start.start_button.rect)


def _set_quick_save(path):
    """Met ce fichier à la place de la sauvegarde rapide, que F9 charge."""
    main.SAVES.mkdir(exist_ok=True)
    shutil.copyfile(path, main.SAVES / QUICK_FILE)


def map_size_survives_new_games_and_reloads():
    """R, l'écran de fin et F9 gardent la taille de la partie, ou prennent celle de la sauvegarde."""
    small = {"WIDTH": 80, "HEIGHT": 60, "MEDIUM_WIDTH": 60, "MEDIUM_HEIGHT": 40}
    usual = {name: getattr(gc, name) for name in small}
    original = main.StartScreen
    delay, end_screen.INPUT_DELAY = end_screen.INPUT_DELAY, 0  # ses images sont comptées
    medium = GameSettings(map_size=MapSize.MEDIUM, ai_kingdoms=1)
    seen, managers = [], []
    # Certaines seeds n'ont pas la place de toutes les cités-états : pas de carte au hasard ici
    draw_seed = GameSettings.draw_seed

    def watch(ui):
        state = ui.game_engine.state
        managers.append(ui)
        seen.append((state.map.width, state.map.height, sum(k.is_city_state for k in state.kingdoms)))
        if len(seen) == 1:
            save_game(state, medium_path)
        if len(seen) == 3:  # le prochain R vient de l'écran de fin
            state.winner, state.victory_type, state.victory_turn = 0, "domination", 1

    def load(path):
        managers[-1].camera.center_on(100, 100, *SCREEN_SIZE, 5)
        _set_quick_save(path)
        return _key(pygame.K_F9)

    def new_game_after_loading():
        assert managers[-1].camera.zoom == 1  # vue d'ensemble de la nouvelle carte
        return _key(pygame.K_r)

    with tempfile.TemporaryDirectory() as folder:
        medium_path, large_path = f"{folder}/moyenne.json", f"{folder}/grande.json"
        try:
            for name, value in small.items():
                setattr(gc, name, value)
            GameSettings.draw_seed = lambda settings: 5
            save_game(main._setup_game(5, GameSettings())[0], large_path)
            main.StartScreen = lambda: StartScreen(medium)
            _play(None, [
                [], _key(pygame.K_r), _key(pygame.K_r),
                lambda: load(large_path), new_game_after_loading,
                lambda: load(medium_path), new_game_after_loading, [],
            ], watch)
        finally:
            main.StartScreen = original
            GameSettings.draw_seed = draw_seed
            end_screen.INPUT_DELAY = delay
            for name, value in usual.items():
                setattr(gc, name, value)
    medium_map, large_map = (60, 40, 2), (80, 60, 3)
    assert seen == [medium_map] * 4 + [large_map] * 2 + [medium_map] * 3, seen


def old_save_with_merchants_goes_on():
    """F9 charge une partie qui contenait des marchands ; elle se dessine et son tour finit."""
    path = "test/core/saves/marchands.json"
    seen = []

    def watch(ui):
        state = ui.game_engine.state
        seen.append((state.turn, [unit.unit_type for unit in state.units]))

    _set_quick_save(path)
    # Deux fois Espace : la première signale qu'aucune recherche n'est en cours
    _play([Game()], [_key(pygame.K_F9), _key(pygame.K_SPACE), _key(pygame.K_SPACE)], watch)
    assert seen[1] == (0, [UnitType.SOLDIER]) and seen[-1] == (1, [UnitType.SOLDIER]), seen


def _inner_cells(game_map, step):
    """(tuile, cellule entourée des siennes) : les contours dessinés, eux, sont arrondis."""
    found = []
    for tile in list(game_map.tiles.values())[::step]:
        cells = set(tile.cells)
        found += [(tile, (x, y)) for x, y in tile.cells if all(
            (x + dx, y + dy) in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)
        )][:1]
    return found


def medium_map_is_framed_and_clicks_are_exact():
    """À toute taille de fenêtre, échelle et zoom, le clic vise la tuile dessinée dessous."""
    state = GameState(*MapSize.MEDIUM.dimensions, seed=3, tile_area=gc.TILE_AVG_AREA, log=False)
    state.use_fow = state.use_ti = False
    renderer = RenderPipeline(pygame.font.SysFont(None, 15), gc.BIOME_COLORS)
    game_map, targets = state.map, _inner_cells(state.map, 3)
    for window_size in ((888, 500), (1280, 720), (1920, 1080), (3840, 2160)):
        for scale in SCALES:
            window = pygame.display.set_mode(window_size)
            display = Display(window)
            display.scale = scale
            display._refresh()
            size = display.screen.get_size()
            tile_size = compute_tile_size(*size, game_map)
            area = pygame.Rect(0, 0, size[0] - gc.SIDEBAR_WIDTH, size[1] - gc.STATUS_H)
            area.x = gc.SIDEBAR_WIDTH
            camera = Camera()
            camera.update(0, game_map, tile_size, *size)
            left, top = world_to_screen(0, 0, camera.x, camera.y, 1)
            for before, world, view in (
                (left - area.x, game_map.width * tile_size, area.width),
                (top, game_map.height * tile_size, area.height),
            ):  # centrée si elle est plus petite que la vue, calée sur son bord sinon
                assert abs(before - max(0, view - world) / 2) <= 1, (size, scale)

            for zoom in (1, 1.1, 2.3, 6, 25):
                focus = targets[len(targets) // 3][0].center
                camera.center_on(*(c * tile_size for c in focus), *size, zoom)
                camera.update(0, game_map, tile_size, *size)
                renderer.render(display.screen, state, camera, tile_size, None, 0.016)
                view = View(camera, tile_size, size)
                checked = 0
                for tile, cell in targets:
                    pos = world_to_screen(
                        *((c + 0.5) * tile_size for c in cell), camera.x, camera.y, zoom
                    )
                    if not area.collidepoint(pos):
                        continue
                    pos = display.position(
                        [math.ceil(v * w / s) for v, w, s in zip(pos, window_size, size)]
                    )
                    assert get_hovered_tile(game_map, camera, tile_size, pos) is tile
                    x, y = ((v - o) / view.scale for v, o in zip(pos, area.topleft))
                    assert renderer.world.ids[int(view.top + y), int(view.left + x)] == tile.id
                    checked += 1
                assert checked, (size, zoom)


def _hotseat_game():
    """Partie à deux humains et une IA inactive, chacun avec une ville loin des autres."""
    game = Game()
    game.state.add_kingdom(Kingdom(1, "Joueur 2", (235, 70, 170)))
    game.state.add_kingdom(Kingdom(2, "Barbares", (190, 70, 60), is_ai=True))
    first = game.found_player_city()
    tiles = sorted(
        game.free_land_tiles(), key=lambda t: game.state.map.dist(first.center_tile_id, t.id)
    )
    # Sans passer par des colons : la carte est trop petite pour l'écart imposé entre villes
    for owner, tile in ((1, tiles[-1]), (2, tiles[len(tiles) // 2])):
        game.state.add_city(City(f"Ville {owner}", owner, tile.id, game.state))
    game.state.settled_kingdoms = {0, 1, 2}
    return game


def handing_over_leaves_nothing_of_the_previous_player():
    """Sélection, menu, panneau, infobulle, annonces et dégâts disparaissent au changement."""
    game = _hotseat_game()
    ui, state = game.ui, game.state
    tile = state.map.tiles[state.cities[0].center_tile_id]
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, tile.id, 0)
    selector = UnitSelector()
    selector.select_unit(soldier, state)
    ui.set_view_mode(ViewMode.ADMIN)
    ui.hovered_tile, ui.selected_unit = tile, soldier
    game.hover((600, 400))
    assert ui.tooltip.visible
    ui.open_construction_menu(tile)
    ui.research_panel.toggle()
    ui.inventory_panel.toggle(state)
    ui.notifications.push("secret")
    game.renderer.add_damage_number(tile.id, 5, state.map, 2)

    assert game.engine.start_research(0, "forge")
    main._end_turn(ui, selector)
    assert state.current_player == 1 and ui.handoff.visible
    assert not selector.is_unit_selected()
    assert ui.view_mode is ViewMode.PLAYER and state.use_fow and state.use_ti
    assert not (ui._context_menu_visible or ui.research_panel.visible or ui.tooltip.visible)
    assert not ui.inventory_panel.visible
    assert not (ui.notifications.messages or game.renderer.damage_numbers)
    assert ui.hovered_tile is None and ui.selected_unit is None
    assert not state.discovered >> tile.id & 1


def handoff_screen_hides_everything_until_confirmed():
    """L'écran est identique quelle que soit la partie dessous, et ne cède qu'à sa validation."""
    game = _hotseat_game()
    assert game.engine.start_research(0, "forge")
    main._end_turn(game.ui, UnitSelector())
    handoff = game.ui.handoff
    pictures = []
    for color in ((255, 0, 0), (0, 0, 255)):
        game.screen.fill(color)
        handoff.draw(game.screen, (0, 0))
        pictures.append(pygame.image.tobytes(game.screen, "RGB"))
    assert pictures[0] == pictures[1]

    def send(event_type, **attributes):
        return handoff.handle_event(pygame.event.Event(event_type, attributes))

    for code in (pygame.K_SPACE, pygame.K_ESCAPE, pygame.K_t, pygame.K_F1):
        assert send(pygame.KEYDOWN, key=code)
    assert send(pygame.MOUSEWHEEL, y=1)
    assert send(pygame.MOUSEBUTTONUP, button=1, pos=game.ui.next_turn_button.rect.center)
    assert not send(pygame.KEYDOWN, key=pygame.K_F5)
    assert handoff.visible
    assert send(pygame.MOUSEBUTTONUP, button=1, pos=handoff.button.rect.center)
    assert not handoff.visible


def each_human_gets_their_own_notifications():
    """Les annonces d'un round attendent le tour de leur destinataire."""
    game = _hotseat_game()
    selector = UnitSelector()
    for kingdom in game.state.kingdoms:
        kingdom.research_progress = 1000
    assert game.engine.start_research(0, "forge") and game.engine.start_research(1, "ecriture")
    main._end_turn(game.ui, selector)
    assert not game.ui.notifications.messages
    main._end_turn(game.ui, selector)
    game.engine.last_events = [GameEvent("famine", "Famine", "du second", 1, "danger")]
    assert ["Forge" in text for text, _ in game.ui.notifications.messages] == [True]
    assert game.engine.start_research(0, "outillage")
    main._end_turn(game.ui, selector)
    texts = [text for text, _ in game.ui.notifications.messages]
    assert len(texts) == 2 and "Écriture" in texts[0] and "du second" in texts[1]


def eliminated_human_is_announced():
    """Le joueur éliminé est annoncé au suivant, et sa disparition supprime le passage de main."""
    game = _hotseat_game()
    game.engine.capture_city(game.state.get_cities_by_owner(1)[0], 0)
    assert game.engine.start_research(0, "forge")
    main._end_turn(game.ui, UnitSelector())
    assert game.state.current_player == 0 and game.state.turn == 1
    assert not game.ui.handoff.visible
    assert game.ui.notifications.messages == [("Joueur 2 est éliminé", "danger")]


def hotseat_through_the_real_loop():
    """Deux humains jouent un round complet : passages de main, caméra, brouillard."""
    game = _hotseat_game()
    state, seen = game.state, []
    button_pos = None
    capitals = {
        city.owner: state.map.tiles[city.center_tile_id].center for city in state.cities
    }

    def watch(ui):
        nonlocal button_pos
        x, y = ui.next_turn_button.rect.center
        width, height = pygame.display.get_window_size()
        button_pos = (round(x * width / ui.screen_width), round(y * height / ui.screen_height))
        camera = ui.camera
        seen.append((
            state.current_player, state.turn, ui.handoff.visible, camera.zoom > 1,
            ui.next_turn_button.text == "Confirmer",
        ))
        if not ui.handoff.visible and camera.zoom > 1:  # la capitale est à l'écran
            size = pygame.display.get_window_size()
            x, y = capitals[state.current_player]
            tile_size = compute_tile_size(*size, ui.game_engine.state.map)
            pos = world_to_screen(x * tile_size, y * tile_size, camera.x, camera.y, camera.zoom)
            assert pygame.Rect((0, 0), size).collidepoint(pos)

    def click_turn():
        return [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=button_pos)]

    space, enter = _key(pygame.K_SPACE), _key(pygame.K_RETURN)
    escape = _key(pygame.K_ESCAPE)
    _play(
        [game], [enter, space, escape, space, click_turn, space, enter, click_turn, space, enter],
        watch,
    )
    assert seen == [
        (0, 0, True, False, False),
        (0, 0, False, True, False),
        (0, 0, False, True, True),
        (0, 0, False, True, False),
        (0, 0, False, True, True),
        (1, 0, True, True, False),
        (1, 0, True, True, False),
        (1, 0, False, True, False),
        (1, 0, False, True, True),
        (0, 1, True, True, False),
        (0, 1, False, True, False),
    ]


def _diplomatic_game(met=(1, 2), humans=1):
    """Partie où le joueur connaît les royaumes `met` : 1 et 2 sont grands, 3 est une cité-état."""
    game = Game()
    state = game.state
    game.found_player_city()
    names = ("Barbares", "Nomades", "Raguse")
    sites = [t for t in reversed(game.free_land_tiles()) if t.id not in state.cities[0].tile_ids]
    for i, name in enumerate(names, 1):
        is_ai = i >= humans
        state.add_kingdom(Kingdom(i, name, (60 * i, 90, 200 - 40 * i), is_ai=is_ai,
                                  is_city_state=i == 3))
        state.add_city(City(f"Capitale {i}", i, sites[i * 25].id, state))
        state.player_resources[i]["gold"] = 200
    state.player_resources[0]["gold"] = 200
    state.diplomacy.met[0] = set(met)
    state.turn = 20
    game.ui.update_positions(*SCREEN_SIZE)
    return game


def _diplomacy_zone(game, *key):
    game.draw()
    return game.ui.diplomacy.panel.zone_rect(key).center


def _diplomatic_action(game, label):
    """Position du bouton d'action qui porte ce libellé."""
    game.draw()
    panel = game.ui.diplomacy.panel
    index = [action.label for action in panel._actions].index(label)
    return panel.zone_rect(("action", index)).center


def maps_and_visions_are_bought_in_the_panel():
    """La carte découvre sans montrer ; la vision montre, puis la guerre la referme."""
    game = _diplomatic_game(met=(1,))
    state, panel = game.state, game.ui.diplomacy.panel
    state.diplomacy.default = Status.NEUTRAL
    state.use_fow = state.use_ti = True
    state.update_fow()
    game.engine.register_ai(SimpleNamespace(kingdom_id=1, answer=lambda *_: None))
    game.engine.refresh_discovery(1)
    theirs = state.own_visibility(1)
    game.ui.toggle_diplomacy_panel()

    def button(label):
        game.draw()
        offers = [action.label.split(" :")[0] for action in panel._intel]
        return panel.zone_rect(("action", len(panel._actions) + offers.index(label))).center

    game.click(button("Sa carte"))
    assert state.discovered & theirs == theirs and not state.visibility & theirs
    game.click(button("Sa vision"))
    assert state.visibility & theirs == theirs
    assert "Vous voyez" in game.ui.notifications.messages[-1][0]
    assert game.engine.diplomacy.declare_war(1, 0)
    assert not state.visibility & theirs


def diplomacy_panel_lists_only_met_kingdoms():
    """Un royaume jamais rencontré n'apparaît nulle part, pas même comme ennemi d'un autre."""
    import ui.diplomacy_panel as module
    game = _diplomatic_game(met=())
    assert game.click(game.ui.diplomacy_button.rect.center) == "diplomacy_panel"
    panel = game.ui.diplomacy.panel
    game.draw()
    assert panel.visible and panel._kingdoms == [] and panel.selected is None
    game.state.diplomacy.met[0] = {1, 3}
    written, original = [], module.draw_text
    module.draw_text = lambda surface, text, *a, **k: written.append(text) or original(surface, text, *a, **k)
    try:
        panel.invalidate()
        for kingdom_id in (1, 3):
            game.click(_diplomacy_zone(game, "select", kingdom_id))
            game.draw()
            assert panel.selected == kingdom_id
    finally:
        module.draw_text = original
    assert "Barbares" in written and "Raguse" in written
    assert not any("Nomades" in text for text in written)


def diplomacy_panel_acts_and_explains():
    """Offrir, commercer et déclarer la guerre passent par le moteur ; un refus dit pourquoi."""
    game = _diplomatic_game(met=(1, 3))
    state, diplomacy, panel = game.state, game.engine.diplomacy, game.ui.diplomacy.panel
    answers = ["Nous préférons la guerre", None, None]
    game.engine.register_ai(SimpleNamespace(kingdom_id=1, answer=lambda *_: answers.pop(0)))
    game.ui.toggle_diplomacy_panel()
    peace = _diplomatic_action(game, "Proposer la paix")
    assert game.click(peace) == "diplomacy_panel"
    assert panel.reply == ("Refus de Barbares : Nous préférons la guerre", False)
    game.draw()
    assert "réessayez" in panel._actions[0].error
    game.click(peace)  # impossible : rien n'est envoyé
    assert len(answers) == 2
    state.diplomacy.refusals.clear()
    panel.invalidate()
    game.click(_diplomatic_action(game, "Paix contre 50 or"))
    assert not are_hostile(state, 0, 1) and state.player_resources[0]["gold"] == 150
    assert any("Paix" in text for text, _ in game.ui.notifications.messages)
    assert game.ui.diplomacy.pop_change() and not game.ui.diplomacy.pop_change()

    game.click(_diplomatic_action(game, "Accord commercial"))
    assert state.diplomacy.relation(0, 1).trade
    game.draw()
    assert "Trêve" in panel._actions[-1].error
    state.turn = 40
    war = _diplomatic_action(game, "Déclarer la guerre")
    for confirm in (False, True):
        game.click(war)
        dialog = game.ui.diplomacy.dialog
        game.draw()
        assert dialog.visible and not are_hostile(state, 0, 1)
        button = dialog.confirm_button if confirm else dialog.cancel_button
        assert dialog.handle_event(
            pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=button.rect.center))
        assert not dialog.visible and are_hostile(state, 0, 1) is confirm

    state.diplomacy.edit(0, 3).status = Status.NEUTRAL
    game.click(_diplomacy_zone(game, "select", 3))
    game.click(_diplomatic_action(game, "Donner 25 or"))
    assert state.diplomacy.influence[0, 3] == gc.GIFT_INFLUENCE
    assert diplomacy.pop_news(0) == []


def diplomacy_panel_fits_every_window():
    """À toutes les échelles, chaque zone visible est dans le panneau, à part des autres."""
    import ui.diplomacy_panel as module
    sizes = sorted({logical_size(window, scale) for scale in SCALES
                    for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})
    game = _diplomatic_game(met=(1, 2, 3))
    state, panel = game.state, game.ui.diplomacy.panel
    for kingdom in state.kingdoms:
        kingdom.name = f"Saint-Empire de Constantinople {kingdom.kingdom_id}"
    state.diplomacy.edit(0, 2).status = Status.ALLIANCE
    state.diplomacy.edit(0, 3).status = Status.NEUTRAL
    state.diplomacy.proposals = [Proposal("peace", 1, 0, gold=50)]
    written, original = [], module.draw_text

    def spy(surface, *args, **kwargs):
        clip = surface.get_clip()
        written.append(original(surface, *args, **kwargs).clip(clip))
        return written[-1]

    game.ui.toggle_diplomacy_panel()
    assert panel.selected == 1  # l'offre reçue est montrée d'abord
    module.draw_text = spy
    try:
        for size in sizes:
            game.ui.update_positions(*size)
            area = pygame.Rect(
                gc.SIDEBAR_WIDTH, 0, size[0] - gc.SIDEBAR_WIDTH, size[1] - gc.STATUS_H)
            for selected in (1, 2, 3):
                panel._select(selected)
                for notches in (0, -100):
                    screen = pygame.Surface(size)
                    game.ui.draw(screen, UnitType.SOLDIER, (0, 0))
                    panel._mouse = panel.rect.right - 60, panel.rect.centery
                    panel.scroll(notches)
                    panel._drawn_key = None
                    written.clear()
                    game.ui.draw(screen, UnitType.SOLDIER, (0, 0))
                    assert area.contains(panel.rect), (size, panel.rect)
                    inside, seen = pygame.Rect((0, 0), panel.rect.size), []
                    texts = [r for r in written if r.width and r.height]
                    assert all(inside.contains(r) for r in texts), size
                    for i, rect in enumerate(texts):
                        assert rect.inflate(0, -8).collidelist(
                            [r.inflate(0, -8) for r in texts[:i]]) == -1, (size, selected, rect)
                    for key, zone in panel._zones.items():
                        column = "list" if key[0] == "select" else "detail"
                        visible = zone if key[0] in ("close", "scroll") else zone.clip(panel._views[column])
                        if visible.width and visible.height:
                            assert inside.contains(visible), (size, key)
                            assert visible.collidelist(seen) == -1, (size, key)
                            seen.append(visible)
                            assert panel.zone_at(visible.move(panel.rect.topleft).center) == key
    finally:
        module.draw_text = original


def diplomacy_panel_blocks_the_map():
    """Aucun clic ne traverse le panneau ni la confirmation ; un clic à côté ferme le panneau."""
    game = _diplomatic_game()
    ui, panel = game.ui, game.ui.diplomacy.panel
    outside = (gc.SIDEBAR_WIDTH + 5, 600)
    assert not ui.is_mouse_over_ui(outside)
    assert ui.is_mouse_over_ui(ui.diplomacy_button.rect.center)
    ui.toggle_diplomacy_panel()
    game.draw()
    assert ui.is_mouse_over_ui(outside)
    assert game.click((panel.rect.x + 2, panel.rect.bottom - 3)) == "diplomacy_panel" and panel.visible
    picture = panel._surface
    game.draw()
    assert panel._surface is picture  # rien n'est refait sans changement
    assert game.click(outside) == "diplomacy_panel" and not panel.visible
    ui.toggle_inventory_panel()
    ui.toggle_diplomacy_panel()
    assert panel.visible and not ui.inventory_panel.visible
    ui.toggle_research_panel()
    assert ui.research_panel.visible and not panel.visible
    ui.toggle_research_panel()
    game.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    ui.diplomacy.ask_war(0, 1)
    assert ui.diplomacy.dialog.visible and ui.is_mouse_over_ui(outside)
    for event in (pygame.event.Event(pygame.MOUSEWHEEL, y=1), *_key(pygame.K_SPACE)):
        assert ui.diplomacy.dialog.handle_event(event)
    assert ui.diplomacy.dialog.visible


def attacking_a_peaceful_kingdom_asks_first():
    """Dans la vraie boucle : le clic ouvre une confirmation, Échap renonce, Entrée attaque."""
    game = _diplomatic_game(met=(1,))
    state = game.state
    tile = next(t for t in game.free_land_tiles() if any(
        not state.map.tiles[n].is_water() and not state.map.tiles[n].units for n in t.neighbors))
    near = next(n for n in tile.neighbors
                if not state.map.tiles[n].is_water() and not state.map.tiles[n].units)
    mine = game.engine.spawn_unit(UnitType.SOLDIER, tile.id, 0)
    other = game.engine.spawn_unit(UnitType.SOLDIER, near, 1)
    state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    seen, managers = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((ui.diplomacy.dialog.visible, are_hostile(state, 0, 1), other.hp < other.BASE_HP))

    def click(unit):
        return lambda: _mouse_event(managers[0], 1, _tile_pos(managers[0], state.map.tiles[unit.tile_id]))

    _play([game], [[], click(mine), click(other), _key(pygame.K_SPACE), _key(pygame.K_ESCAPE),
                   click(other), _key(pygame.K_RETURN), []], watch)
    assert seen[3:9] == [
        (True, False, False), (True, False, False), (False, False, False), (True, False, False),
        (False, True, True), (False, True, True),
    ], seen
    assert state.turn == 20


def offers_wait_for_the_other_human():
    """L'offre du premier joueur s'ouvre d'elle-même au tour du second, qui y répond."""
    game = _diplomatic_game(met=(1,), humans=2)
    state, ui, selector = game.state, game.ui, UnitSelector()
    state.kingdoms[0].is_ai = False
    ui.toggle_diplomacy_panel()
    game.click(_diplomatic_action(game, "Proposer la paix"))
    assert ui.diplomacy.panel.reply == ("Offre envoyée : réponse à son prochain tour", True)
    assert are_hostile(state, 0, 1) and not ui.diplomacy.pending()
    for kingdom in state.kingdoms:
        kingdom.current_research = "forge"
    ui.confirm_end_turn = lambda: True
    main._end_turn(ui, selector)
    assert state.current_player == 1 and ui.handoff.visible
    panel = ui.diplomacy.panel
    assert panel.visible and panel.selected == 0 and ui.diplomacy.button_label().endswith("1 offre")
    del ui.confirm_end_turn
    panel.close()
    assert not ui.confirm_end_turn() and "offre attend" in ui._end_turn_warning
    ui.toggle_diplomacy_panel()
    game.click(_diplomacy_zone(game, "accept", 0))
    assert not are_hostile(state, 0, 1) and not ui.diplomacy.pending()
    ui.confirm_end_turn = lambda: True
    main._end_turn(ui, selector)
    assert state.current_player == 0 and not panel.visible
    assert any("Paix entre" in text for text, _ in ui.notifications.messages)


def tooltips_tell_the_relation():
    """Les infobulles disent la relation, et annoncent qu'une attaque déclarerait la guerre."""
    game = _diplomatic_game(met=(1,))
    state, ui = game.state, game.ui
    state.use_fow = state.use_ti = False
    city = state.get_cities_by_owner(1)[0]
    tile = state.map.tiles[city.center_tile_id]
    unit = game.engine.spawn_unit(UnitType.SOLDIER, tile.id, 1)
    near = next(n for n in tile.neighbors if not state.map.tiles[n].is_water())
    ui.selected_unit = game.engine.spawn_unit(UnitType.SOLDIER, near, 0)
    ui.hovered_tile = tile
    assert unit is not None
    for status in (Status.NEUTRAL, Status.WAR, Status.TRUCE, Status.ALLIANCE):
        relation = state.diplomacy.edit(0, 1)
        relation.status, relation.truce_until = status, state.turn + 3
        label = f"{status.value.lower()} (3 tours)" if status is Status.TRUCE else status.value.lower()
        ui.attackable_tiles = set()
        sections = ui._tooltip_sections((600, 300))
        texts = [text for section in sections for text, _ in section.lines]
        assert texts.count(f"Relation : {label}") == 2
        assert ("Il faudrait déclarer la guerre" in texts) is (status is not Status.WAR)


def zones_follow_the_relations():
    """Dans la vraie boucle : pas de zone en paix, et dès la guerre déclarée elle est là."""
    game = _diplomatic_game(met=(1,))
    state, tiles = game.state, game.state.map.tiles
    knight, foe = _facing_a_soldier(game)
    around = tiles[foe.tile_id].neighbors
    state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    game.engine.spawn_unit(UnitType.SOLDIER, max(around - {min(around)}), 0)  # il voit l'ennemi
    seen, managers = [], []

    def watch(ui):
        managers[:] = [ui]
        marks = ui.renderer._control_marks._sites
        ui.hovered_tile = tiles[min(around)]
        titles = [s.title for s in ui._tooltip_sections((600, 300))] if ui.selected_unit else []
        seen.append((are_hostile(state, 0, 1), bool(marks[0]), "Zone de contrôle" in titles))

    def select():
        return _mouse_event(managers[0], 1, _tile_pos(managers[0], tiles[knight.tile_id]))

    def ask():
        managers[0].diplomacy.ask_war(0, 1)
        return []

    _play([game], [[], select, [], ask, _key(pygame.K_RETURN), []], watch)
    assert seen[3] == (False, False, False), seen
    assert seen[-1] == (True, True, True), seen


def fog_hides_the_names_of_unmet_kingdoms():
    """Ni infobulle ni étiquette ne nomme un royaume non rencontré, même sur une tuile connue."""
    game = _diplomatic_game(met=(1,))
    state, tiles = game.state, game.state.map.tiles
    known, unmet = (state.get_cities_by_owner(k)[0] for k in (1, 2))
    state.use_fow = state.use_ti = True
    state.discovered = (1 << len(tiles)) - 1
    state.visibility = 0
    captions, original = [], game.renderer._city_label
    game.renderer._city_label = lambda city, color, owner_label="", occupied=False: (
        captions.append(owner_label) or original(city, color, owner_label, occupied))
    for city, shown in ((known, True), (unmet, False)):
        tile = tiles[city.center_tile_id]
        tile.constructions.append(Fort(tile))
        near = next(t for t in tile.neighbors if not tiles[t].is_water())
        unit = game.engine.spawn_unit(UnitType.SOLDIER, near, 0)
        state.visibility = 0
        game.ui.selected_unit, texts = unit, []
        for hovered in (tile, tiles[near]):
            game.ui.hovered_tile = hovered
            texts += [t for s in game.ui._tooltip_sections((600, 300)) for t, _ in s.lines]
        name = state.get_kingdom(city.owner).name
        assert any(name in text for text in texts) is shown, texts
        assert any(text.startswith("Fort (") for text in texts), texts
    game.renderer.render_cities(game.screen, state, game.camera, 2)
    assert "IA Barbares" in captions and "IA Nomades" not in captions and "?" in captions


def right_click_never_declares_war():
    """Sur une unité en paix, le clic droit n'attaque pas ; le clic gauche demande d'abord."""
    game = _diplomatic_game(met=(1,))
    state, tiles = game.state, game.state.map.tiles
    city = state.cities[0]
    site = next(tiles[t] for t in sorted(tiles[city.center_tile_id].neighbors)
                if not tiles[t].is_water() and not tiles[t].units)
    city.tile_ids.add(site.id)
    near = next(t for t in site.neighbors if not tiles[t].is_water() and not tiles[t].units)
    guest = game.engine.spawn_unit(UnitType.SOLDIER, site.id, 1)
    mine = game.engine.spawn_unit(UnitType.SOLDIER, near, 0)
    state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    seen, managers = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((ui._context_menu_visible, ui.diplomacy.dialog.visible))

    def click(button, tile_id):
        return lambda: _mouse_event(managers[0], button, _tile_pos(managers[0], tiles[tile_id]))

    # Échap ne ferme que le menu : l'unité reste sélectionnée
    _play([game], [[], click(1, near), click(3, site.id), _key(pygame.K_ESCAPE),
                   click(1, site.id), click(3, site.id), []], watch)
    assert (True, False) in seen and seen[-1] == (False, True), seen
    assert not are_hostile(state, 0, 1) and guest.hp == guest.BASE_HP and mine.tile_id == near


def journal_keeps_losses_and_centers_the_map():
    """Les pertes sont annoncées, regroupées, gardées au journal ; un clic mène sur place."""
    game = Game()
    ui, engine = game.ui, game.engine
    tiles = [tile.id for tile in game.free_land_tiles()]
    for tile_id in (tiles[0], tiles[-1]):
        engine.note(0, "supply", "danger", "SOLDIER", tile_id, seen=False)
    ui.update((0, 0), 0.05)
    assert ui.notifications.messages == [
        ("2 pertes faute de ravitaillement : Soldat × 2", "danger")
    ]
    ui.toggle_research_panel()
    ui.toggle_journal_panel()
    assert ui.journal_panel.visible and not ui.research_panel.visible
    assert ui.is_mouse_over_ui(ui.journal_panel.rect.center)
    game.draw()
    rect, entry = ui.journal_panel._rows[0]
    assert entry.tile_id == tiles[-1]
    ui.camera.reset()
    assert game.click(rect.center) == "journal_panel"
    assert not ui.journal_panel.visible and ui.camera.zoom > 1
    ui.toggle_journal_panel()
    ui.hand_over()
    assert not ui.journal_panel.visible


SCENARIOS = {
    f.__name__: f
    for f in (
        hud_fits_every_window,
        shortcuts_are_all_listed,
        sidebar_survives_large_numbers_and_long_names,
        research_button_texts_never_touch,
        city_tooltip_fits_the_default_window,
        menu_background_click_is_consumed,
        draw_smoke,
        kingdoms_are_drawn_in_their_own_color,
        units_scale_without_blurring,
        terrain_refresh_matches_rebuild,
        world_fog_matches_rebuild,
        changes_out_of_sight_stay_hidden,
        roads_stay_on_land,
        sea_lanes_follow_the_ports,
        port_is_offered_on_the_coast_and_links_two_cities,
        stacked_units_have_distinct_positions,
        unit_without_image_gets_a_placeholder,
        building_without_image_gets_a_placeholder,
        player_mode_by_default,
        admin_mode_round_trip,
        placing_enemy_creates_a_kingdom_once,
        new_game_keeps_the_mode,
        tooltips_draw_on_tile_and_menu,
        menu_covers_the_buttons_below,
        end_screen_is_modal_until_the_player_continues,
        supply_is_computed_once_per_action,
        menu_fits_in_the_default_window,
        menu_offers_what_the_engine_accepts,
        shop_only_offers_units_the_engine_accepts,
        soldier_crosses_a_strait,
        city_panel_manages_the_inventory,
        city_panel_shows_the_shared_inventory,
        inventory_panel_manages_every_city,
        inventory_panel_fits_every_window,
        inventory_panel_texts_stay_in_their_place,
        inventory_panel_reports_problems,
        inventory_panel_blocks_the_map,
        inventory_panel_is_redrawn_only_when_it_changes,
        inventory_shortcuts,
        prices_follow_the_network_that_pays,
        attacker_killed_by_the_counter_is_deselected,
        splash_damage_is_displayed,
        animations_are_drawn_from_start_to_end,
        moving_unit_is_drawn_on_its_way,
        damage_numbers_wait_for_the_blow,
        animations_can_be_turned_off,
        sound_is_set_through_the_real_loop,
        sound_panel_fits_every_window,
        sound_button_leaves_room_to_the_panels,
        diplomacy_is_heard,
        game_runs_without_sound,
        every_sound_can_be_loaded,
        changing_the_point_of_view_clears_animations,
        attack_preview_in_the_tooltip,
        completed_research_is_announced,
        visible_events_are_announced,
        research_panel_starts_available_research,
        research_choice_clears_end_turn_warning,
        completed_tree_does_not_require_confirmation,
        idle_colon_requires_confirmation,
        only_colons_able_to_move_require_confirmation,
        one_confirmation_for_every_reason,
        idle_colon_through_the_real_loop,
        hotseat_only_checks_the_current_player,
        research_panel_blocks_the_map,
        research_tooltips_leave_the_card_visible,
        research_panel_fits_every_window,
        research_shortcuts,
        game_runs_on_a_poor_console,
        refused_city_is_explained,
        cities_are_founded_from_the_menu,
        occupied_tiles_have_a_menu,
        occupied_tiles_only_offer_what_is_allowed,
        refused_foundation_stays_in_the_menu,
        the_menu_finds_the_colon_of_a_stack,
        forbidden_sites_are_hatched_for_a_colon,
        hatchings_differ_without_color,
        enemy_zones_are_marked_and_explained,
        hidden_enemy_stops_and_is_announced,
        control_marks_have_their_own_shapes,
        new_game_deselects_the_unit,
        start_screen_with_the_mouse,
        start_screen_with_the_keyboard,
        start_screen_fits_in_the_default_window,
        map_size_survives_new_games_and_reloads,
        old_save_with_merchants_goes_on,
        medium_map_is_framed_and_clicks_are_exact,
        handing_over_leaves_nothing_of_the_previous_player,
        handoff_screen_hides_everything_until_confirmed,
        each_human_gets_their_own_notifications,
        eliminated_human_is_announced,
        an_occupied_city_says_so_until_it_falls,
        hotseat_through_the_real_loop,
        diplomacy_panel_lists_only_met_kingdoms,
        diplomacy_panel_acts_and_explains,
        maps_and_visions_are_bought_in_the_panel,
        diplomacy_panel_fits_every_window,
        diplomacy_panel_blocks_the_map,
        attacking_a_peaceful_kingdom_asks_first,
        offers_wait_for_the_other_human,
        tooltips_tell_the_relation,
        zones_follow_the_relations,
        fog_hides_the_names_of_unmet_kingdoms,
        right_click_never_declares_war,
        journal_keeps_losses_and_centers_the_map,
    )
}

if __name__ == "__main__":
    failed = False
    for name in sys.argv[1:] or SCENARIOS:
        try:
            SCENARIOS[name]()
        except Exception:
            failed = True
            print("ÉCHEC", name)
            traceback.print_exc(file=sys.stdout)
        else:
            print("OK", name)
    sys.exit(failed)
