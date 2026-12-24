"""Scénarios des chapitres du tutoriel : chacun joué de bout en bout, puis en s'en écartant.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/chapter_scenarios.py [nom_du_scenario]
"""
import sys
import traceback
from contextlib import contextmanager

# Prépare aussi l'environnement
from guide_scenarios import Pupil, _number, _tutorial, _window
from ui_scenarios import _key, _play, _tile_pos

import pygame

from core.tutorial.chapters import CHAPTERS
from core.tutorial.stage import PLAYER
from ui import main, tutorial_save
from ui.scale import preference_path
from world.unit import UnitType

_RANKS = {chapter.id: i + 1 for i, chapter in enumerate(CHAPTERS)}


@contextmanager
def _shift():
    original = pygame.key.get_mods
    pygame.key.get_mods = lambda: pygame.KMOD_SHIFT
    try:
        yield
    finally:
        pygame.key.get_mods = original


class Student(Pupil):
    """Élève des chapitres : il fait les gestes que montrent cadres et flèches."""

    def shift_click(self, tile_id):
        with _shift():
            yield from self.click_tile(tile_id)

    def drag(self, tile_ids):
        """Un rectangle de souris autour de ces tuiles."""
        spots = [_tile_pos(self.ui, self.state.map.tiles[t]) for t in tile_ids]
        size = pygame.display.get_window_size()

        def event(kind, pos, **more):
            pos = [round((p + 0.5) * w / n)
                   for p, w, n in zip(pos, size, (self.ui.screen_width, self.ui.screen_height))]
            return [pygame.event.Event(kind, pos=pos, **more)]

        start = min(x for x, _ in spots) - 14, min(y for _, y in spots) - 14
        end = max(x for x, _ in spots) + 14, max(y for _, y in spots) + 14
        yield event(pygame.MOUSEBUTTONDOWN, start, button=1)
        yield event(pygame.MOUSEMOTION, end, rel=(0, 0), buttons=(1, 0, 0))
        yield event(pygame.MOUSEBUTTONUP, end, button=1)
        yield from self.wait()

    def minimap(self):
        size = pygame.display.get_window_size()
        pos = [round((p + 0.5) * w / n) for p, w, n in zip(
            self.ui.minimap.rect.center, size, (self.ui.screen_width, self.ui.screen_height))]
        yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos)]
        yield [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos)]
        yield from self.wait()

    def _own_tiles(self, tiles) -> list:
        """Tuiles désignées qui portent une de mes unités pas encore choisie."""
        chosen = self.ui.marches.selector.chosen
        return [t for t in tiles if any(u.owner == PLAYER and u not in chosen
                                        for u in self.state.map.tiles[t].units)]

    def act(self):
        guide, step = self.guide, self.step
        pointer, rect = guide._pointer, guide.button_rect()
        chosen = self.ui.marches.selector.chosen
        if self.ui.diplomacy.dialog.visible:
            yield from (self.click(rect) if rect else self.press(pygame.K_RETURN))
        elif rect is not None:
            yield from (self.minimap() if step.id == "minicarte" else self.click(rect))
        elif not step.goals:
            yield from (self.press(pygame.K_ESCAPE) if guide.compact
                        else self.click(guide.next_button.rect))
        elif guide._open_panel:
            yield from self.press(pygame.K_ESCAPE)
        elif pointer.hint == "deselect":
            yield from self.press(pygame.K_ESCAPE)
        elif step.id in ("groupe", "marche", "assaut", "general", "reprendre") and self._own_tiles(pointer.tiles):
            yield from self.shift_click(self._own_tiles(pointer.tiles)[0])
        else:
            assert pointer.tiles, (step.id, pointer, rect)
            yield from self.click_tile(pointer.tiles[0], 3 if step.menu else 1)

    def until(self, step_id):
        for _ in range(120):
            if self.step.id == step_id:
                return
            if self.guide.tutorial.is_done:
                yield from self.press(pygame.K_RETURN)
            else:
                yield from self.act()
        raise AssertionError(f"bloqué à l'étape {self.step.id} : {self.guide._pointer}, "
                             f"{self.guide.tutorial.goals}")

    def skip_to(self, step_id):
        for _ in self.guide.tutorial.steps:
            if self.step.id == step_id:
                return
            if self.guide._open_panel or self.guide.compact:  # la carte est cachée
                yield from self.press(pygame.K_ESCAPE)
            yield from self.click(self.guide.skip_button.rect)
        raise AssertionError(step_id)


def _play_through(chapter_id, size=(1280, 720), scale=1):
    """Le chapitre entier en suivant ce qui est montré : toutes les étapes, dans l'ordre."""
    student = Student()

    def frames():
        yield from student.wait()
        yield from student.until("fin")

    _tutorial(frames(), student, size, scale, _RANKS[chapter_id])
    chapter = CHAPTERS[_RANKS[chapter_id] - 1]
    assert student.seen == [step.id for step in chapter.steps], student.seen
    assert chapter_id in tutorial_save.read()["done"]
    return student


def the_war_chapter_can_be_played_through():
    student = _play_through("armees")
    state = student.state
    assert any(u.owner == PLAYER and u.unit_type is UnitType.PHALANX for u in state.units)
    assert any(c.name == "Fort-Grognon" and c.owner == PLAYER for c in state.cities)


def the_diplomacy_chapter_can_be_played_through():
    _play_through("diplomatie")


def the_characters_chapter_can_be_played_through():
    _play_through("personnages")


def the_realm_chapter_can_be_played_through():
    _play_through("royaume")


def chapters_in_a_small_window():
    """En 888x500, les panneaux prennent la place : on les fait défiler et le guide suit."""
    for chapter in CHAPTERS[1:]:
        _play_through(chapter.id, (888, 500))


def chapters_on_a_large_screen():
    for chapter in CHAPTERS[1:]:
        _play_through(chapter.id, (3840, 2160), 3)


def every_step_of_every_chapter_can_be_skipped():
    for chapter in CHAPTERS[1:]:
        student = Student()

        def frames():
            yield from student.wait()
            yield from student.skip_to("fin")

        _tutorial(frames(), student, chapter=_RANKS[chapter.id])
        assert student.seen == [step.id for step in chapter.steps], (chapter.id, student.seen)


def lost_units_and_lost_cities_are_replaced():
    """Perdre ses troupes, laisser tomber sa ville ou finir des tours pour rien ne bloque pas."""
    student = Student()

    def frames():
        yield from student.wait()
        engine = student.ui.game_engine

        def disarm():
            for unit in [u for u in student.state.units if u.owner == PLAYER]:
                engine.remove_unit(unit)

        for step_id in ("marche", "assaut", "occupation", "delivrance", "phalange"):
            yield from student.skip_to(step_id)
            disarm()
            yield from student.press(pygame.K_SPACE)
            yield from student.press(pygame.K_SPACE)
            assert student.step.id == step_id, (step_id, student.step.id)
            if step_id == "delivrance":
                # Deux tours sans rien faire : la ville tombe, puis elle est rendue et réassiégée
                for _ in range(4):
                    yield from student.press(pygame.K_SPACE)
                assert student.step.id == step_id
            following = student.guide.tutorial.steps[student.guide.tutorial.index + 1].id
            yield from student.until(following)

    _tutorial(frames(), student, chapter=_RANKS["armees"])


def a_chapter_resumes_where_it_was_left():
    """Quitter garde l'étape ; le menu propose de reprendre, ou de repartir du début."""
    student = Student()

    def frames():
        yield from student.wait()
        yield from student.until("accord")
        yield from student.click(student.guide.leave_button.rect)
        yield from student.click(student.guide.home_button.rect)
        yield _key(pygame.K_t)
        yield _number(_RANKS["diplomatie"])
        yield from student.wait()
        assert student.step.id == "accord" and student.guide.chapter_id == "diplomatie"
        yield from student.until("echange")
        yield from student.press(pygame.K_r)  # recommencer : depuis le début
        assert student.step.id == "relations"
        assert "diplomatie" not in tutorial_save.read()["at"]
        yield from student.until("fin")
        # La dernière étape ramène au menu des chapitres
        yield from student.press(pygame.K_ESCAPE)  # la diplomatie, restée ouverte
        yield from student.click(student.guide.home_button.rect)
        yield _number(_RANKS["royaume"])
        yield from student.wait()
        assert student.guide.chapter_id == "royaume" and student.step.id == "revolte"

    _tutorial(frames(), student, chapter=_RANKS["diplomatie"])


def the_chapter_menu_works_with_the_mouse():
    """Ouvrir, fermer, choisir une ligne, et « Depuis le début » pour un chapitre commencé."""
    preference_path("tutorial").unlink(missing_ok=True)
    tutorial_save.record("armees", 3, False)
    screens, student = [], Student()
    original = main.StartScreen

    def spy(*args):
        screens.append(original(*args))
        return screens[-1]

    def click(rect):
        return lambda: [pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=rect().center)]

    def frames():
        menu = screens[0].chapters
        yield []
        assert menu.visible
        yield click(lambda: menu.back.rect)()
        yield []
        assert not menu.visible
        yield click(lambda: screens[0].tutorial_button.rect)()
        yield []
        yield []
        assert menu.visible and menu.resume_step(1) == 3
        yield click(lambda: menu.again[1].rect)()
        yield from student.wait()
        assert student.guide.chapter_id == "armees" and student.step.id == "groupe"

    main.StartScreen = spy
    try:
        with _window((1280, 720)):
            _play(None, frames(), student.watch, start=pygame.K_t)
    finally:
        main.StartScreen = original
        preference_path("tutorial").unlink(missing_ok=True)


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        the_war_chapter_can_be_played_through,
        the_diplomacy_chapter_can_be_played_through,
        the_characters_chapter_can_be_played_through,
        the_realm_chapter_can_be_played_through,
        chapters_in_a_small_window,
        chapters_on_a_large_screen,
        every_step_of_every_chapter_can_be_skipped,
        lost_units_and_lost_cities_are_replaced,
        a_chapter_resumes_where_it_was_left,
        the_chapter_menu_works_with_the_mouse,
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
