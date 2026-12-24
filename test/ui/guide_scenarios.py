"""Scénarios de l'aide et du tutoriel, joués avec le vrai pygame dans la vraie boucle de jeu.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/guide_scenarios.py [nom_du_scenario]
"""
import sys
import traceback
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import replace
from itertools import chain

# Prépare aussi l'environnement
from ui_scenarios import Game, _key, _mouse_event, _play, _tile_pos

import pygame

from config import GameConfig as gc
from core.persistence import load_game, save_game
from core.saves import QUICK_FILE
from core.tutorial.stage import PLAYER, SETTINGS, capital
from core.tutorial.steps import STEPS
from ui import main
from ui.fonts import text_width
from ui.help_content import Table, help_pages
from ui.help_panel import HelpPanel
from ui.scale import Display, logical_size, preference_path
from ui.view_mode import ViewMode

# Plus petite fenêtre, écran courant, puis 4K agrandi trois fois
SIZES = ((888, 500), (1280, 720), (1920, 1080), logical_size((3840, 2160), 3))


def help_fits_every_window():
    """Chaque page tient dans le panneau à toutes les tailles, et les onglets ne se touchent pas."""
    game = Game()
    game.found_player_city()
    for size in SIZES:
        panel = HelpPanel()
        panel.set_bounds((gc.SIDEBAR_WIDTH, 0, size[0], size[1] - gc.STATUS_H))
        panel.toggle(game.state)
        inside = panel.rect.inflate(-4, -4)
        tabs = [panel.tab_rect(i) for i in range(len(panel.pages))]
        assert all(inside.contains(tab) for tab in tabs), size
        assert all(tab.collidelist(tabs[:i]) == -1 for i, tab in enumerate(tabs))
        surface = pygame.Surface(panel.rect.size)
        for page in panel.pages:
            area = panel.content_rect()
            bottom = panel.draw_page(surface, page, area)
            assert bottom <= area.bottom + 2, (size, page.title, bottom - area.bottom)
            for table in (block for block in page.blocks if isinstance(block, Table)):
                for row in table.rows:
                    for text, share in zip(row, table.widths):
                        room = int(share * (area.width - 6)) - 6
                        assert text_width(text) <= room, (size, page.title, text)


def help_opens_from_the_keyboard_and_the_button():
    """H ou « ? » ouvrent l'aide à la place des autres panneaux ; rien ne la traverse."""
    managers, seen = [], []

    def ui():
        return managers[0]

    def frames():
        yield []
        yield _key(pygame.K_i)
        yield _key(pygame.K_h)
        seen.append((ui().help_panel.visible, ui().inventory_panel.visible))
        yield _mouse_event(ui(), 1, ui().help_panel.tab_rect(3).center)
        yield _mouse_event(ui(), 3, ui().help_panel.rect.center)
        seen.append((ui().help_panel.page, ui()._context_menu_visible))
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=-1)]
        yield []
        seen.append((ui().help_panel.page, ui().camera.zoom))
        yield _key(pygame.K_ESCAPE)
        yield []
        seen.append(ui().help_panel.visible)
        yield _mouse_event(ui(), 1, ui().help_button.rect.center)
        yield []
        seen.append(ui().help_panel.visible)
        yield _key(pygame.K_t)
        yield []
        seen.append((ui().help_panel.visible, ui().research_panel.visible))
        yield _key(pygame.K_h)
        # Cliquer à côté du panneau le ferme
        yield _mouse_event(ui(), 1, (ui().help_panel.rect.x - 3, ui().help_panel.rect.centery))
        yield []
        seen.append(ui().help_panel.visible)

    _play([Game()], frames(), lambda manager: managers or managers.append(manager))
    assert seen == [(True, False), (3, False), (4, 1.0), False, True, (False, True), False], seen


def help_figures_follow_the_configuration():
    """Un chiffre rééquilibré dans config.py change aussitôt dans l'aide."""
    game = Game()
    before = str(help_pages(game.state))
    original = gc.CITY_STORAGE, gc.GIFT_GOLD
    gc.CITY_STORAGE, gc.GIFT_GOLD = 4321, 8765
    try:
        after = str(help_pages(game.state))
    finally:
        gc.CITY_STORAGE, gc.GIFT_GOLD = original
    assert "8765" in after and "8765" not in before
    assert "4321" in after or "4 321" in after
    assert "{" not in "".join(p.title for p in help_pages(None))
    # La mer se traverse : le coût d'une tuile d'eau et qui y passe son tour
    assert "eau 2" in before and "archer et artillerie" in before and "50 % de sa force" in before


class _FastClock:
    """Horloge du jeu qui n'attend pas : chaque image dure un soixantième de seconde."""

    def tick(self, fps=60):
        return 1000 / fps


pygame.time.Clock = _FastClock


@contextmanager
def _window(size=(888, 500), scale=1):
    """Ouvre le jeu dans une fenêtre de cette taille, à cette échelle."""
    original, path = Display._open, preference_path("scale")
    Display._open = lambda self, _: pygame.display.set_mode(size)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(str(float(scale)), encoding="utf-8")
    try:
        yield
    finally:
        Display._open = original
        path.unlink()


@contextmanager
def _held(*keys):
    """Ces touches restent enfoncées."""
    original, pressed = pygame.key.get_pressed, defaultdict(bool, dict.fromkeys(keys, True))
    pygame.key.get_pressed = lambda: pressed
    try:
        yield
    finally:
        pygame.key.get_pressed = original


class Pupil:
    """Joueur qui découvre le jeu : il ne fait que ce que les flèches et les cadres lui montrent."""

    def __init__(self):
        self.ui = None
        self.seen = []  # étapes affichées, dans l'ordre

    @property
    def guide(self):
        return self.ui.tutorial

    @property
    def step(self):
        return self.guide.tutorial.step

    @property
    def state(self):
        return self.ui.game_engine.state

    def watch(self, ui):
        """Avant chaque image : note l'étape et vérifie que la carte ne cache rien d'utile."""
        self.ui = ui
        guide = ui.tutorial
        if not guide.active or guide.rect.width == 0:
            return
        if not self.seen or self.seen[-1] != self.step.id:
            self.seen.append(self.step.id)
        if guide.compact:
            busy = guide._open_panel or ui.menu_rect() is not None or ui.diplomacy.dialog.visible
            assert guide.strip() and (busy or ui.marches.rect.width), self.step.id
            return
        area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, ui.screen_width - gc.SIDEBAR_WIDTH,
                           ui.screen_height - gc.STATUS_H)
        assert area.contains(guide.rect), (self.step.id, guide.rect)
        shown = [ui.next_turn_button.rect, ui.quit_button.rect, ui.help_button.rect,
                 ui.diplomacy_button.rect, ui.victory_button.rect, ui._turn_indicator_rect(), ui.menu_rect(),
                 guide.button_rect(), *(p.rect for p in ui.big_panels() if p.visible)]
        assert guide.rect.collidelist([rect for rect in shown if rect]) == -1, (
            self.step.id, guide.rect, [r for r in shown if r and guide.rect.colliderect(r)],
            guide.button_rect(), guide._open_panel)
        for tile_id in guide._pointer.tiles:
            tile = self.state.map.tiles[tile_id]
            assert not guide.rect.collidepoint(_tile_pos(ui, tile)), self.step.id

    def click(self, rect, button=1):
        yield _mouse_event(self.ui, button, rect.center)
        yield from self.wait()

    def click_tile(self, tile_id, button=1):
        pos = _tile_pos(self.ui, self.state.map.tiles[tile_id])
        assert not self.ui.is_mouse_over_ui(pos), (self.step.id, tile_id, pos)
        yield _mouse_event(self.ui, button, pos)
        yield from self.wait()

    def press(self, key):
        yield _key(key)
        yield from self.wait()

    @staticmethod
    def wait(frames=3):
        for _ in range(frames):
            yield []

    def look_around(self):
        with _held(pygame.K_d, pygame.K_s):
            yield from self.wait(4)
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=1)]
        yield from self.wait(40)  # la vue glisse encore

    def act(self):
        """Un geste, celui que montre l'étape."""
        guide, step, rect = self.guide, self.step, self.guide.button_rect()
        pointer = guide._pointer
        if step.id == "camera":
            yield from self.look_around()
        elif guide.compact and not step.goals:
            yield from self.press(pygame.K_ESCAPE)
        elif not step.goals:
            yield from self.click(guide.next_button.rect)
        elif rect is not None:
            yield from self.click(rect)
        elif guide._open_panel:
            yield from self.press(pygame.K_ESCAPE)
        else:
            assert pointer.tiles, (step.id, pointer)
            yield from self.click_tile(pointer.tiles[0], 3 if step.menu else 1)

    def until(self, step_id):
        """Joue jusqu'à voir cette étape."""
        for _ in range(200):
            if self.step.id == step_id:
                return
            if self.guide.tutorial.is_done:  # féliciter dure un moment, Entrée l'abrège
                yield from self.press(pygame.K_RETURN)
            else:
                yield from self.act()
        raise AssertionError(f"bloqué à l'étape {self.step.id}")

    def skip_to(self, step_id):
        """Passe les étapes par leur bouton jusqu'à celle-ci."""
        for _ in STEPS:
            if self.step.id == step_id:
                return
            yield from self.click(self.guide.skip_button.rect)
        raise AssertionError(step_id)


def _number(n):
    """La touche d'un chapitre dans le menu."""
    return [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_0 + n, unicode=str(n))]


def _tutorial(frames, pupil, size=(888, 500), scale=1, chapter=1):
    """Ouvre ce chapitre depuis l'écran d'accueil, sans avancement mémorisé, et y joue."""
    preference_path("tutorial").unlink(missing_ok=True)
    with _window(size, scale):
        return _play(None, chain([_number(chapter)], frames), pupil.watch, start=pygame.K_t)


def whole_tutorial_by_following_the_arrows():
    """Du premier au dernier écran, en ne cliquant que ce qui est montré, puis la partie continue."""
    pupil = Pupil()

    def frames():
        yield from pupil.wait()
        yield from pupil.until("deplacement")
        yield from pupil.act()  # choisit la tuile bleue ; la suite arrive sans rien presser
        for _ in range(400):
            if pupil.step.id == "ville":
                break
            yield []
        yield from pupil.until("fin")
        yield from pupil.press(pygame.K_ESCAPE)  # l'aide, ouverte à l'étape précédente
        state = pupil.state
        assert len(state.get_cities_by_owner(PLAYER)) == 2 and state.turn < 25
        yield from pupil.press(pygame.K_RETURN)
        assert not pupil.guide.active and pupil.ui.game_engine.state is state
        rival = [(u.tile_id, u.unit_type) for u in state.units if u.owner == 1]
        turn = state.turn
        for _ in range(12):
            yield from pupil.press(pygame.K_SPACE)
        assert state.turn > turn
        assert [(u.tile_id, u.unit_type) for u in state.units if u.owner == 1] != rival

    _tutorial(frames(), pupil)
    assert pupil.seen == [step.id for step in STEPS]


def tutorial_in_any_order_and_skipping():
    """Agir avant l'heure, passer des étapes et perdre ses troupes ne bloque jamais."""
    pupil, hints = Pupil(), {}

    def frames():
        yield from pupil.wait()
        # Tout de suite, sans lire : fonder, chercher, finir le tour
        state, engine = pupil.state, pupil.ui.game_engine
        colon = next(u for u in state.units if u.owner == PLAYER)
        yield from pupil.click_tile(colon.tile_id, 3)
        yield from pupil.click(pupil.ui.menu_entry_rect(lambda action, _: action == "found_city"))
        yield from pupil.press(pygame.K_t)
        yield from pupil.click(pupil.ui.research_panel.card_rect("agriculture"))
        yield from pupil.press(pygame.K_ESCAPE)
        for _ in range(3):
            yield from pupil.press(pygame.K_SPACE)
        assert capital(state) and state.turn >= 2 and pupil.step.id == "bienvenue"
        yield from pupil.press(pygame.K_RETURN)
        yield from pupil.click(pupil.guide.skip_button.rect)
        assert pupil.step.id == "ville" and pupil.guide.tutorial.done_before
        hints["ville"] = pupil.guide._hint()
        yield from pupil.press(pygame.K_RETURN)
        assert pupil.step.id == "batiment"
        # Vider les réserves ne prive pas de l'étape
        for city in state.get_cities_by_owner(PLAYER):
            city.stock.update(dict.fromkeys(city.stock, 0))
        yield from pupil.until("recherche")
        yield from pupil.press(pygame.K_RETURN)
        assert pupil.step.id == "recrutement"
        yield from pupil.skip_to("zone")
        for unit in [u for u in state.units if u.owner == PLAYER]:
            engine.remove_unit(unit)
        yield from pupil.press(pygame.K_SPACE)
        yield from pupil.until("ravitaillement")
        yield from pupil.skip_to("fin")
        assert len(state.get_cities_by_owner(PLAYER)) == 2

    _tutorial(frames(), pupil)
    assert hints == {"ville": "Déjà fait !"}
    # Les gestes devenus inutiles ne sont pas montrés
    assert not {"selection", "deplacement", "fin_du_tour"} & set(pupil.seen)


def leaving_the_tutorial():
    """Quitter se confirme ; l'accueil relance le tutoriel ou une partie, sans rien en garder."""
    pupil, game = Pupil(), Game()
    seen = []

    def frames():
        yield from pupil.wait()
        engine = pupil.ui.game_engine
        yield from pupil.click(pupil.guide.leave_button.rect)
        assert pupil.guide.leaving
        yield from pupil.press(pygame.K_ESCAPE)
        assert pupil.guide.active and not pupil.guide.leaving
        yield from pupil.press(pygame.K_RETURN)
        assert pupil.step.id == "camera"
        yield from pupil.click(pupil.guide.leave_button.rect)
        yield from pupil.click(pupil.guide.home_button.rect)
        yield _key(pygame.K_t)  # on est à l'accueil
        yield _number(1)
        yield from pupil.wait()
        # Le chapitre reprend à l'étape où on l'a laissé, sur une partie neuve
        assert pupil.step.id == "camera" and pupil.ui.game_engine is not engine
        yield from pupil.click(pupil.guide.leave_button.rect)
        yield from pupil.click(pupil.guide.home_button.rect)
        yield _key(pygame.K_RETURN)
        yield from pupil.wait()
        seen.append((pupil.ui.game_engine is game.engine, pupil.guide.active))
        yield from pupil.press(pygame.K_RETURN)

    preference_path("tutorial").unlink(missing_ok=True)
    with _window():
        _play([game], chain([_number(1)], frames()), pupil.watch, start=pygame.K_t)
    assert seen == [(True, False)]


def function_keys_during_the_tutorial():
    """F1 et F5 sont refusées, R recommence, F9 quitte pour la sauvegarde, F6 fige les flèches."""
    pupil, next_game = Pupil(), Game()
    hotseat = main._setup_game(5, replace(SETTINGS, humans=2))[0]
    quick = main.SAVES / QUICK_FILE

    def news():
        return [text for text, _ in pupil.ui.notifications.messages]

    def frames():
        yield from pupil.wait()
        engine = pupil.ui.game_engine
        yield from pupil.press(pygame.K_RETURN)
        yield from pupil.press(pygame.K_F5)
        assert not quick.exists() and any("sauvegarde" in text for text in news())
        yield from pupil.press(pygame.K_F1)
        assert pupil.ui.view_mode is ViewMode.PLAYER
        yield from pupil.press(pygame.K_F9)  # aucune sauvegarde : rien ne change
        assert pupil.step.id == "camera" and pupil.ui.game_engine is engine
        assert any("Aucune sauvegarde" in text for text in news())
        yield from pupil.press(pygame.K_F6)
        assert not pupil.ui.renderer.animator.enabled
        yield from pupil.until("ville")  # tout se valide aussi sans animation
        pupil.guide._pulse = 0.3
        assert pupil.guide._wave() == 0
        yield from pupil.press(pygame.K_F6)
        yield from pupil.press(pygame.K_r)
        assert pupil.step.id == "bienvenue" and pupil.ui.game_engine is not engine
        assert not pupil.ui.game_engine.state.get_cities_by_owner(PLAYER)
        # Finir, sauver et relancer : la partie est alors comme les autres
        yield from pupil.click(pupil.guide.leave_button.rect)
        yield from pupil.press(pygame.K_RETURN)
        assert not pupil.guide.active
        yield from pupil.press(pygame.K_F5)
        assert load_game(quick).turn == pupil.state.turn
        # Le voisin réveillé n'a encore rien fait : il n'y a rien à perdre, R ne demande rien
        yield from pupil.press(pygame.K_r)
        assert pupil.ui.game_engine is next_game.engine and not pupil.guide.active

    def loading():
        yield from pupil.wait()
        save_game(hotseat, quick)
        yield from pupil.press(pygame.K_F9)
        assert not pupil.guide.active and pupil.state.human_ids == hotseat.human_ids
        assert pupil.ui.handoff.visible  # partie à deux : elle demande qui joue

    quick.unlink(missing_ok=True)
    preference_path("tutorial").unlink(missing_ok=True)
    with _window():
        _play([next_game], chain([_number(1)], frames()), pupil.watch, start=pygame.K_t)
    _tutorial(loading(), pupil)


def tutorial_fits_every_window():
    """De la plus petite fenêtre à la 4K agrandie, la carte ne cache rien (voir Pupil.watch)."""
    for size, scale in (((1366, 768), 1.5), ((1920, 1080), 1), ((3840, 2160), 3)):
        pupil = Pupil()

        def frames():
            yield from pupil.wait()
            for _ in STEPS:
                if pupil.step.menu:
                    yield from pupil.click_tile(pupil.guide._pointer.tiles[0], 3)
                    yield from pupil.press(pygame.K_ESCAPE)
                if pupil.step.panel:
                    yield from pupil.click(pupil.guide.button_rect())
                    yield from pupil.press(pygame.K_ESCAPE)
                if pupil.step.id != "fin":
                    yield from pupil.click(pupil.guide.skip_button.rect)

        _tutorial(frames(), pupil, size, scale)
        assert pupil.seen[-1] == "fin", (size, pupil.seen)


def ordinary_games_know_nothing_of_the_tutorial():
    """Hors du tutoriel : hasard habituel, aucun guide, et Entrée ne fait rien."""
    game, pupil = Game(), Pupil()

    def frames():
        yield from pupil.press(pygame.K_RETURN)
        assert not pupil.guide.active and not pupil.ui.renderer.guide_tiles
        assert not pupil.guide.strip() and not pupil.guide.contains((400, 300))
        bounds = (222, 12, 600, 400)
        assert pupil.guide.message_bounds(bounds) == bounds

    _play([game], frames(), pupil.watch)
    assert game.engine.events.rng is game.engine.state.rng


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        help_fits_every_window,
        help_opens_from_the_keyboard_and_the_button,
        help_figures_follow_the_configuration,
        whole_tutorial_by_following_the_arrows,
        tutorial_in_any_order_and_skipping,
        leaving_the_tutorial,
        function_keys_during_the_tutorial,
        tutorial_fits_every_window,
        ordinary_games_know_nothing_of_the_tutorial,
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
