"""Scénarios des ordres donnés aux unités et des routes maritimes, joués avec le vrai pygame.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/unit_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import Game, _animate, _key, _mouse_event, _play, _tile_pos

import pygame

from ui.scale import logical_size
from ui.tooltip_content import unit_section
from ui.view_mode import ViewMode
from world.construction import Port
from world.kingdom import Kingdom
from world.unit import UnitType

# Plus petite fenêtre, écran courant, puis 4K agrandi trois fois
SIZES = ((888, 500), (1920, 1080), logical_size((3840, 2160), 3))


def _texts(sections) -> str:
    return "\n".join(text for s in sections for text in (s.title, *(line for line, _ in s.lines)))


def _soldier_at_home(game):
    """Ville du joueur gardée par un soldat."""
    city = game.found_player_city()
    return city, game.engine.spawn_unit(UnitType.SOLDIER, city.center_tile_id, 0)


def disbanding_asks_first():
    """Dans la vraie boucle : Suppr ou le menu ouvrent la demande ; seul Entrée renvoie l'unité."""
    game = Game()
    state = game.state
    city, soldier = _soldier_at_home(game)
    tile = state.map.tiles[city.center_tile_id]
    iron = city.stock["iron"]
    managers, seen = [], []

    def watch(ui):
        managers[:] = [ui]
        seen.append((ui.diplomacy.dialog.visible, soldier in state.units, ui.selected_unit))

    def click(button):
        return lambda: _mouse_event(managers[0], button, _tile_pos(managers[0], tile))

    def click_entry():
        rect = managers[0].menu_entry_rect(lambda action, _: action == "disband")
        return _mouse_event(managers[0], 1, rect.center)

    _play([game], [
        _key(pygame.K_DELETE), [], click(1), [], _key(pygame.K_DELETE), [], _key(pygame.K_ESCAPE),
        [], click(3), [], click_entry, [], _key(pygame.K_RETURN), [], [],
    ], watch)
    visible, present, selected = zip(*seen)
    assert not visible[1], "rien n'était sélectionné"
    assert selected[3] is soldier
    assert visible[5] and not visible[7] and present[7]
    assert visible[11] and present[11]
    assert not visible[-1] and not present[-1] and selected[-1] is None
    messages = [text for text, _ in managers[0].notifications.messages]
    assert any("démobilisé : 1 or économisé" in text for text in messages), messages
    assert city.stock["iron"] == iron + 2


def disbanding_says_what_it_costs():
    """L'infobulle et la demande donnent l'économie, le retour et la ville laissée sans garde."""
    game = Game()
    state, ui = game.state, game.ui
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    city, soldier = _soldier_at_home(game)
    tile = state.map.tiles[city.center_tile_id]
    ui.open_construction_menu(tile)
    rect = ui.menu_entry_rect(lambda action, _: action == "disband")
    text = _texts(ui._tooltip_sections(rect.center))
    for part in ("1 or de moins par tour", "2 fer", f"{city.name} restera sans garnison"):
        assert part in text, text
    near = next(n for n in sorted(tile.neighbors) if not state.map.tiles[n].is_water())
    foe = game.engine.spawn_unit(UnitType.SOLDIER, near, 1)
    assert "à son contact" in _texts(ui._tooltip_sections(rect.center))
    assert game.click(rect.center) is None and not ui.diplomacy.dialog.visible  # refusé
    assert ui._context_menu_visible
    ui.disband.ask([soldier])
    assert not ui.diplomacy.dialog.visible and "contact" in ui.notifications.messages[-1][0]
    # Une unité étrangère ne se renvoie pas, sauf en mode Admin au nom de son royaume
    ui.open_construction_menu(state.map.tiles[foe.tile_id])
    assert ui.menu_entry_rect(lambda action, _: action == "disband") is None
    ui.set_view_mode(ViewMode.ADMIN)
    ui.open_construction_menu(state.map.tiles[foe.tile_id])
    assert ui.menu_entry_rect(lambda action, _: action == "disband")


def disbanding_a_group_fits_every_window():
    """Une liste d'unités de tous types, dont certaines refusées, tient dans la demande."""
    game = Game()
    ui, engine = game.ui, game.engine
    city, soldier = _soldier_at_home(game)
    land = [t.id for t in game.free_land_tiles()]
    kinds = [UnitType.ARCHER, UnitType.CAVALRY, UnitType.ARTILLERY, UnitType.PLANE, UnitType.COLON]
    units = [soldier] + [engine.spawn_unit(kind, t, 0) for kind, t in zip(kinds * 2, land)]
    units[1].has_moved = True
    ui.disband.ask(units)
    dialog = ui.diplomacy.dialog
    for size in SIZES:
        screen = pygame.Surface(size)
        ui.update_positions(*size)
        ui.draw(screen, UnitType.SOLDIER, (0, 0))
        assert screen.get_rect().contains(dialog.rect), size
        assert dialog.rect.contains(dialog.confirm_button.rect)
        assert not dialog.confirm_button.rect.colliderect(dialog.cancel_button.rect)
    dialog.handle_event(_key(pygame.K_RETURN)[0])
    assert [u for u in game.state.units if u in units] == [units[1]]


def disbanded_unit_says_goodbye():
    """L'unité renvoyée part à pied : elle ne meurt pas, et ne laisse pas de fantôme."""
    game = Game()
    _, soldier = _soldier_at_home(game)
    animator = game.renderer.animator
    animator.clear()
    game.engine.disband_units([soldier], 0)
    assert soldier in animator.actors and animator.actors[soldier].gone
    assert not any(effect.image == "ghost" for effect in animator.effects)
    _animate(game)
    assert not animator.active


def wounded_units_are_healed():
    """L'infobulle annonce les soins ou ce qui les empêche ; le chiffre s'élève à la fin du tour."""
    game = Game()
    state, ui = game.state, game.ui
    city, soldier = _soldier_at_home(game)
    city.stock.update(food=50, gold=50)
    tile = state.map.tiles[city.center_tile_id]
    ui.hovered_tile = tile
    tooltip = lambda: _texts(ui._tooltip_sections(_tile_pos(ui, tile)))
    assert "Soins" not in tooltip()
    soldier.hp = 40
    assert "Soins : +15 PV en fin de tour" in tooltip(), tooltip()
    soldier.has_fought = True
    assert "Pas de soins : elle a combattu ce tour-ci" in tooltip()
    soldier.has_fought = False
    away = game.engine.spawn_unit(UnitType.SOLDIER, next(
        t.id for t in game.free_land_tiles() if t.id not in city.tile_ids), 0)
    away.hp = 40
    animator = game.renderer.animator
    animator.clear()
    game.engine.end_turn()
    assert (soldier.hp, away.hp) == (55, 40)
    assert [e.image for e in animator.effects if e.image.startswith("!+")] == ["!+15"]
    _animate(game)
    assert not animator.active


def port_tells_boats_about_repairs():
    """Un navire abîmé lit où se faire réparer, puis ce que le port lui rendra."""
    game = Game()
    state, ui = game.state, game.ui
    city = game.found_player_city()
    city.stock.update(food=50, gold=50)
    tiles = state.map.tiles
    coast = next(t for t in tiles.values() if not t.is_water()
                 and any(tiles[n].is_water() for n in t.neighbors))
    sea = next(tiles[n] for n in sorted(coast.neighbors) if tiles[n].is_water())
    city.tile_ids.add(coast.id)
    boat = game.engine.spawn_unit(UnitType.BOAT, sea.id, 0)
    boat.hp = 60
    section = lambda: _texts([unit_section(state, boat)])
    assert "Réparations : sur l'eau, contre un de vos ports" in section(), section()
    coast.constructions.append(Port(coast))
    assert "Réparations : +18 PV en fin de tour" in section()


SCENARIOS = {
    f.__name__: f
    for f in (
        disbanding_asks_first,
        disbanding_says_what_it_costs,
        disbanding_a_group_fits_every_window,
        disbanded_unit_says_goodbye,
        wounded_units_are_healed,
        port_tells_boats_about_repairs,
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
