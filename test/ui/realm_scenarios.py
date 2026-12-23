"""Scénarios d'interface de la gestion du royaume : file de recherches, révoltes, bilan.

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
from core.history import CAPTURE, ELIMINATION, METRICS, WAR, Curve, Moment
from core.systems.events import visible_events
from core.systems.research import Research
from core.systems.unrest import appease_cost
from ui import main
from ui.end_screen import EndScreen
from ui.fonts import text_width
from ui.research_panel import CardAction
from ui.scale import SCALES, logical_size
from ui.stats_screen import build_series, moment_text
from world.kingdom import Kingdom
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
            fixed = [b.rect for b in (ui.diplomacy_button, ui.victory_button, ui.help_button,
                                      ui.quit_button, ui.next_turn_button)]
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


def _finished_game(turns=300, city_states=6):
    """Partie finie à huit royaumes, dont un éliminé, avec ses courbes."""
    game = Game()
    state = game.state
    for kid in range(len(state.kingdoms), 8):
        state.add_kingdom(Kingdom(kid, f"Royaume de Valombre {kid}", (30 * kid, 40, 90), is_ai=True))
    for kid in range(8, 8 + city_states):
        state.add_kingdom(Kingdom(kid, f"Cité {kid}", (90, 90, 90), is_ai=True, is_city_state=True))
    for kingdom in state.kingdoms:
        kid = kingdom.kingdom_id
        state.history.curves[kid] = Curve(
            1, {name: [(t * (kid + 2)) // 9 for t in range(turns)] for name in METRICS})
    state.history.moments = [Moment(t, WAR, t % 7, 7) for t in range(2, turns, 3)] + [
        Moment(turns // 2, CAPTURE, 1, 5, "Auffrac"), Moment(turns // 2, ELIMINATION, 5)]
    state.history.gone = {5}
    state.turn = turns
    state.winner, state.victory_type, state.victory_turn = 1, "wealth", turns
    return game


def stats_wait_for_the_end():
    """Avant la fin, ni la touche, ni un bouton, ni l'ouverture directe ne montrent les courbes."""
    game = Game()
    ui = game.ui
    ui.open_stats()
    ui.stats_screen.open(game.state)
    ui.update_positions(*SCREEN_SIZE)
    assert not ui.stats_screen.visible and not ui.stats_available
    assert not ui.is_mouse_over_ui(ui.stats_button.rect.center)
    assert game.click(ui.stats_button.rect.center) != "stats"


def stats_open_from_the_end_screen_and_after():
    """B, onglets, fermeture, Continuer, puis le bouton du HUD ; les courbes se prolongent."""
    game = _finished_game()
    game.found_player_city()
    holder, seen = [], {}

    def frames():
        ui = holder[0]
        stats = ui.stats_screen
        yield from [[]] * 60  # le délai pendant lequel l'écran de fin ignore les entrées
        yield _key(pygame.K_b)
        yield []
        seen["ouvert"] = stats.visible
        yield _mouse_event(ui, 1, stats.zones()["land"].center)
        yield _mouse_event(ui, 1, stats.zones()["city_states"].center)
        yield _key(pygame.K_SPACE)  # ne finit pas le tour
        yield _key(pygame.K_RETURN)  # ferme le bilan, pas l'écran de fin
        yield []
        seen["réglages"] = stats.metric, stats.with_city_states, stats.visible
        seen["en attente"] = game.engine.game_over_pending, game.state.turn
        yield _key(pygame.K_RETURN)
        yield []
        yield _mouse_event(ui, 1, ui.stats_button.rect.center)
        yield []
        seen["après"] = stats.visible, game.engine.game_over_pending
        yield _mouse_event(ui, 1, stats.zones()["close"].center)
        yield []
        seen["fermé"] = stats.visible

    _play([game], frames(), lambda ui: holder or holder.append(ui))
    assert seen == {
        "ouvert": True, "réglages": ("land", True, False), "en attente": (True, 300),
        "après": (True, False), "fermé": False,
    }, seen
    game.engine.end_turn()
    assert game.state.history.curves[0].last_turn == 301


def stats_say_what_happened():
    """Un éliminé s'arrête à sa chute, les traits diffèrent, les moments sont en phrases."""
    game = _finished_game()
    state = game.state
    series = build_series(state)
    assert len(series) == 8 and len({s.pattern for s in series}) == 8
    assert max(series[5].points) == 150 and max(series[0].points) == 300
    assert [s.name for s in build_series(state, True)][8:] == ["Cités-états (moy.)"]
    assert "prend Auffrac à" in moment_text(state, state.history.moments[-2])
    state.history.curves.clear()  # vieille sauvegarde d'une partie déjà finie
    game.ui.open_stats()
    game.ui.stats_screen.draw(game.screen, state, (600, 300))


def stats_fit_every_window():
    """Tracé, onglets, tableau et bouton de fin tiennent partout, à huit royaumes et 300 tours."""
    game = _finished_game()
    ui, state = game.ui, game.state
    end = EndScreen(ui.stats_screen)
    for size in WINDOWS:
        screen = pygame.Surface(size)
        ui.update_positions(*size)
        end.draw(screen, state, (0, 0))
        assert screen.get_rect().contains(end.stats_button.rect)
        assert not end.stats_button.rect.colliderect(end.continue_button.rect)
        assert ui.stats_button.rect.colliderect(ui.diplomacy_button.rect) is False
        for shown in (False, True):
            ui.open_stats()
            stats = ui.stats_screen
            stats.with_city_states = shown
            for metric in METRICS:
                stats.metric = metric
                stats.draw(screen, state, (0, 0))
                stats.draw(screen, state, stats.plot.center)
                assert all(stats.plot.collidepoint(p) for s in stats._series
                           for p in stats.curve_points(s)), (size, metric)
            boxes = list(stats.zones().values())
            assert screen.get_rect().contains(stats.rect) and stats.plot.height >= 100, size
            assert all(stats.rect.contains(box) for box in boxes)
            assert all(box.collidelist(boxes[:i]) == -1 for i, box in enumerate(boxes))
            assert text_width("Technologies") <= stats.zones()["techs"].width - 6
            assert stats.plot.bottom + 18 <= stats._row_rect(-1).top
            stats.close()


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
        stats_wait_for_the_end,
        stats_open_from_the_end_screen_and_after,
        stats_say_what_happened,
        stats_fit_every_window,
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
