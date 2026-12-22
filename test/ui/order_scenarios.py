"""Scénarios de la souris sur la carte et des ordres de marche, dans la vraie boucle de jeu.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/order_scenarios.py [nom_du_scenario]
"""
import sys
import traceback
from contextlib import contextmanager

# Prépare aussi l'environnement
from guide_scenarios import _window
from ui_scenarios import Game, _key, _play, _tile_pos

import pygame

from ui.camera import screen_to_world
from ui.ui_utils import compute_tile_size


@contextmanager
def _modifier(keys):
    """Ctrl ou Maj reste enfoncée."""
    original = pygame.key.get_mods
    pygame.key.get_mods = lambda: keys
    try:
        yield
    finally:
        pygame.key.get_mods = original


class Hand:
    """Joueur à la souris : chaque méthode rend des images de la boucle de jeu."""

    def __init__(self):
        self.ui = None

    def watch(self, ui):
        self.ui = ui

    @property
    def engine(self):
        return self.ui.game_engine

    @property
    def state(self):
        return self.engine.state

    @property
    def camera(self):
        return self.ui.camera

    def pos(self, tile_id):
        return _tile_pos(self.ui, self.state.map.tiles[tile_id])

    def event(self, kind, pos, **attributes):
        """Entrée à une position de l'interface, convertie en position dans la fenêtre."""
        size = pygame.display.get_window_size()
        shown = self.ui.screen_width, self.ui.screen_height
        pos = [round((p + 0.5) * w / n) for p, w, n in zip(pos, size, shown)]
        return [pygame.event.Event(kind, pos=pos, **attributes)]

    def press(self, pos):
        yield self.event(pygame.MOUSEBUTTONDOWN, pos, button=1)

    def release(self, pos):
        yield self.event(pygame.MOUSEBUTTONUP, pos, button=1)
        yield []

    def glide(self, *points):
        for pos in points:
            yield self.event(pygame.MOUSEMOTION, pos)
        yield []

    def drag(self, start, *points):
        yield from self.press(start)
        yield from self.glide(*points)
        yield from self.release(points[-1])

    def click(self, pos):
        yield from self.press(pos)
        yield from self.release(pos)

    def cell(self, pos):
        """Point de la carte affiché sous cette position, en cellules."""
        camera = self.camera
        size = compute_tile_size(self.ui.screen_width, self.ui.screen_height, self.state.map)
        x, y = screen_to_world(*pos, camera.x, camera.y, camera.zoom)
        return x / size, y / size

    def view(self):
        return self.camera.x, self.camera.y, self.camera.zoom


def _close(a, b, tolerance):
    return all(abs(p - q) <= tolerance for p, q in zip(a, b))


def dragging_the_map_keeps_the_point_under_the_cursor():
    """À tout zoom et à toute échelle, molette comprise, sans action de jeu au relâchement."""
    for size, scale in (((888, 500), 1), ((1920, 1080), 1.5), ((3840, 2160), 3)):
        hand, game = Hand(), Game()

        def frames():
            yield []
            colon = hand.state.units[0]
            for zoom in (2.0, 5.5):
                hand.ui._center_on_tile(colon.tile_id, zoom)
                yield []
                start = hand.pos(colon.tile_id)
                grabbed, before = hand.cell(start), hand.view()
                goal = start[0] - 60, start[1] - 45
                with _modifier(pygame.KMOD_LCTRL):
                    yield from hand.press(start)
                    yield from hand.glide((start[0] - 20, start[1] - 9), goal)
                    # À un pixel de la fenêtre près
                    assert _close(hand.cell(goal), grabbed, 0.6), (size, zoom, hand.cell(goal), grabbed)
                    assert hand.view() != before and hand.ui.hovered_tile is None
                    yield from hand.release(goal)
                assert hand.camera.dx == hand.camera.dy == 0 and not hand.camera.held
                assert hand.ui.selected_unit is None  # le colon était sous le curseur
                view = hand.view()
                yield from hand.glide((400, 200), (500, 300))
                assert hand.view() == view  # le bouton est relâché
                with _modifier(pygame.KMOD_LCTRL):  # sans bouger, rien non plus
                    yield from hand.click(hand.pos(colon.tile_id))
                assert hand.ui.selected_unit is None and hand.view() == view
                # Loin au-delà du bord, la vue s'arrête à celui de la carte
                with _modifier(pygame.KMOD_LCTRL):
                    yield from hand.drag((400, 200), (9000, 9000))
                assert hand.view()[:2] == (0, 0)

        with _window(size, scale):
            _play([game], frames(), hand.watch)


def gestures_end_cleanly():
    """Panneau, fin de tour, perte de la fenêtre, Échap : le relâchement ne fait plus rien."""
    hand, game = Hand(), Game()

    def frames():
        yield []
        hand.ui._center_on_tile(hand.state.units[0].tile_id, 4.0)
        yield []
        here = hand.pos(hand.state.units[0].tile_id)
        there = here[0] + 30, here[1] + 30
        # Commencé sur l'interface, un glissé ne fait rien sur la carte
        yield from hand.drag(hand.ui.next_turn_button.rect.center, there, here)
        assert hand.ui.selected_unit is None and hand.state.turn == 0
        yield from hand.drag((40, 300), there, here)
        assert hand.ui.selected_unit is None
        for stop in (
            _key(pygame.K_i), _key(pygame.K_ESCAPE), _key(pygame.K_SPACE),
            [pygame.event.Event(pygame.WINDOWFOCUSLOST)],
        ):
            with _modifier(pygame.KMOD_LCTRL):
                yield from hand.press(here)
                yield from hand.glide(there)
                assert hand.ui.map_mouse.active
                yield stop
                yield []
                assert not hand.ui.map_mouse.active
                view = hand.view()
                yield from hand.glide((300, 100))
                assert hand.view() == view
                yield from hand.release(here)
            if getattr(stop[0], "key", None) != pygame.K_SPACE:  # Espace montre le colon oublié
                assert hand.ui.selected_unit is None
            hand.ui.close_panel()
            if hand.ui.selected_unit is not None:  # sinon, Échap ouvrirait le menu pause
                yield _key(pygame.K_ESCAPE)
            yield []
        # Relâché sur « Quitter » : le jeu continue
        with _modifier(pygame.KMOD_LCTRL):
            yield from hand.drag(here, there, hand.ui.quit_button.rect.center)
        hand.ui._center_on_tile(hand.state.units[0].tile_id, 4.0)
        yield []
        here = hand.pos(hand.state.units[0].tile_id)
        yield from hand.click(here)
        assert hand.ui.selected_unit is hand.state.units[0]  # le simple clic marche toujours
        done.append(True)

    done = []
    _play([game], frames(), hand.watch)
    assert done


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        dragging_the_map_keeps_the_point_under_the_cursor,
        gestures_end_cleanly,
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
