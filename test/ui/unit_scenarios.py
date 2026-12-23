"""Scénarios des ordres donnés aux unités et des routes maritimes, joués avec le vrai pygame.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/unit_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import Game, _animate, _key, _mouse_event, _play, _tile_pos, _two_shores

import pygame

from core.systems.sea_routes import cut_routes, sea_routes
from ui.scale import logical_size
from ui.sea_lanes import known_routes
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



def _blockaded_strait(game):
    """Deux ports du joueur que des navires ennemis coupent l'un de l'autre."""
    state = game.state
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    west, east, _ = _two_shores(game)
    for tile in (west, east):
        tile.constructions.append(Port(tile))
    boats = []
    while routes := sea_routes(state):  # un navire par détour possible
        water = routes[0].water
        boats.append(game.engine.spawn_unit(UnitType.BOAT, water[len(water) // 2], 1))
    return west, east, boats


def blockades_are_drawn_and_explained():
    """Tracé en points et croix, infobulles du port, de l'eau et du navire, puis annonces."""
    game = Game()
    state, ui, world = game.state, game.ui, game.renderer.world
    state.use_ti = state.use_fow = False
    west, east, boats = _blockaded_strait(game)
    [route] = cut_routes(state)
    world.update(state)
    assert world._cut_lanes and not world._sea_lanes
    sea = world._terrain.water_pixels().T
    alpha = pygame.surfarray.array_alpha(world._road_layer)
    assert alpha[sea].any() and not alpha[~sea].any()
    cut_image = pygame.image.tobytes(world._road_layer, "RGBA")

    def tooltip(tile):
        ui.hovered_tile = tile
        return _texts(ui._tooltip_sections((0, 0)))

    assert "Liaison coupée : vers Large" in tooltip(west) and "navire de Barbares" in tooltip(west)
    sea_tile = state.map.tiles[route.water[0]]
    assert "Liaison coupée : Rive – Large" in tooltip(sea_tile)
    assert "Bloque Rive – Large" in _texts([unit_section(state, route.blockers[0])])
    for boat in boats:
        game.engine.remove_unit(boat)
    texts = [text for text, _ in game.engine.diplomacy.pop_news(0)]
    assert [text for text in texts if "locus" in text] == [
        "Blocus : liaison Rive – Large coupée par un navire de Barbares", "Blocus levé : liaison Rive – Large rétablie"
    ], texts
    world.update(state)
    assert world._sea_lanes and not world._cut_lanes
    assert pygame.image.tobytes(world._road_layer, "RGBA") != cut_image
    assert "Route maritime vers Large" in tooltip(west)


def the_fullest_tooltip_fits_every_window():
    """Ville portuaire bloquée, gardée par un blessé : l'infobulle passe en deux colonnes."""
    game = Game()
    state, ui = game.state, game.ui
    state.use_ti = state.use_fow = False
    west, _, _ = _blockaded_strait(game)
    guard = game.engine.spawn_unit(UnitType.SOLDIER, west.id, 0)
    guard.hp, guard.has_moved, guard.has_attacked, guard.has_fought = 20, True, True, True
    ui.hovered_tile = west
    for size in SIZES:
        screen = pygame.Surface(size)
        ui.update_positions(*size)
        ui.tooltip.update(("tile", west.id), 1)
        ui.tooltip.update(("tile", west.id), 1)
        ui.draw(screen, UnitType.SOLDIER, (300, 200))
        width, height = ui.tooltip._surface.get_size()
        assert width <= size[0] and height <= size[1], (size, width, height)


def hidden_blockades_do_not_betray_the_ship():
    """Le navire caché n'est ni nommé, ni montré : la carte est la même où qu'il soit."""
    game = Game()
    state, ui, world = game.state, game.ui, game.renderer.world
    _, _, boats = _blockaded_strait(game)
    state.use_ti, state.use_fow = False, True
    state.visibility = 0
    [route] = cut_routes(state)
    ui.hovered_tile = state.map.tiles[route.ports[0]]
    text = _texts(ui._tooltip_sections((0, 0)))
    assert "navire hors de vue" in text and "Barbares" not in text, text
    [lane] = [route for route, cut in known_routes(state) if cut]
    assert not lane.blockers and lane.water == route.water  # ni détour, ni bloqueur révélé
    state.current_player = 1
    state.cities[-1].owner = state.cities[-2].owner = 2
    assert not known_routes(state)  # des ports jamais vus ne se devinent pas
    game.engine.remember(1, sum(1 << port for port in route.ports))
    [(_, cut)] = known_routes(state)
    assert not cut  # le royaume 1 ne voit rien : cette liaison lui semble ouverte


def _three_soldiers(game):
    """Trois soldats du joueur, qui connaît la phalange : celui du milieu touche les deux autres."""
    game.state.get_kingdom(0).researched |= {"forge", "phalange"}
    tiles = game.state.map.tiles
    free = {t.id for t in game.free_land_tiles()}
    middle = next(t for t in sorted(free) if len(tiles[t].neighbors & free) >= 2)
    places = [middle, *sorted(tiles[middle].neighbors & free)[:2]]
    return [game.engine.spawn_unit(UnitType.SOLDIER, tile, 0) for tile in places]


def right_click_forms_a_phalanx():
    """Dans la vraie boucle : le menu, la demande, puis la phalange, sélectionnée."""
    game = Game()
    game.found_player_city()
    trio = _three_soldiers(game)
    managers = []

    def click_entry():
        rect = managers[0].menu_entry_rect(lambda action, _: action == "phalanx")
        return _mouse_event(managers[0], 1, rect.center)

    def click_soldier():
        tile = game.state.map.tiles[trio[0].tile_id]
        return _mouse_event(managers[0], 3, _tile_pos(managers[0], tile))

    _play([game], [click_soldier, [], click_entry, [], _key(pygame.K_RETURN), [], []],
          lambda ui: managers.__setitem__(slice(None), [ui]))
    phalanx, = [u for u in game.state.units if u.unit_type is UnitType.PHALANX]
    assert phalanx.tile_id == trio[0].tile_id and not set(trio) & set(game.state.units)
    assert managers[0].selected_unit is phalanx
    assert any("Phalange formée" in text for text, _ in managers[0].notifications.messages)


def phalanx_entry_says_why_not():
    """L'entrée reste visible quand elle est refusée ; son infobulle donne la raison."""
    game = Game()
    ui = game.ui
    city = game.found_player_city()
    trio = _three_soldiers(game)
    kingdom = game.state.get_kingdom(0)

    def tooltip():
        ui.open_construction_menu(game.state.map.tiles[trio[0].tile_id])
        rect = ui.menu_entry_rect(lambda action, _: action == "phalanx")
        return rect, _texts(ui._tooltip_sections(rect.center))

    text = tooltip()[1]
    for part in ("300/300", "Entretien : 3 or", "Un seul coup", "ne se sépare plus"):
        assert part in text, text
    kingdom.researched.remove("phalange")
    rect, text = tooltip()
    assert "Il faut la technologie Phalange" in text
    assert game.click(rect.center) is None and not ui.diplomacy.dialog.visible
    kingdom.researched.add("phalange")
    trio[1].has_moved = True
    assert "a déjà agi" in tooltip()[1]
    trio[1].has_moved = False
    city.center_tile_id = trio[1].tile_id
    assert f"{city.name} restera sans garnison" in tooltip()[1]
    archer = game.engine.spawn_unit(UnitType.ARCHER, game.free_land_tiles()[0].id, 0)
    ui.open_construction_menu(game.state.map.tiles[archer.tile_id])
    assert ui.menu_entry_rect(lambda action, _: action == "phalanx") is None


def three_chosen_soldiers_have_a_button():
    """Le panneau de sélection propose la phalange pour trois soldats, dans toutes les fenêtres."""
    game = Game()
    ui, marches = game.ui, game.ui.marches
    game.found_player_city()
    trio = _three_soldiers(game)
    archer = game.engine.spawn_unit(UnitType.ARCHER, game.free_land_tiles()[0].id, 0)
    for size in SIZES:
        ui.update_positions(*size)
        marches.select(trio)
        ui.update((0, 0), 0.02)
        button = marches.phalanx_button
        assert marches.rect.contains(button.rect) and not button.muted, size
        assert ui._tooltip_key(button.rect.center) == ("phalanx",)
        ui.draw(pygame.Surface(size), UnitType.SOLDIER, button.rect.center)
    for others in (trio[:2], [*trio[:2], archer], [*trio, archer]):
        marches.select(others)
        ui.update((0, 0), 0.02)
        assert not marches.formation_at(button.rect.center)
    trio[2].has_attacked = True
    marches.select(trio)
    ui.update((0, 0), 0.02)
    assert button.muted and "déjà agi" in _texts(ui._tooltip_sections(button.rect.center))
    ui.formation.ask(trio)
    assert not ui.diplomacy.dialog.visible
    trio[2].has_attacked = False
    game.click(button.rect.center)
    assert ui.diplomacy.dialog.visible


def soldiers_join_the_ranks():
    """Les soldats glissent vers la phalange : aucun ne meurt, et tout finit au repos."""
    game = Game()
    trio = _three_soldiers(game)
    animator = game.renderer.animator
    animator.clear()
    phalanx = game.engine.form_phalanx(trio, 0)
    assert all(animator.actors[u].gone for u in trio) and phalanx in animator.actors
    assert not any(effect.image == "ghost" for effect in animator.effects)
    _animate(game)
    assert not animator.active and not animator._leavers


SCENARIOS = {
    f.__name__: f
    for f in (
        disbanding_asks_first,
        disbanding_says_what_it_costs,
        disbanding_a_group_fits_every_window,
        disbanded_unit_says_goodbye,
        wounded_units_are_healed,
        port_tells_boats_about_repairs,
        blockades_are_drawn_and_explained,
        the_fullest_tooltip_fits_every_window,
        hidden_blockades_do_not_betray_the_ship,
        right_click_forms_a_phalanx,
        phalanx_entry_says_why_not,
        three_chosen_soldiers_have_a_button,
        soldiers_join_the_ranks,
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
