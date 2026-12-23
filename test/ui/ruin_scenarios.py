"""Scénarios des ruines, dans la vraie boucle de jeu.

Lancés par test_ruin_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/ruin_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement, dont un dossier temporaire de sauvegardes
from ui_scenarios import Game, _mouse_event, _play, _tile_pos

import pygame

from core.ruins import EXPLORED, INTACT, Ruin, appearance
from core.systems.movement import Movement
from tools.build_sprites import RUIN, RUIN_EMPTY, drawing
from ui.terrain import PIXELS_PER_CELL
from ui.tooltip_content import hover_sections
from ui.world_image import RUIN_SPRITES, WorldImage
from world.unit import UnitType


def _texts(state, tile):
    return [text for section in hover_sections(state, tile) for text, _ in section.lines]


def _ruin_images(game, tile):
    """Images de ruine que la carte pose sur une tuile."""
    world = WorldImage(game.renderer.get_owner_color)
    world.update(game.state)
    return [item[2] for item in world._objects if item[2].startswith("ruins/")]


def explore_with_the_mouse():
    """Le soldat envoyé d'un clic fouille la ruine : message, dessin et infobulle changent."""
    game = Game()
    city = game.found_player_city()
    state = game.state
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, city.center_tile_id, 0)
    target = min(
        t for t in Movement.get_reachable_tiles(state, soldier)
        if not state.map.tiles[t].is_water() and t not in city.tile_ids
    )
    tile = state.map.tiles[target]
    state.ruins = {target: Ruin()}
    state.discovered |= 1 << target
    assert _ruin_images(game, tile) == [RUIN_SPRITES[None]]
    assert "Ruine à explorer : entrez-y avec une unité" in _texts(state, tile)

    managers, messages = [], []

    def watch(ui):
        managers[:] = [ui]
        messages[:] = ui.notifications.messages

    def click(tile_id):
        return lambda: _mouse_event(
            managers[0], 1, _tile_pos(managers[0], state.map.tiles[tile_id]))

    _play([game], [click(city.center_tile_id), [], click(target), [], [], []], watch)
    assert soldier.tile_id == target
    assert state.ruins[target].explorer == 0 and appearance(state, target) == EXPLORED
    assert any("Ruines fouillées" in text for text, _ in messages), messages
    assert _ruin_images(game, tile) == [RUIN_SPRITES[EXPLORED]]
    assert "Ruine déjà fouillée" in _texts(state, tile)


def another_kingdom_searches_out_of_sight():
    """Fouillée loin des yeux du joueur, une ruine garde pour lui son dernier aspect."""
    game = Game()
    game.found_player_city()
    state = game.state
    state.use_fow = state.use_ti = True
    state.update_fow()
    hidden = next(
        t for t, tile in state.map.tiles.items()
        if not tile.is_water() and not tile.has_units() and not state.visibility >> t & 1
    )
    tile = state.map.tiles[hidden]
    state.ruins = {hidden: Ruin()}
    assert not _ruin_images(game, tile)  # terra incognita
    state.discovered |= 1 << hidden
    state.ruins[hidden].explorer = 1
    assert appearance(state, hidden) == INTACT
    assert _ruin_images(game, tile) == [RUIN_SPRITES[None]]
    state.visibility |= 1 << hidden
    game.engine.observe_ruins(0, state.visibility)
    assert _ruin_images(game, tile) == [RUIN_SPRITES[EXPLORED]]


def sprites_exist_and_differ():
    """Les deux dessins existent, tiennent sur une tuile et se distinguent par leur forme."""
    for name in RUIN_SPRITES.values():
        with open(f"img/sprites/{name}.png", "rb") as file:
            header = file.read(24)
        assert header[1:4] == b"PNG"
        assert int.from_bytes(header[16:20], "big") <= 2 * PIXELS_PER_CELL * 6
    shapes = [pygame.mask.from_surface(drawing(text)) for text in (RUIN, RUIN_EMPTY)]
    assert shapes[0].count() != shapes[1].count()
    assert shapes[0].get_size()[1] > shapes[1].get_size()[1]  # plus rien debout une fois fouillée


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        explore_with_the_mouse,
        another_kingdom_searches_out_of_sight,
        sprites_exist_and_differ,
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
