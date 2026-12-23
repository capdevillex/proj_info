"""Scénarios d'interface de la gestion du royaume : file de recherches, révoltes.

Lancés par test_realm_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/realm_scenarios.py [nom_du_scenario]
"""
import sys
import traceback
from contextlib import contextmanager

# Prépare aussi l'environnement
from ui_scenarios import SCREEN_SIZE, Game, _card_center, _key, _mouse_event, _play

import pygame

from config import GameConfig as gc
from core.systems.events import visible_events
from core.systems.research import Research
from core.systems.unrest import appease_cost
from ui import main
from ui.research_panel import CardAction
from ui.scale import SCALES, logical_size
from world.selector import UnitSelector
from world.technology import TECH_TREE
from world.unit import UnitType

WINDOWS = sorted({logical_size(window, scale) for scale in SCALES
                  for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})


@contextmanager
def _shift():
    """La touche Maj reste enfoncée."""
    original = pygame.key.get_mods
    pygame.key.get_mods = lambda: pygame.KMOD_LSHIFT
    try:
        yield
    finally:
        pygame.key.get_mods = original


def _press(game, tech_id, action):
    """Clique un bouton de la carte d'une technologie."""
    kingdom = game.state.get_kingdom(game.state.current_player)
    game.click(game.ui.research_panel.action_rect(kingdom, tech_id, action).center)


def research_queue_with_the_mouse():
    """Verrouillée, Maj + clic, boutons des cartes : la file suit, et la carte ne reçoit rien."""
    game = Game()
    kingdom, panel = game.state.kingdoms[0], game.ui.research_panel
    game.ui.toggle_research_panel()
    game.click(_card_center(game, "monnaie"))
    assert Research.plan(kingdom) == ["outillage", "monnaie"]
    with _shift():
        game.click(_card_center(game, "forge"))
    _press(game, "agriculture", CardAction.ADD)
    assert Research.plan(kingdom) == ["outillage", "monnaie", "forge", "agriculture"]
    _press(game, "agriculture", CardAction.EARLIER)
    _press(game, "monnaie", CardAction.EARLIER)  # refusé : Outillage d'abord
    _press(game, "monnaie", CardAction.LATER)
    assert Research.plan(kingdom) == ["outillage", "agriculture", "monnaie", "forge"]
    game.click(_card_center(game, "forge"))  # clic simple : tout de suite
    assert Research.plan(kingdom) == ["forge", "outillage", "agriculture", "monnaie"]
    _press(game, "outillage", CardAction.REMOVE)
    assert Research.plan(kingdom) == ["forge", "agriculture"]
    game.click(_card_center(game, "agriculture"))
    assert Research.plan(kingdom) == ["agriculture", "forge"]
    assert panel.visible and panel.action_rect(kingdom, "forge", CardAction.ADD) is None


def research_queue_goes_on_alone():
    """La suivante part seule, elle est annoncée, et finir le tour n'avertit que file vide."""
    game = Game()
    game.found_player_city()
    kingdom, selector = game.state.kingdoms[0], UnitSelector()
    game.engine.queue_research(0, "armures")
    kingdom.research_progress = 24
    main._end_turn(game.ui, selector)
    assert kingdom.current_research == "armures" and kingdom.research_progress == 1
    [(text, _)] = game.ui.notifications.messages
    assert "Forge" in text and "Recherche suivante : Armures" in text
    main._end_turn(game.ui, selector)
    assert game.state.turn == 2  # aucune confirmation demandée
    game.engine.unqueue_research(0, "armures")
    main._end_turn(game.ui, selector)
    assert game.state.turn == 2 and "aucune recherche" in game.ui._end_turn_warning.lower()


def research_queue_fits_every_window():
    """Numéros, durées et boutons tiennent dans les cartes, file pleine et longue."""
    game = Game()
    game.found_player_city()
    kingdom, panel = game.state.kingdoms[0], game.ui.research_panel
    for tech_id in TECH_TREE:
        game.engine.queue_research(0, tech_id)
    game.ui.toggle_research_panel()
    for size in WINDOWS:
        screen = pygame.Surface(size)
        game.ui.update_positions(*size)
        for tech_id in TECH_TREE:
            card = panel.card_rect(tech_id)
            boxes = [panel.action_rect(kingdom, tech_id, action)
                     for action in (CardAction.EARLIER, CardAction.LATER, CardAction.REMOVE)]
            assert all(card.contains(box) for box in boxes), (size, tech_id)
            assert all(box.collidelist(boxes[:i]) == -1 for i, box in enumerate(boxes))
        game.ui.draw(screen, UnitType.SOLDIER, _card_center(game, "equitation"))


def research_queue_through_the_real_loop():
    """T, un clic sur une technologie lointaine, puis Espace : la file est en place."""
    game = Game()
    holder = []

    def frames():
        ui = holder[0]
        yield _key(pygame.K_t)
        yield []
        panel = ui.research_panel
        yield _mouse_event(ui, 1, panel.card_rect("tactique").center)
        yield _key(pygame.K_ESCAPE)
        yield []

    _play([game], frames(), lambda ui: holder or holder.append(ui))
    kingdom = game.state.kingdoms[0]
    assert Research.plan(kingdom) == ["forge", "armures", "ecriture", "tactique"]
    assert not holder[0].research_panel.visible


def _troubled_game(kind="unrest", gold=60):
    """Partie dont l'unique ville du joueur est en révolte ou sur le point de l'être."""
    game = Game()
    city = game.found_player_city()
    city.name, city.population, city.stock["gold"] = "Auffrac-les-Congères", 9, gold
    game.engine.start_research(0, "forge")
    game.engine.last_events = [game.engine.events.trigger(game.state, kind, 0)]
    game.ui.update_positions(*SCREEN_SIZE)
    return game, city


def revolt_is_announced_and_bought_off_from_the_alert():
    """Annonce avec le prix, bouton d'alerte, panneau de la ville, puis plus rien."""
    game, city = _troubled_game()
    ui, price = game.ui, appease_cost(game.state, city)["gold"]
    ui.notify_events()
    [(text, level)] = ui.notifications.messages
    assert city.name in text and f"{price} or" in text and level == "danger"
    game.draw()
    assert ui.is_mouse_over_ui(ui.unrest_button.rect.center)
    assert game.click(ui.unrest_button.rect.center) == "city_panel"
    assert ui.city_panel.city is city
    ui.update_positions(*SCREEN_SIZE)
    game.draw()
    assert game.click(ui.city_panel.appease_rect().center) == "city_panel"
    assert city.stock["gold"] == 60 - price and not game.state.active_events
    assert ui.city_panel.visible and ui.city_panel.appease_rect() is None
    ui.city_panel.close()
    assert not ui.is_mouse_over_ui(ui.unrest_button.rect.center)
    game.draw()


def revolt_is_bought_off_from_the_menu_or_refused():
    """Le menu apaise aussi ; sans assez d'or, il dit pourquoi et ne débite rien."""
    game, city = _troubled_game("revolt", gold=3)
    ui, tile = game.ui, game.state.map.tiles[city.center_tile_id]

    def pick():
        ui.open_construction_menu(tile)
        entry = next(e for e in ui._context_all_btns if e[1] == "appease")
        game.hover(entry[0].rect.center)
        ui.draw(game.screen, UnitType.SOLDIER, entry[0].rect.center)
        return game.click(entry[0].rect.center)

    assert pick() == "city_panel"  # un texte : le clic ne traverse pas vers la carte
    assert "le trésor en a 3" in ui.notifications.messages[-1][0]
    assert city.stock["gold"] == 3 and game.state.active_events
    city.stock["gold"] = 60
    pick()
    assert city.stock["gold"] < 60 and not game.state.active_events
    ui.open_construction_menu(tile)
    assert not any(e[1] == "appease" for e in ui._context_all_btns)


def revolt_stays_private():
    """Ni l'alerte ni l'infobulle ne disent à un autre joueur qu'une ville gronde."""
    game, city = _troubled_game()
    ui, state = game.ui, game.state
    tile = state.map.tiles[city.center_tile_id]

    def texts():
        ui.hovered_tile = tile
        return " ".join(text for s in ui._tooltip_sections((640, 300)) for text, _ in s.lines)

    assert "Révolte à la fin de ce tour" in texts()
    city.owner = 1  # du point de vue de l'autre joueur, la ville est étrangère
    state.active_events[0].kingdom_id = 1
    for event in game.engine.last_events:
        assert visible_events(state, [event]) == [event]  # annoncée au joueur 0
    assert "Révolte" not in texts() and ui._troubled_city() is None
    game.draw()


def revolt_fits_every_window():
    """Bouton d'alerte et panneau allongé tiennent partout, sans rien recouvrir."""
    for kind in ("unrest", "revolt"):
        game, city = _troubled_game(kind)
        ui = game.ui
        for size in WINDOWS:
            screen = pygame.Surface(size)
            ui.update_positions(*size)
            fixed = [b.rect for b in (ui.diplomacy_button, ui.help_button, ui.quit_button,
                                      ui.next_turn_button)]
            assert screen.get_rect().contains(ui.unrest_button.rect)
            assert ui.unrest_button.rect.collidelist([*fixed, ui._turn_indicator_rect()]) == -1
            ui.city_panel.open(city)
            ui.update_positions(*size)
            panel = ui.city_panel
            area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, size[0] - gc.SIDEBAR_WIDTH, size[1] - gc.STATUS_H)
            assert area.contains(panel.rect), size
            assert not panel.appease_rect().colliderect(panel.warehouse_rect())
            ui.draw(screen, UnitType.SOLDIER, panel.appease_rect().center)
            ui.city_panel.close()


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        research_queue_with_the_mouse,
        research_queue_goes_on_alone,
        research_queue_fits_every_window,
        research_queue_through_the_real_loop,
        revolt_is_announced_and_bought_off_from_the_alert,
        revolt_is_bought_off_from_the_menu_or_refused,
        revolt_stays_private,
        revolt_fits_every_window,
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
