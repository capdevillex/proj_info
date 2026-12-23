"""Scénarios d'interface de la fin de partie, joués par la vraie boucle de jeu.

Lancés par test_end_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/end_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import Game, _key, _mouse_event, _play

import pygame

from config import GameConfig as gc
from core.history import CAPTURE, ELIMINATION, METRICS, Curve, Moment
from core.systems.victory import DOMINATION, TECHNOLOGY, WEALTH
from ui import main
from ui.end_screen import VICTORY_LABELS, EndScreen, can_continue, end_summary, standings
from ui.fonts import TEXT, text_width
from ui.scale import SCALES, logical_size
from world.kingdom import Kingdom

_WAIT = 60  # images, plus que le délai pendant lequel l'écran qui apparaît ignore les entrées


def _about_to_win():
    """Partie que le prochain tour fait gagner au joueur : plus aucun rival debout."""
    game = Game()
    game.found_player_city()
    game.engine.queue_research(0, "armures")
    game.state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    game.state.settled_kingdoms.add(1)  # il a eu une ville, il n'en a plus
    return game


def _click(pos):
    return [pygame.event.Event(kind, button=1, pos=pos)
            for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)]


def inputs_already_on_their_way_do_not_close_the_end_screen():
    """Échap, Entrée ou un clic partis pendant le calcul du tour ne ferment pas l'écran."""
    for late in ([pygame.K_ESCAPE], [pygame.K_RETURN], None):
        game, seen = _about_to_win(), {}

        def frames():
            batch = _key(pygame.K_SPACE)
            if late:
                batch += _key(late[0])  # arrivée dans la même image que la fin du tour
            yield batch
            yield _key(pygame.K_ESCAPE) + _key(pygame.K_RETURN) + _click((640, 400))
            yield []
            seen["fin"] = game.engine.game_over_pending

        _play([game], frames())
        assert seen == {"fin": True}, (late, seen)


def _press(ui, rect):
    """Clic complet sur un bouton, dans la boucle de jeu."""
    up = _mouse_event(ui, 1, rect.center)[0]
    return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=up.pos), up]


def _spy_end_screen(holder):
    """Garde l'écran de fin que crée la boucle principale."""
    class Spy(EndScreen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            holder.append(self)

    return Spy


def _play_end(game, frames):
    """Joue la vraie boucle ; frames(écrans) reçoit la liste où trouver l'écran de fin."""
    screens, original = [], main.EndScreen
    main.EndScreen = _spy_end_screen(screens)
    managers = []
    try:
        _play([game], frames(screens, managers), lambda ui: managers or managers.append(ui))
    finally:
        main.EndScreen = original


def map_view_then_back_to_the_result_and_on():
    """Voir la carte, la parcourir sans rien y faire, revenir, continuer, puis revoir par le bilan."""
    game, seen = _about_to_win(), {}

    def frames(screens, managers):
        yield _key(pygame.K_SPACE)
        yield from [[]] * _WAIT
        end, ui = screens[0], managers[0]
        assert end.visible and ui.is_mouse_over_ui((640, 360))
        yield _press(ui, end.map_button.rect)
        yield []
        assert end.watching and not ui.is_mouse_over_ui((640, 360))
        turn, camera = game.state.turn, (ui.camera.x, ui.camera.y)
        yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(640, 360))]
        yield [pygame.event.Event(pygame.MOUSEMOTION, pos=(540, 300))]
        yield [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(540, 300))]
        yield _key(pygame.K_SPACE) + _key(pygame.K_t)  # ni fin de tour, ni panneau
        yield []
        seen["carte"] = (game.state.turn == turn, (ui.camera.x, ui.camera.y) != camera,
                         ui.research_panel.visible, game.engine.game_over_pending)
        yield _press(ui, end.map_button.rect)
        yield []
        assert end.visible
        yield _key(pygame.K_ESCAPE)
        yield _key(pygame.K_ESCAPE)
        assert end.visible and game.engine.game_over_pending  # Échap ne fait qu'aller et venir
        yield _press(ui, end.continue_button.rect)
        yield []
        seen["continue"] = end.visible, end.watching, game.engine.game_over_pending
        yield _key(pygame.K_b)
        yield []
        yield _mouse_event(ui, 1, ui.stats_screen.zones()["result"].center)
        yield from [[]] * _WAIT
        seen["revu"] = end.visible, ui.stats_screen.visible, game.engine.game_over_pending
        yield _press(ui, end.continue_button.rect)
        yield []
        seen["refermé"] = end.visible

    _play_end(game, frames)
    assert seen == {
        "carte": (True, True, False, True), "continue": (False, False, False),
        "revu": (True, False, False), "refermé": False,
    }, seen


def home_and_new_game_leave_the_end_screen():
    """« Accueil » et « Nouvelle partie » mènent bien ailleurs, et l'écran ne reste pas."""
    for button in ("home_button", "new_game_button"):
        game, next_game, seen = _about_to_win(), Game(), {}
        real_get = pygame.event.get

        def frames(screens, managers):
            yield _key(pygame.K_SPACE)
            yield from [[]] * _WAIT
            yield _press(managers[0], getattr(screens[0], button).rect)
            if button == "new_game_button":
                yield lambda: real_get(pygame.KEYDOWN)  # la touche R que le bouton envoie
            yield []
            if button == "home_button":
                yield _key(pygame.K_n)  # « Nouvelle partie » de l'accueil, puis la lancer
                yield _key(pygame.K_RETURN)
            yield []
            seen["partie"] = managers[0].game_engine.state is next_game.state
            seen["écran"] = screens[0].visible

        screens, original, managers = [], main.EndScreen, []
        main.EndScreen = _spy_end_screen(screens)
        try:
            _play([game, next_game], frames(screens, managers),
                  lambda ui: managers or managers.append(ui))
        finally:
            main.EndScreen = original
        assert seen == {"partie": True, "écran": False}, (button, seen)


def a_fallen_player_is_not_offered_to_go_on():
    """Plus de ville ni de colon : défaite, sans « Continuer », et Entrée ne fait rien."""
    game = Game()
    state = game.state
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    state.add_kingdom(Kingdom(2, "Nomades", (90, 160, 90), is_ai=True))
    state.settled_kingdoms.add(0)
    for unit in [u for u in state.units if u.owner == 0]:
        game.engine.remove_unit(unit)
    state.winner, state.victory_type, state.victory_turn = None, "elimination", 12
    end = EndScreen()
    end.draw(game.screen, state, (0, 0), 1.0)
    assert not can_continue(state) and end_summary(state).title == "Défaite"
    assert end.continue_button not in end._buttons(state)
    end.handle_event(_key(pygame.K_RETURN)[0], game.engine)
    assert game.engine.game_over_pending and end.visible


def several_players_share_the_result():
    """À plusieurs, l'écran de fin couvre le passage de main ; la carte attend derrière lui."""
    game = _about_to_win()
    game.state.add_kingdom(Kingdom(2, *gc.HUMAN_KINGDOMS[1]))
    game.engine.queue_research(2, "armures")
    state, seen = game.state, {}

    def frames(screens, managers):
        ui = managers[0] if managers else None
        yield _key(pygame.K_RETURN)  # prend la main
        state.winner, state.victory_type, state.victory_turn = 0, "wealth", 3
        ui = managers[0]
        ui.hand_over()
        yield from [[]] * _WAIT
        end = screens[0]
        yield _press(ui, end.map_button.rect)
        yield []
        seen["sous la barre"] = end.watching, ui.handoff.visible
        yield _key(pygame.K_RETURN)  # le passage de main la reçoit, la partie reste finie
        yield []
        seen["main prise"] = ui.handoff.visible, game.engine.game_over_pending, end.watching

    _play_end(game, frames)
    assert seen == {"sous la barre": (True, True), "main prise": (False, True, True)}, seen


def _crowd(game):
    """Huit royaumes aux noms longs, six cités-états et trois cents tours de courbes."""
    state = game.state
    for kid in range(len(state.kingdoms), 8):
        state.add_kingdom(Kingdom(kid, f"Royaume de Valombre {kid}", (30 * kid, 40, 90), is_ai=True))
    for kid in range(8, 14):
        state.add_kingdom(Kingdom(kid, f"Cité {kid}", (90, 90, 90), is_ai=True, is_city_state=True))
    for kingdom in state.kingdoms:
        kid = kingdom.kingdom_id
        state.history.curves[kid] = Curve(
            1, {name: [(t * (kid + 2)) // 9 for t in range(300)] for name in METRICS})
    state.history.moments = [Moment(150, CAPTURE, 1, 5, "Auffrac"), Moment(151, ELIMINATION, 5)]
    state.settled_kingdoms.add(5)
    for unit in [u for u in state.units if u.owner == 5]:
        game.engine.remove_unit(unit)


def the_ranking_puts_the_winner_first_and_the_fallen_last():
    game = _about_to_win()
    _crowd(game)
    state = game.state
    state.winner, state.victory_type, state.victory_turn = 3, "domination", 300
    rows = standings(state)
    assert [rows[0].kingdom_id, rows[0].fate] == [3, "Vainqueur"], rows
    assert [(r.kingdom_id, r.fate) for r in rows[-2:]] == [(5, "Éliminé, tour 151"), (1, "Éliminé")], rows
    assert len(rows) == 8, rows


def the_end_screen_fits_every_window():
    """Boutons entiers et lisibles, sans chevauchement, à toutes les échelles."""
    game = _about_to_win()
    _crowd(game)
    state = game.state
    sizes = sorted({logical_size(window, scale) for scale in SCALES
                    for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})
    for winner, kind in [(0, DOMINATION), (3, TECHNOLOGY), (7, WEALTH), (None, "elimination")]:
        state.winner, state.victory_type, state.victory_turn = winner, kind, 999
        assert text_width(end_summary(state).reason, TEXT) < 700 and kind in VICTORY_LABELS
        end = EndScreen(on_home=lambda: None)
        for size in sizes:
            screen = pygame.Surface(size)
            for _ in range(2):  # en entier, puis en barre
                end.draw(screen, state, (0, 0), 1.0)
                buttons = end._buttons(state)
                boxes = [b.rect for b in buttons]
                assert screen.get_rect().contains(end.bar), (size, kind)
                assert all(end.bar.contains(box) for box in boxes), (size, kind)
                assert all(box.collidelist(boxes[:i]) == -1 for i, box in enumerate(boxes))
                assert all(text_width(b.text, b.role) <= b.rect.width - 14 for b in buttons), (
                    size, [b.text for b in buttons if text_width(b.text, b.role) > b.rect.width - 14])
                end._toggle_map()


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        inputs_already_on_their_way_do_not_close_the_end_screen,
        map_view_then_back_to_the_result_and_on,
        home_and_new_game_leave_the_end_screen,
        a_fallen_player_is_not_offered_to_go_on,
        several_players_share_the_result,
        the_ranking_puts_the_winner_first_and_the_fallen_last,
        the_end_screen_fits_every_window,
    )
}


if __name__ == "__main__":
    for name in sys.argv[1:] or SCENARIOS:
        try:
            SCENARIOS[name]()
        except Exception:
            traceback.print_exc()
            print(f"ÉCHEC {name}")
        else:
            print(f"OK {name}")
