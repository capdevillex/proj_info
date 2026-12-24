"""Scénarios de l'écran des personnages, joués avec le vrai pygame (voir ui_scenarios.py).

Usage manuel, depuis la racine : python test/ui/character_scenarios.py [scenario]
Avec CAPTURES=dossier dans l'environnement, les écrans traversés y sont enregistrés.
"""
import math
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ui_scenarios import Game, _tile_pos, pygame  # prépare pygame sans écran

from ui.frames import panel_image
from ui.palette import C_BORDER_LIT, C_GOLD, C_PANEL_BG2
from ui.ui_utils import compute_tile_size
from world.unit import UnitType

SIZES = ((1280, 720), (888, 500), (1920, 1080))


def neighbor(game, tile_id: int) -> int:
    """Tuile de terre libre la plus proche."""
    state = game.state
    center = state.map.tiles[tile_id].center
    free = [t for t in game.free_land_tiles() if t.id != tile_id]
    return min(free, key=lambda t: math.dist(t.center, center)).id


def capture(game, name: str) -> None:
    folder = os.environ.get("CAPTURES")
    if folder:
        game.ui.update((0, 0), 0.05)
        width, height = game.screen.get_size()
        game.renderer.render(game.screen, game.state, game.camera,
                             compute_tile_size(width, height, game.state.map), None, 0.016)
        game.ui.draw(game.screen, UnitType.SOLDIER, (0, 0))
        pygame.image.save(game.screen, os.path.join(folder, f"{name}_{width}x{height}.png"))


def start(size=(1280, 720)) -> Game:
    game = Game()
    game.screen = pygame.display.set_mode(size)
    game.ui.update_positions(*size)
    game.found_player_city()
    game.ui.center_on_kingdom(*size)
    game.state.player_resources[0].update(gold=600, wood=80, stone=80, iron=40, food=80)
    game.draw()
    return game


def press(game, *wanted) -> None:
    """Fait défiler jusqu'à un bouton de l'écran des personnages et clique dessus."""
    rect = game.ui.characters.panel.reveal(wanted)
    assert rect.width and rect.height, f"bouton absent : {wanted}"
    game.click(rect.center)
    game.draw()


def check_inside(game) -> None:
    panel = game.ui.characters.panel
    assert game.ui.map_area().contains(panel.rect), panel.rect
    for key, zone, view in panel._zones:
        assert zone.right <= panel.rect.width, (key, zone)


def recruit(game, post: str) -> object:
    """Recrute le premier candidat d'une affinité depuis l'écran."""
    engine = game.engine
    index = next(i for i, c in engine.characters.candidates(0) if c.affinity == post)
    game.ui.characters.panel.select(None)
    game.draw()
    press(game, "recruit" if game.ui.characters.panel.context is None else "hire", index)
    return max(engine.characters.of(0), key=lambda c: c.id)


def scenario_recruit_and_set(size) -> None:
    game = start(size)
    game.click(game.ui.character_button.rect.center)
    panel = game.ui.characters.panel
    assert panel.visible, "le bouton n'ouvre pas l'écran"
    check_inside(game)
    capture(game, "1_recrutement")

    character = recruit(game, "governor")
    assert panel.selected == character.id
    capture(game, "2_fiche")
    press(game, "preset", character.id, "cautious")
    assert character.settings["preset"] == "cautious"
    press(game, "set", character.id, "activity", "propose")
    press(game, "toggle")
    budget = character.settings["budget_gold"]
    press(game, "set", character.id, "budget_gold", budget + 5)
    assert character.settings["budget_gold"] == budget + 5
    check_inside(game)
    panel.reveal(("set", character.id, "land"))
    capture(game, "3_reglages")

    press(game, "emergency", "no_spend")
    assert game.state.roster.ordered(0, "no_spend")
    capture(game, "4_urgence")
    press(game, "emergency", None)
    assert not game.state.roster.ordered(0, "no_spend")

    press(game, "dismiss", character.id)
    assert game.ui.diplomacy.dialog.visible, "congédier demande confirmation"
    game.ui.diplomacy.dialog._confirm()
    assert not game.engine.characters.of(0)
    press(game, "close")
    assert not panel.visible


def scenario_appoint(size) -> None:
    game = start(size)
    city = game.state.get_cities_by_owner(0)[0]
    game.ui.open_city_panel(city)
    game.draw()
    capture(game, "5_panneau_ville")
    game.click(game.ui.city_panel.governor_rect().center)
    panel = game.ui.characters.panel
    assert panel.visible and panel.context == ("city", city.id)
    capture(game, "6_nommer_gouverneur")
    governor = recruit(game, "governor")
    assert governor.city == city.id, "recruter et nommer d'un clic"
    press(game, "close")

    for _ in range(3):
        tile = neighbor(game, city.center_tile_id)
        game.engine.spawn_unit(UnitType.SOLDIER, tile, 0)
    soldiers = [u for u in game.state.units if u.owner == 0 and u.unit_type is UnitType.SOLDIER]
    game.ui.marches.selector.deselect_unit()
    game.ui.marches.selector.group = list(soldiers[:3])
    game.ui.update((0, 0), 0.05)
    game.draw()
    capture(game, "7_selection")
    button = game.ui.marches.leader_button.rect
    game.click(button.center)
    assert panel.visible and panel.context[0] == "group"
    leader = recruit(game, "general")
    assert leader.units, "le groupe est confié au général"
    press(game, "close")
    game.draw()
    capture(game, "8_carte")

    game.engine.end_turn()
    game.ui.notify_round()
    game.ui.characters.open(selected=leader.id)
    game.draw()
    check_inside(game)
    capture(game, "9_apres_un_tour")
    press(game, "mission", leader.id, "patrol")
    press(game, "target", leader.id)
    assert game.ui.characters.designating == leader.id and not panel.visible
    capture(game, "10_designation")
    for tile_id in (city.center_tile_id, neighbor(game, city.center_tile_id)):
        game.ui.characters.click_map(game.state.map.tiles[tile_id])
    assert len(leader.patrol) == 2
    assert game.ui.close_panel(), "Échap termine la désignation"
    assert panel.visible and game.ui.characters.designating is None

    game.ui.characters.reset()
    game.ui.marches.selector.deselect_unit()
    led = [u for u in soldiers if u.id in leader.units]
    game.ui.marches.selector.group = led[1:]
    game.ui.update((0, 0), 0.05)
    game.click(game.ui.marches.leader_button.rect.center)
    assert all(game.engine.characters.roster.of_unit(u.id) is None for u in led[1:])

    # Une unité menée, choisie seule, se reprend aussi ; une unité libre n'ouvre pas de panneau
    game.ui.marches.selector.deselect_unit()
    game.ui.marches.selector.select_unit(led[0], game.state)
    game.ui.update((0, 0), 0.05)
    assert game.ui.marches.rect.width, "le panneau d'une unité menée"
    game.click(game.ui.marches.leader_button.rect.center)
    assert game.engine.characters.roster.of_unit(led[0].id) is None
    game.ui.update((0, 0), 0.05)
    assert not game.ui.marches.rect.width


def scenario_panel_leaves_the_others_clean(size) -> None:
    """L'image de fond, commune aux panneaux de même taille, reste vierge."""
    game = start(size)
    game.ui.characters.open()
    game.draw()
    panel = game.ui.characters.panel
    blank = panel_image(panel.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD)
    inside = blank.subsurface(blank.get_rect().inflate(-20, -20))
    before = pygame.image.tobytes(inside, "RGB")
    panel_image.cache_clear()
    blank = panel_image(panel.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD)
    inside = blank.subsurface(blank.get_rect().inflate(-20, -20))
    assert pygame.image.tobytes(inside, "RGB") == before


def hover_tooltip(game, tile) -> list:
    """Laisse la souris sur une tuile, dessine l'infobulle et rend les lignes des personnages."""
    ui = game.ui
    # La tuile au milieu de l'écran, à l'écart de la minicarte et des boutons
    width, height = game.screen.get_size()
    size = compute_tile_size(width, height, game.state.map)
    ui.camera.center_on(tile.center[0] * size, tile.center[1] * size, width, height, ui.camera.zoom)
    pos = _tile_pos(ui, tile)
    ui.hovered_tile = tile
    game.hover(pos)
    assert ui.tooltip.visible, "pas d'infobulle sur la tuile survolée"
    ui.draw(game.screen, UnitType.SOLDIER, pos)
    return [text for section in ui._tooltip_sections(pos) if section.title == "Personnages"
            for text, _ in section.lines]


def scenario_tooltip(size) -> None:
    """Le survol d'une tuile nomme qui mène les unités qui s'y trouvent, une fois chacun."""
    game = start(size)
    engine, state = game.engine, game.state
    city = state.get_cities_by_owner(0)[0]
    units = [engine.spawn_unit(UnitType.SOLDIER, neighbor(game, city.center_tile_id), 0)
             for _ in range(4)]
    first, second = (engine.characters.recruit(0, index)
                     for index, _ in engine.characters.candidates(0)[:2])
    assert engine.characters.appoint_group(first.id, units[:2], 0)
    assert engine.characters.appoint_group(second.id, units[2:3], 0)

    tiles = [state.map.tiles[unit.tile_id] for unit in units]
    assert hover_tooltip(game, tiles[0]) == [f"Mené par {first.name}"]
    assert hover_tooltip(game, tiles[2]) == [f"Mené par {second.name}"]
    assert hover_tooltip(game, tiles[3]) == [], "une unité sans chef"

    # Les règles ne laissent qu'une unité par tuile : on les empile de force, le chef le plus
    # récent d'abord, pour vérifier qu'aucun nom ne se répète et que l'ordre reste le même
    stack = tiles[3]
    for unit in (units[2], units[0], units[1]):
        state.map.tiles[unit.tile_id].remove_unit(unit)
        stack.add_unit(unit)
    assert hover_tooltip(game, stack) == [f"Mené par {first.name}", f"Mené par {second.name}"]


SCENARIOS = {
    f"{function.__name__[len('scenario_'):]}_{size[0]}": (function, size)
    for function in (scenario_recruit_and_set, scenario_appoint,
                     scenario_panel_leaves_the_others_clean, scenario_tooltip)
    for size in SIZES
}


if __name__ == "__main__":
    failed = 0
    for name in sys.argv[1:] or SCENARIOS:
        function, size = SCENARIOS[name]
        try:
            function(size)
            print(f"OK    {name}")
        except Exception:
            failed += 1
            print(f"ECHEC {name}")
            traceback.print_exc()
    sys.exit(1 if failed else 0)
