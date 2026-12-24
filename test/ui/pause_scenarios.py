"""Scénarios du menu pause, des sauvegardes et des paramètres, dans la vraie boucle de jeu.

Lancés par test_pause_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/pause_scenarios.py [nom_du_scenario]
"""
import json
import shutil
import sys
import traceback

# Prépare aussi l'environnement, dont un dossier temporaire de sauvegardes
from ui_scenarios import SCREEN_SIZE, Game, _hotseat_game, _key, _mouse_event, _play, _tile_pos
from guide_scenarios import SIZES, _FastClock, _held, _window
from order_scenarios import _peaceful_game, _troop

import pygame

from core.persistence import serialize
from core.saves import SaveFolder, SaveKind
from core.systems.movement import Movement
from ui import main, march_desk
from ui.animation import read_enabled
from ui.audio import read_settings
from ui.fonts import HEADING, text_width
from ui.pause_menu import HOME, PauseMenu
from ui.save_panel import LOAD, SAVE, SavePanel
from ui.save_session import _played, read_interval
from ui.scale import preference_path, read_scale
from ui.start_screen import StartScreen

pygame.time.Clock = _FastClock
ESCAPE, ENTER = pygame.K_ESCAPE, pygame.K_RETURN
A_PAUSE = 2  # images laissées au jeu après une touche


class Table:
    """Une vraie partie, le menu qu'elle a créé et de quoi agir dessus."""

    def __init__(self):
        self.ui = self.pause = None

    def play(self, frames, games=None, start=ENTER):
        """Joue ces images dans une fenêtre de SCREEN_SIZE, à l'échelle 100 %."""
        original = main.PauseMenu

        def spy(*args):
            self.pause = original(*args)
            return self.pause

        main.PauseMenu = spy
        try:
            with _window(SCREEN_SIZE):
                return _play(games or [Game()], frames, self._watch, start)
        finally:
            main.PauseMenu = original

    def _watch(self, ui):
        self.ui = ui

    @property
    def state(self):
        return self.ui.game_engine.state

    def press(self, *keys):
        for key in keys:
            yield _key(key)
            yield from self.wait()

    @staticmethod
    def wait(frames=A_PAUSE):
        for _ in range(frames):
            yield []

    def click(self, rect, button=1):
        yield _mouse_event(self.ui, button, rect.center)
        yield from self.wait()

    def choose(self, name):
        """Clique une commande du menu."""
        yield from self.click(self.pause.buttons[name].rect)

    def end_turn(self):
        turn, player = self.state.turn, self.state.current_player
        yield from self.press(pygame.K_SPACE)
        if (self.state.turn, self.state.current_player) == (turn, player):  # à confirmer
            yield from self.press(pygame.K_SPACE)
        assert (self.state.turn, self.state.current_player) != (turn, player)


def _saves():
    return SaveFolder(main.SAVES)


def _clear():
    shutil.rmtree(main.SAVES, ignore_errors=True)


def _found(table):
    """Joue quelque chose qui serait perdu."""
    colon = next(unit for unit in table.state.units if unit.owner == table.state.current_player)
    assert table.ui.game_engine.found_city(colon)


def escape_goes_one_step_at_a_time():
    """Panneau, menu de la tuile, sélection, demande de fin de tour, et enfin menu pause."""
    table = Table()

    def frames():
        yield from table.wait()
        ui, pause = table.ui, table.pause
        tile = table.state.map.tiles[table.state.units[0].tile_id]
        yield _mouse_event(ui, 1, _tile_pos(ui, tile))
        yield _mouse_event(ui, 3, _tile_pos(ui, tile))
        yield from table.wait()
        assert ui.selected_unit is not None and ui.menu_rect() is not None
        yield from table.press(ESCAPE)
        assert ui.menu_rect() is None and ui.selected_unit is not None and not pause.active
        yield from table.press(ESCAPE)
        assert ui.selected_unit is None and not pause.active
        for key, panel in ((pygame.K_i, ui.inventory_panel), (pygame.K_h, ui.help_panel)):
            yield from table.press(key)
            assert panel.visible
            yield from table.press(ESCAPE)
            assert not panel.visible and not pause.active
        yield from table.press(pygame.K_F2, ESCAPE)  # le réglage du son se ferme avant tout
        assert not pause.active
        yield from table.press(pygame.K_SPACE)
        assert ui._end_turn_warning
        yield from table.press(ESCAPE)
        assert not ui._end_turn_warning and not pause.active
        yield from table.press(ESCAPE)  # le colon oublié, sélectionné par la demande
        assert ui.selected_unit is None
        if not pause.visible:
            yield from table.press(ESCAPE)
        assert pause.visible
        yield from table.press(ESCAPE)
        assert not pause.active
        yield from table.click(ui.quit_button.rect)
        assert pause.visible
        # Un panneau du menu se ferme avant le menu
        for name, panel in (("settings", pause.settings), ("load", pause.saves), ("help", pause.help)):
            yield from table.choose(name)
            assert panel.visible
            yield from table.press(ESCAPE)
            assert not panel.visible and pause.visible

    _clear()
    table.play(frames())


def escape_goes_through_everything():
    """Geste, son, bilan, fin de partie, confirmation, panneau, menu, groupe : un pas par appui."""
    table, game = Table(), Game()
    troop = _troop(game, 3)
    game.found_player_city()

    def frames():
        yield from table.wait()
        ui, pause, state = table.ui, table.pause, table.state
        stats, marches = ui.stats_screen, ui.marches
        marches.select(troop)
        here = 600, 300
        yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=here)]
        yield [pygame.event.Event(pygame.MOUSEMOTION, pos=(660, 340))]
        assert ui.map_mouse.box
        yield from table.press(ESCAPE)
        assert ui.map_mouse.box is None and marches.selector.group == troop and not pause.active
        yield [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(660, 340))]
        assert marches.selector.group == troop

        city = state.get_cities_by_owner(0)[0]
        panels = {pygame.K_t: ui.research_panel, pygame.K_i: ui.inventory_panel,
                  pygame.K_p: ui.diplomacy.panel, pygame.K_h: ui.help_panel,
                  pygame.K_v: ui.victory_panel,
                  pygame.K_DELETE: ui.diplomacy.dialog}
        for key, panel in panels.items():
            yield from table.press(key, pygame.K_F2)
            assert panel.visible, key
            yield from table.press(ESCAPE)  # le réglage du son, ouvert par-dessus
            assert panel.visible
            yield from table.press(ESCAPE)
            assert not panel.visible and not pause.active and marches.selector.group == troop
        ui.city_panel.open(city)
        yield from table.press(ESCAPE)
        assert not ui.city_panel.visible and not pause.active
        yield _mouse_event(ui, 3, _tile_pos(ui, state.map.tiles[city.center_tile_id]))
        yield from table.wait()
        assert ui.menu_rect() is not None
        yield from table.press(ESCAPE)
        assert ui.menu_rect() is None and marches.selector.group == troop
        yield from table.press(ESCAPE)
        assert not marches.selector.chosen and not pause.active
        yield from table.press(ESCAPE)
        assert pause.visible
        yield from table.press(ESCAPE)

        # Fin de partie, puis bilan consulté pendant que la partie continue
        state.winner, state.victory_type, state.victory_turn = 0, "wealth", state.turn
        yield from table.wait(60)  # l'écran qui apparaît ignore d'abord les entrées
        yield from table.press(pygame.K_b, pygame.K_F2)
        assert stats.visible
        yield from table.press(ESCAPE)
        assert stats.visible
        yield from table.press(ESCAPE)
        assert not stats.visible and ui.game_engine.game_over_pending and not pause.active
        yield from table.press(ESCAPE)  # Échap ne prolonge pas la partie à la place du joueur
        yield from table.wait(60)
        yield from table.press(pygame.K_RETURN)
        assert not ui.game_engine.game_over_pending and not pause.active
        yield from table.press(pygame.K_b, ESCAPE)
        assert not stats.visible and not pause.active
        yield from table.press(ESCAPE, pygame.K_b)
        yield from table.click(ui.stats_button.rect)
        assert pause.visible and not stats.visible  # rien ne traverse le menu
        yield from table.press(ESCAPE)
        assert not pause.active and not stats.visible

    _clear()
    table.play(frames(), [game])


def menu_ends_the_gesture_in_progress():
    """Bouton encore enfoncé quand le menu s'ouvre : ni glissé ni rectangle au retour."""
    table, game = Table(), Game()
    _troop(game, 3)

    def frames():
        yield from table.wait()
        ui, pause = table.ui, table.pause
        for moved in (False, True):
            yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(600, 300))]
            if moved:
                yield [pygame.event.Event(pygame.MOUSEMOTION, pos=(660, 340))]
                assert ui.map_mouse.active
                pause.open()
            else:
                yield _key(ESCAPE)
            yield []
            assert pause.visible and not ui.map_mouse.active
            yield [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(20, 20))]
            yield from table.press(ESCAPE)
            assert not pause.active
            for pos in ((500, 200), (700, 400)):
                yield [pygame.event.Event(pygame.MOUSEMOTION, pos=pos)]
            assert not ui.map_mouse.active and not ui.marches.selector.chosen

    _clear()
    table.play(frames(), [game])


def saves_hold_whole_marches():
    """Automatique : après toutes les marches. Rapide, puis fermeture : l'ordre inachevé y est."""
    table, game = Table(), _peaceful_game()
    troop = _troop(game, 6)
    original = march_desk.work

    def lazy(job, seconds):
        """Machine si lente qu'un ordre n'est prêt que si on l'exige."""
        return original(job, seconds) if seconds == float("inf") else (False, None)

    def order(goal):
        march_desk.work = lazy
        table.ui.marches.select(troop)
        table.ui.marches.send(table.state.map.tiles[goal])
        march_desk.work = original
        assert table.ui.marches._sending is not None

    def content(kind):
        save = next(save for save in _saves().list() if save.kind is kind)
        state = _saves().load(save).state
        return state.turn, _played(serialize(state))

    def frames():
        yield from table.wait()
        ui, state, session = table.ui, table.state, table.pause._session
        far = sorted((t for t in game.free_land_tiles()),
                     key=lambda t: -state.map.dist(troop[0].tile_id, t.id))
        goals = [t.id for t in far
                 if not ui.game_engine.orders.plan(troop[:1], t.id).error][:2]
        order(goals[0])
        yield from table.press(pygame.K_F5)
        assert ui.marches._sending is None and len(state.orders) >= 5
        assert content(SaveKind.QUICK) == (0, _played(serialize(state)))
        assert session.lost_turns() is None
        for turn in (1, 2):
            before = [unit.tile_id for unit in troop]
            yield from table.end_turn()
            assert content(SaveKind.AUTO) == (turn, _played(serialize(state)))
        assert [unit.tile_id for unit in troop] != before
        assert ui.game_engine.disband_units(troop[:1], 0).units  # les horaires sont à refaire
        yield from table.press(pygame.K_F5)
        ui.renderer.clear_cache()
        yield from table.wait(30)  # ils se refont d'eux-mêmes
        assert session.lost_turns() is None  # et ce n'est pas jouer
        order(goals[1])
        yield [pygame.event.Event(pygame.QUIT)]

    _clear()
    try:
        table.play(frames(), [game])
    finally:
        march_desk.work = original
    left = _saves().load(_saves().latest()).state
    assert left.orders and {o.goal for o in left.orders.values()} & {
        o.goal for o in game.state.orders.values()}


def paused_game_is_frozen():
    """Ni la caméra, ni les clics, ni les raccourcis, ni les animations n'atteignent la partie."""
    table = Table()

    def frames():
        yield from table.wait(5)
        ui, pause = table.ui, table.pause
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=3)]
        yield from table.wait(40)
        unit = table.state.units[0]
        goal = min(Movement.get_reachable_tiles(table.state, unit))
        assert ui.game_engine.move_unit(unit, goal)
        yield from table.press(ESCAPE)
        assert pause.visible
        animator, camera = ui.renderer.animator, ui.camera

        def world():
            return (animator.now, camera.x, camera.y, camera.zoom, ui._pulse_t, table.state.turn,
                    unit.tile_id, ui.research_panel.visible, ui.menu_rect())

        before = world()
        with _held(pygame.K_d, pygame.K_s):
            yield from table.wait(20)
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=-2)]
        yield from table.press(pygame.K_t, pygame.K_SPACE, pygame.K_F1)
        yield _mouse_event(ui, 3, (ui.screen_width - 40, 300))
        yield _mouse_event(ui, 1, ui.next_turn_button.rect.center)
        yield from table.wait()
        assert world() == before and pause.visible
        yield from table.press(ESCAPE)
        yield from table.wait(5)
        assert ui._pulse_t > before[4]

    _clear()
    table.play(frames())


def save_with_a_name_then_load():
    """Nom proposé, nom tapé, remplacement confirmé, puis chargement de la partie choisie."""
    table = Table()

    def text(words):
        return [pygame.event.Event(pygame.TEXTINPUT, text=words)]

    def frames():
        yield from table.wait()
        pause = table.pause
        proposed = f"{table.state.kingdoms[0].name}, tour 0"
        yield from table.press(ESCAPE)
        yield from table.choose("save")
        assert pause.saves.name == proposed
        yield from table.press(ENTER)
        assert [save.name for save in _saves().list()] == [proposed]
        assert not pause.saves.visible and proposed in pause.message
        yield from table.press(ESCAPE)
        _found(table)
        yield from table.end_turn()
        yield from table.press(ESCAPE)
        yield from table.choose("save")
        muted = table.ui.audio.muted
        yield [*_key(pygame.K_m), *text("Éme")]  # la touche M écrit, elle ne coupe pas le son
        yield _key(pygame.K_BACKSPACE)
        yield text("té")
        yield from table.press(ENTER)
        assert table.ui.audio.muted is muted and _saves().named("Émté").turn == 1
        # Remplacer : Échap garde l'ancienne, Entrée la remplace
        yield from table.press(ESCAPE)
        yield from table.end_turn()
        for answer, turn in ((ESCAPE, 1), (ENTER, 2)):
            yield from table.press(ESCAPE)
            yield from table.choose("save")
            row = next(i for i, save in enumerate(pause.saves.saves) if save.name == "Émté")
            yield from table.click(pause.saves.row_rect(row))
            yield from table.press(ENTER)
            assert pause.saves.dialog.visible
            yield from table.press(answer)
            assert _saves().named("Émté").turn == turn
            yield from table.press(*[ESCAPE] * (1 + pause.saves.visible))
            assert not pause.active
        # Charger la première, au tour 0, sans ville ; tout est sauvegardé : aucune question
        yield from table.press(ESCAPE)
        yield from table.choose("load")
        names = [save.name for save in pause.saves.saves]
        assert names[0] == "Émté" and names[-1] == proposed and len(names) == 4
        yield from table.click(pause.saves.row_rect(len(names) - 1))
        yield from table.press(ENTER)
        assert table.state.turn == 0 and not table.state.cities and not pause.active
        # Supprimer se confirme aussi
        yield from table.press(ESCAPE)
        yield from table.choose("load")
        yield from table.press(pygame.K_DELETE, ESCAPE)
        assert len(_saves().list()) == 4 and pause.saves.visible
        yield from table.press(pygame.K_DELETE, ENTER)
        assert _saves().named("Émté") is None and len(pause.saves.saves) == 3

    _clear()
    table.play(frames())


def leaving_asks_only_when_something_is_lost():
    """Accueil, nouvelle partie, F9 et quitter : une question seulement s'il y a une perte."""
    table = Table()
    games = [Game() for _ in range(4)]

    def frames():
        yield from table.wait(20)
        pause = table.pause
        yield from table.press(pygame.K_F5)
        assert _saves().quick().turn == 0
        yield from table.press(pygame.K_r)  # rien n'a été joué
        assert table.ui.game_engine is games[1].engine
        _found(table)
        yield from table.press(pygame.K_r)
        assert pause.dialog.visible and not pause.visible
        yield from table.press(ESCAPE)
        assert not pause.active and table.ui.game_engine is games[1].engine
        yield from table.press(pygame.K_F9)
        assert pause.dialog.visible
        yield from table.press(ENTER)
        assert table.state.turn == 0 and not table.state.cities
        # Sans sauvegarde automatique, les tours joués sont comptés
        pause._session.interval = 0
        _found(table)
        yield from table.end_turn()
        yield from table.end_turn()
        yield from table.press(ESCAPE)
        yield from table.choose(HOME)
        assert pause.dialog.visible and "2 tours" in pause.dialog._lines[0][0]
        yield from table.press(ESCAPE)
        assert pause.visible
        pause._session.interval = 1
        yield from table.press(pygame.K_F5)
        yield from table.choose(HOME)
        yield _key(ENTER)  # on est à l'accueil
        yield from table.wait()
        assert table.ui.game_engine is games[2].engine and not pause.active
        yield from table.press(ESCAPE)
        yield _mouse_event(table.ui, 1, pause.buttons["quit"].rect.center)
        raise AssertionError("le jeu aurait dû se fermer sans rien demander")

    _clear()
    table.play(frames(), games)
    assert not [save for save in _saves().list() if save.kind is SaveKind.MANUAL]


def continue_from_the_home_screen():
    """« Continuer » prend la plus récente, passe les fichiers abîmés, et se grise sans rien."""
    _clear()
    start = StartScreen()
    c = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_c, unicode="c")
    start.save_panel = SavePanel(_saves())
    start._find_latest()
    assert start.latest is None and start.handle_event(c) is None
    start.draw(pygame.display.set_mode(SCREEN_SIZE), (0, 0))
    assert start.continue_button.muted and start._latest_note[0] == "Aucune sauvegarde"

    game = Game()
    for turn, name in ((3, "vieille"), (8, "bonne"), (9, "piège"), (10, "abîmée")):
        game.state.turn = turn
        _saves().write(game.state, name)
    trap = _saves().named("piège").path
    data = json.loads(trap.read_text(encoding="utf-8"))
    del data["units"]  # la liste ne le voit pas, le chargement si
    trap.write_text(json.dumps(data), encoding="utf-8")
    broken = _saves().named("abîmée").path
    broken.write_text(broken.read_text(encoding="utf-8")[:300], encoding="utf-8")
    start._find_latest()
    assert start.latest.name == "piège" and "illisible" in start._latest_note[0]

    table = Table()

    def frames():
        yield from table.wait()
        assert table.state.turn == 8
        assert any("piège" in text for text, _ in table.ui.notifications.messages)
        # Une sauvegarde abîmée se voit dans la liste, ne se charge pas et n'est pas effacée
        yield from table.press(ESCAPE)
        yield from table.choose("load")
        panel = table.pause.saves
        assert [bool(save.error) for save in panel.saves].count(True) == 2
        assert panel.current.name == "bonne"
        row = next(i for i, save in enumerate(panel.saves) if save.error)
        yield from table.click(panel.row_rect(row))
        yield from table.press(ENTER)
        assert panel.message and table.pause.visible and table.state.turn == 8

    table.play(frames(), start=pygame.K_c)
    assert broken.exists() and trap.exists()


def load_from_the_home_screen():
    """L reçoit la liste ; la partie choisie s'ouvre, et une partie à deux cache la carte."""
    _clear()
    game = _hotseat_game()
    _saves().write(game.state, "à deux")
    table = Table()

    def frames():
        yield []
        yield _key(ENTER)
        yield from table.wait()
        assert table.state.human_ids == game.state.human_ids and table.ui.handoff.visible

    table.play(frames(), start=pygame.K_l)


def autosaves_follow_the_turns_but_never_the_tutorial():
    """Une par tour, trois au plus ; rien pendant le tutoriel ; fermer la fenêtre garde le tour."""
    _clear()
    table = Table()

    def autos():
        return [save.turn for save in _saves().list() if save.kind is SaveKind.AUTO]

    def frames():
        yield from table.wait()
        assert not autos()
        for turn in range(1, 6):
            yield from table.end_turn()
            assert autos()[0] == turn
        assert autos() == [5, 4, 3] and table.pause._session.lost_turns() is None
        yield from table.wait(20)
        assert table.pause._session.lost_turns() is None  # regarder n'est pas jouer
        table.pause._session.set_interval(5)
        for _ in range(5):
            yield from table.end_turn()
        assert autos() == [10, 5, 4]
        _found(table)

    table.play(frames())
    latest = _saves().latest()
    assert latest.turn == 10 and len(autos()) == 3
    assert _saves().load(latest).state.cities
    assert read_interval(preference_path("autosave")) == 5
    preference_path("autosave").unlink()

    _clear()

    def tutorial():
        yield _key(ENTER)  # menu des chapitres : les bases
        yield from table.wait()
        assert table.ui.tutorial.active
        _found(table)
        yield from table.end_turn()
        yield from table.press(pygame.K_F5)
        yield from table.press(ESCAPE)
        assert table.pause.visible and table.pause.buttons["save"].muted
        yield from table.choose("save")
        assert not table.pause.saves.visible and "tutoriel" in table.pause.message
        yield from table.choose(HOME)
        assert "tutoriel" in table.pause.dialog._lines[0][0]
        yield from table.press(ESCAPE, ESCAPE)
        assert table.ui.tutorial.active and not table.pause.active

    table.play(tutorial(), start=pygame.K_t)
    assert not _saves().list()


def failed_writes_are_reported():
    """Un disque qui refuse n'arrête pas la partie, et le joueur le sait."""
    _clear()
    main.SAVES.parent.mkdir(exist_ok=True)
    main.SAVES.write_text("un fichier à la place du dossier")
    table = Table()

    def frames():
        yield from table.wait()
        yield from table.press(pygame.K_F5)
        yield from table.end_turn()
        news = [text for text, level in table.ui.notifications.messages if level == "danger"]
        assert len([text for text in news if "Écriture impossible" in text]) == 2, news
        yield from table.press(ESCAPE)
        yield from table.choose("save")
        yield from table.press(ENTER)
        assert "Écriture impossible" in table.pause.saves.message

    try:
        table.play(frames())
    finally:
        main.SAVES.unlink()


def settings_change_and_are_remembered():
    """Chaque réglage du panneau agit aussitôt et reste celui des raccourcis."""
    _clear()
    table = Table()

    def frames():
        yield from table.wait()
        yield from table.press(ESCAPE, pygame.K_F2)
        panel, audio = table.pause.settings, table.ui.audio
        music = audio.music
        yield from table.click(panel.step_rects()["music", 1])
        assert audio.music == music + 10
        yield from table.click(panel.option_rect("mute", True))
        assert audio.muted
        yield from table.press(pygame.K_m)
        assert not audio.muted
        yield from table.click(panel.option_rect("animations", False))
        yield from table.click(panel.option_rect("autosave", 0))
        yield from table.click(panel.option_rect("scale", 1.5))
        assert read_scale(preference_path("scale")) == 1.5
        assert not panel.display.automatic and panel.visible
        width = table.pause._picture.get_width()  # la partie est redessinée à cette taille
        assert width < SCREEN_SIZE[0] and abs(2 * panel.rect.centerx - width) <= 1
        yield from table.click(panel.option_rect("scale", None))
        assert panel.display.automatic
        yield from table.press(ESCAPE, ESCAPE)
        assert not table.ui.renderer.animator.enabled
        yield from table.press(pygame.K_F6)
        assert table.ui.renderer.animator.enabled
        yield from table.press(pygame.K_F6)
        preference_path("scale").write_text("1.0", encoding="utf-8")  # que _window efface

    table.play(frames())
    assert read_settings(preference_path("audio"))[0] == 60
    assert not read_enabled(preference_path("animations"))
    assert read_interval(preference_path("autosave")) == 0
    for name in ("audio", "animations", "autosave"):
        preference_path(name).unlink()


def menu_between_two_players_shows_nothing():
    """Derrière le menu, l'écran de passage : la même image quelle que soit la partie."""
    pictures = []
    for found in (False, True):
        _clear()
        table, game = Table(), _hotseat_game()
        if found:
            for unit in [u for u in game.state.units if u.owner == 0]:
                game.engine.remove_unit(unit)

        def frames():
            yield from table.wait()
            assert table.ui.handoff.visible
            yield from table.press(ESCAPE)
            assert table.pause.visible and table.ui.handoff.visible
            pictures.append(pygame.image.tobytes(table.pause._picture, "RGB"))
            yield from table.press(ESCAPE)
            assert not table.pause.active and table.ui.handoff.visible

        table.play(frames(), [game])
    assert pictures[0] == pictures[1]


def everything_fits_every_window():
    """Panneaux, boutons et textes tiennent à toutes les tailles, sans se chevaucher."""
    _clear()
    game = Game()
    for i in range(12):
        _saves().write(game.state, f"Une sauvegarde au nom bien long numéro {i}")
    session = main.SaveSession(_saves())
    session.start(game.state)

    class FakeDisplay:
        scale, factor, automatic, request_scale = 3, 1.5, False, None

    settings = main.SettingsPanel(main.Audio(), FakeDisplay, game.renderer, session)
    pause = PauseMenu(game.ui, session, settings)
    for size in SIZES:
        screen = pygame.Surface(size)
        window = screen.get_rect()
        pause.open()
        pause.take_picture(screen)
        pause.draw(screen, (0, 0))
        groups = [(pause.rect, [button.rect for button in pause.buttons.values()])]
        settings.open()
        pause.draw(screen, (0, 0))
        controls = [*settings.step_rects().values(), settings.close_rect(),
                    *(button.rect for button in settings._buttons.values())]
        groups.append((settings.rect.copy(), controls))
        assert text_width(settings._notes()[-1]) <= settings.rect.width - 40
        settings.close()
        for mode in (LOAD, SAVE):
            panel = pause.saves
            panel.open(mode, None, "W" * 40)
            for _ in range(11):
                panel._press(pygame.K_DOWN)
            pause.draw(screen, (0, 0))
            assert panel.selected in panel._visible_rows()
            rows = [panel.row_rect(i) for i in panel._visible_rows()]
            field = [panel.field_rect()] if mode == SAVE else []
            groups.append((panel.rect.copy(), [
                *rows, *field, panel.close_rect(), panel.confirm_button.rect,
                panel.delete_button.rect, panel.close_button.rect,
            ]))
            panel.close()
        for outer, rects in groups:
            assert window.contains(outer), (size, outer)
            assert all(outer.contains(rect) for rect in rects), (size, outer)
            assert all(rect.collidelist(rects[:i]) == -1 for i, rect in enumerate(rects)), size
        for button in pause.buttons.values():
            assert text_width(button.text, HEADING) <= button.rect.width - 10
        for button in (*settings._buttons.values(), pause.saves.confirm_button,
                       pause.saves.delete_button, pause.saves.close_button):
            assert text_width(button.text) <= button.rect.width - 10
        pause.close()


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        escape_goes_one_step_at_a_time,
        escape_goes_through_everything,
        menu_ends_the_gesture_in_progress,
        saves_hold_whole_marches,
        paused_game_is_frozen,
        save_with_a_name_then_load,
        leaving_asks_only_when_something_is_lost,
        continue_from_the_home_screen,
        load_from_the_home_screen,
        autosaves_follow_the_turns_but_never_the_tutorial,
        failed_writes_are_reported,
        settings_change_and_are_remembered,
        menu_between_two_players_shows_nothing,
        everything_fits_every_window,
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
