"""Scénarios de la minicarte, dans la vraie boucle de jeu.

Lancés par test_minimap_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/minimap_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement, dont un dossier temporaire de sauvegardes
from ui_scenarios import SCREEN_SIZE, Game, _hotseat_game, _key, _mouse_event, _play
from guide_scenarios import SIZES, _window
from pause_scenarios import Table

import pygame

from core.systems.victory import ELIMINATION
from core.tutorial import stage
from ui.animation import read_enabled
from ui.camera import screen_to_world
from ui.minimap import _UNKNOWN_COLOR
from ui.scale import SCALES, logical_size, preference_path
from ui.ui_utils import compute_tile_size
from ui.view_mode import ViewMode, is_tile_known
from world.biome import Biome
from world.unit import UnitType


def _picture(game):
    """Image de la minicarte après un rendu complet."""
    game.renderer.clear_cache()
    game.draw()
    return game.ui.minimap._image


def _bytes(image):
    return pygame.image.tobytes(image, "RGB")


def _down(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)


def _up(pos):
    return pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos)


def _click(pos):
    return [_down(pos), _up(pos)]


def _move(pos):
    return pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=(0, 0), buttons=(1, 0, 0))


def _center(ui):
    """Point de la carte au centre de la vue, en cellules."""
    camera = ui.camera
    size = compute_tile_size(ui.screen_width, ui.screen_height, ui.game_engine.state.map)
    return tuple(v / size for v in screen_to_world(
        *ui.map_area().center, camera.x, camera.y, camera.zoom))


def _place(ui, cell):
    """Point de la minicarte qui désigne une cellule de la carte."""
    area, world = ui.minimap.area, ui.game_engine.state.map
    return (round(area.x + cell[0] / world.width * area.width),
            round(area.y + cell[1] / world.height * area.height))


def unknown_lands_stay_unknown():
    """Rien de ce qui change en terra incognita ne se lit, pas même au bord de l'exploré."""
    game = _hotseat_game()
    state, ui = game.state, game.ui
    ui.set_view_mode(ViewMode.PLAYER)
    before = _bytes(_picture(game))
    unknown = [t for t in state.map.tiles.values() if not is_tile_known(state, t.id)]
    assert unknown
    foreign = [city for city in state.cities if city.owner != 0]
    assert not any(is_tile_known(state, city.center_tile_id) for city in foreign)
    image = ui.minimap._image
    for tile in unknown:
        x, y = (int(v / side * length) for v, side, length in zip(
            tile.center, (state.map.width, state.map.height), image.get_size()))
        assert image.get_at((x, y))[:3] == _UNKNOWN_COLOR, tile.id
    # Biomes retournés, ville agrandie puis conquise : l'image reste la même
    for tile in unknown:
        tile.biome = Biome.PLAIN if tile.is_water() else Biome.WATER
    foreign[0].tile_ids |= {t.id for t in unknown[:20]}
    foreign[0].owner = 2
    assert _bytes(_picture(game)) == before


def discoveries_and_fog_are_shown():
    """Une terre découverte apparaît, plus claire en vue qu'une fois reperdue de vue."""
    game = _hotseat_game()
    state, ui = game.state, game.ui
    ui.set_view_mode(ViewMode.PLAYER)
    before = _bytes(_picture(game))
    city = next(city for city in state.cities if city.owner == 1)
    x, y = (int(v / side * length) for v, side, length in zip(
        state.map.tiles[city.center_tile_id].center, (state.map.width, state.map.height),
        ui.minimap.area.size))
    state.discovered |= city.get_visibility_mask(state.map)
    bought = _picture(game)  # découverte sans avoir été vue : le terrain seulement
    assert bought.get_at((x, y))[:3] != tuple(state.get_kingdom(1).color)
    game.engine.remember(state.current_player, city.get_visibility_mask(state.map))
    hidden = _picture(game).copy()
    assert _bytes(hidden) != before
    assert hidden.get_at((x, y))[:3] == tuple(state.get_kingdom(1).color)
    state.visibility |= city.get_visibility_mask(state.map)
    seen = _picture(game)
    around = [(x + dx, y + dy) for dx in range(-6, 7) for dy in range(-6, 7)
              if seen.get_rect().collidepoint(x + dx, y + dy)]
    assert sum(sum(seen.get_at(p)[:3]) for p in around) > sum(
        sum(hidden.get_at(p)[:3]) for p in around)
    ui.set_view_mode(ViewMode.ADMIN)  # le mode Admin voit tout, comme sur la carte
    image = _picture(game)
    assert _UNKNOWN_COLOR not in {image.get_at((i, j))[:3] for i in range(image.get_width())
                                  for j in range(image.get_height())}


def picture_is_kept_until_something_changes():
    """L'image n'est refaite ni par la caméra, ni par le temps, ni par une action sans effet."""
    game = Game()
    ui, built = game.ui, []
    build = ui.minimap._build
    ui.minimap._build = lambda *args: built.append(1) or build(*args)
    _picture(game)
    for i in range(5):
        game.camera.center_on(20 * i, 10 * i, *SCREEN_SIZE, 2 + i)
        game.renderer.clear_cache()
        game.draw()
    assert len(built) == 1
    game.found_player_city()
    _picture(game)
    assert len(built) == 2


def click_and_drag_move_only_the_camera():
    """Presser amène la vue, glisser la promène ; la partie, elle, ne reçoit rien."""
    game = Game()
    state, table = game.state, Table()
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 0)
    places = {unit.id: unit.tile_id for unit in state.units}

    def near(cell):
        return all(abs(a - b) <= 1.5 for a, b in zip(_center(table.ui), cell))

    def frames():
        yield from table.wait()
        ui = table.ui
        ui.marches.select([soldier])
        assert ui.camera.zoom == 1
        yield [_down(_place(ui, (50, 35)))]  # presque toute la carte se voyait : il zoome aussi
        yield []
        assert ui.camera.zoom == 3 and near((50, 35)), _center(ui)
        yield [_up(_place(ui, (50, 35)))]
        yield from table.wait()
        ui.camera.zoom = 6
        yield [_down(_place(ui, (30, 30)))]
        yield [_move(_place(ui, (45, 25)))]
        yield []
        assert near((45, 25)) and ui.camera.zoom == 6 and ui.map_mouse.active
        assert ui.map_mouse.box is None and ui.hovered_tile is None
        yield [_move((ui.minimap.rect.right + 400, ui.minimap.rect.centery))]  # curseur sorti
        yield []
        assert _center(ui)[0] > 45
        yield [_move(ui.next_turn_button.rect.center)]
        yield [_up(ui.next_turn_button.rect.center)]  # relâché sur un bouton : il ne sert pas
        yield from table.wait()
        assert not ui.map_mouse.active and not ui.camera.held
        yield [_down(_place(ui, (30, 30)))]
        yield _key(pygame.K_ESCAPE)  # abandonne le geste, et rien d'autre
        yield [_move(_place(ui, (50, 35)))]
        yield []
        assert near((30, 30)) and not table.pause.active
        yield [_up(_place(ui, (50, 35)))]
        yield _mouse_event(ui, 3, _place(ui, (20, 20)))  # clic droit : aucun menu
        yield from table.wait()
        assert ui.menu_rect() is None and near((30, 30))
        assert ui.marches.selector.chosen == [soldier]

    table.play(frames(), [game])
    assert {unit.id: unit.tile_id for unit in state.units} == places
    assert state.turn == 0 and not state.orders


def handing_over_shows_the_discoveries_of_the_next_player():
    """Au passage de main, rien ne reste de ce que savait le joueur précédent."""
    game = _hotseat_game()
    table, state, images = Table(), game.state, {}

    def frames():
        ui = table.ui
        for _ in range(3):
            assert ui.handoff.visible
            zoom = ui.camera.zoom
            yield _click(ui.minimap.rect.center)  # caché : le clic ne le touche pas
            assert ui.camera.zoom == zoom and not ui.map_mouse.active
            if ui.handoff.visible:
                yield _key(pygame.K_RETURN)
            yield from table.wait(3)
            assert not ui.handoff.visible
            player = state.current_player
            image = ui.minimap._image
            images.setdefault(player, []).append(_bytes(image))
            for city in state.cities:
                x, y = (int(v / side * length) for v, side, length in zip(
                    state.map.tiles[city.center_tile_id].center,
                    (state.map.width, state.map.height), image.get_size()))
                shown = image.get_at((x, y))[:3] == tuple(state.get_kingdom(city.owner).color)
                assert shown == is_tile_known(state, city.center_tile_id), (player, city.name)
            yield from table.end_turn()

    def start():
        yield from table.wait()
        yield from frames()

    table.play(start(), [game])
    assert set(images) == {0, 1} and images[0][0] != images[1][0]


def key_and_settings_hide_it_and_are_remembered():
    """N ou les paramètres la masquent ; masquée, elle rend sa place à la carte."""
    seen, path = [], preference_path("minimap")
    watch = lambda ui: seen.append(ui.minimap.visible)
    ui = _play([Game()], [[], _key(pygame.K_n), []], watch)
    assert any(seen) and not seen[-1] and not read_enabled(path)
    assert not ui.is_mouse_over_ui(ui.minimap.rect.center)
    assert not ui.minimap.reacts_at(ui.minimap.rect.center)
    table = Table()

    def frames():
        yield from table.wait()
        assert not table.ui.minimap.visible  # la partie suivante s'en souvient
        yield from table.press(pygame.K_ESCAPE)
        yield from table.choose("settings")
        option = table.pause.settings.option_rect("minimap", True)
        yield from table.click(option)
        yield from table.press(pygame.K_ESCAPE, pygame.K_ESCAPE)
        assert table.ui.minimap.visible

    table.play(frames())
    assert read_enabled(path)


def it_fits_every_window():
    """Dans toutes les fenêtres et à toutes les échelles, elle ne touche aucune commande."""
    game = Game()
    ui = game.ui
    sizes = {*SIZES, *(logical_size(window, scale) for scale in SCALES for window in (
        (888, 500), (1000, 500), (888, 900), (1366, 768), (1920, 1080), (2560, 1080),
        (3840, 2160)))}
    for victory in (None, ELIMINATION):  # une fois la partie finie, un bouton de plus
        game.state.victory_type = victory
        for size in sorted(sizes):
            ui.update_positions(*size)
            rect = ui.minimap.rect
            assert rect.width and ui.map_area().contains(rect), size
            others = [ui.next_turn_button.rect, ui.quit_button.rect, ui.help_button.rect,
                      ui.diplomacy_button.rect, ui.stats_button.rect, ui.unrest_button.rect,
                      ui._turn_indicator_rect()]
            assert rect.collidelist(others) == -1, size
            area, world = ui.minimap.area, game.state.map
            assert abs(area.width / area.height - world.width / world.height) < 0.03
            for zoom in (1, 4, 25):
                ui.camera.zoom = zoom
                ui.camera.x = ui.camera.y = 0
                assert area.contains(ui.minimap.view_rect())


def it_leaves_the_place_to_what_covers_it():
    """Panneaux, menu contextuel, confirmations et écran de fin passent avant elle."""
    game = Game()
    game.found_player_city()
    ui, state = game.ui, game.state
    ui.update_positions(888, 500)
    pos = ui.minimap.rect.center
    assert ui.minimap.reacts_at(pos) and ui.is_mouse_over_ui(pos)
    for toggle in (ui.toggle_research_panel, ui.toggle_diplomacy_panel, ui.toggle_help_panel,
                   ui.toggle_inventory_panel):
        toggle()
        game.ui.draw(pygame.Surface((888, 500)), UnitType.SOLDIER, (0, 0))
        assert ui.is_covered(ui.minimap.rect) != ui.minimap.visible
        assert not (ui.is_covered(ui.minimap.rect) and ui.minimap.reacts_at(pos))
        toggle()
    assert ui.minimap.reacts_at(pos)
    ui.open_construction_menu(state.map.tiles[state.cities[0].center_tile_id])
    ui.menu_rect = lambda: pygame.Rect(pos, (10, 10))
    assert not ui.minimap.reacts_at(pos)
    del ui.menu_rect
    ui.close_construction_menu()
    for name in ("sound_rect", "end_cover"):
        setattr(ui, name, pygame.Rect(0, 0, 888, 500))
        assert not ui.minimap.reacts_at(pos)
        setattr(ui, name, None)
    assert ui.minimap.reacts_at(pos)


def pause_and_end_screen():
    """Le menu pause et l'écran de fin l'arrêtent ; en regardant la carte finie, elle sert."""
    game = Game()
    table = Table()

    def frames():
        yield from table.wait()
        ui = table.ui
        yield from table.press(pygame.K_ESCAPE)
        assert table.pause.active
        yield _click(ui.minimap.rect.topleft)
        assert ui.camera.zoom == 1
        yield from table.press(pygame.K_ESCAPE)
        assert not table.pause.active
        game.state.victory_type, game.state.winner = ELIMINATION, None
        yield from table.wait(70)
        yield _click(ui.minimap.rect.center)
        yield from table.wait()
        assert ui.end_cover is not None and ui.camera.zoom == 1
        yield from table.press(pygame.K_ESCAPE)
        assert ui.map_viewing
        yield _click(ui.minimap.rect.center)
        yield from table.wait()
        assert ui.camera.zoom == 3 and ui.map_viewing

    table.play(frames(), [game])


def tutorial_lesson_keeps_the_priority():
    """La leçon évite la minicarte si elle le peut ; sinon c'est la minicarte qui s'efface."""
    engine = stage.create_game()
    game = Game()
    ui = game.ui
    ui.game_engine, game.state = engine, engine.state
    for size in SIZES:
        ui.update_positions(*size)
        ui.center_on_kingdom(*size)
        ui.tutorial.start()
        ui.update((0, 0), 0.02)
        assert not ui.tutorial.compact and ui.minimap.visible, size
        guide, lesson = ui.tutorial, ui.tutorial.rect.copy()
        assert not lesson.colliderect(ui.minimap.rect)
        obstacles, places = guide._obstacles, guide._places
        guide._obstacles = lambda: []
        guide._places = lambda area, height: [("midright", ui.minimap.rect.copy())]
        guide._layout()
        assert not guide.compact and not ui.minimap.visible
        assert not ui.minimap.reacts_at(ui.minimap.rect.center)
        guide._obstacles, guide._places = obstacles, places


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        unknown_lands_stay_unknown,
        discoveries_and_fog_are_shown,
        picture_is_kept_until_something_changes,
        click_and_drag_move_only_the_camera,
        handing_over_shows_the_discoveries_of_the_next_player,
        key_and_settings_hide_it_and_are_remembered,
        it_fits_every_window,
        it_leaves_the_place_to_what_covers_it,
        pause_and_end_screen,
        tutorial_lesson_keeps_the_priority,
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
