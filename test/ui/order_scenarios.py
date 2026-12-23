"""Scénarios de la souris sur la carte et des ordres de marche, dans la vraie boucle de jeu.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/order_scenarios.py [nom_du_scenario]
"""
import os
import shutil
import sys
import tempfile
import traceback
from contextlib import contextmanager

# Prépare aussi l'environnement
from guide_scenarios import Pupil, _window
from ui_scenarios import Game, _hotseat_game, _key, _play, _tile_pos

import pygame

from core.placement import hop_distances
from core.relations import Status
from ui import march_desk
from ui.camera import screen_to_world
from ui.ui_utils import compute_tile_size
from world.kingdom import Kingdom
from world.unit import UnitType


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
        while self.ui.marches._sending is not None:  # un ordre long à calculer part plus tard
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


def _troop(game, count, kinds=(UnitType.SOLDIER, UnitType.ARCHER)):
    """Pose des unités du joueur sur les terres les plus proches de son colon, sur la même île."""
    game_map, start = game.state.map, game.state.units[0].tile_id
    hops = hop_distances(game_map, (start,), 99, lambda t: not game_map.tiles[t].is_water())
    near = sorted((t for t in game.free_land_tiles() if t.id in hops), key=lambda t: (hops[t.id], t.id))
    return [
        game.engine.spawn_unit(kinds[i % len(kinds)], tile.id, 0)
        for i, tile in enumerate(near[:count])
    ]


def _around(hand, units, margin=12):
    """Deux coins opposés d'un rectangle qui contient ces unités."""
    points = [hand.pos(unit.tile_id) for unit in units]
    xs, ys = zip(*points)
    return (min(xs) - margin, min(ys) - margin), (max(xs) + margin, max(ys) + margin)


def a_rectangle_selects_units():
    """Seulement les siennes et celles que l'on voit ; Maj complète, Échap oublie."""
    hand, game, done = Hand(), Game(), []
    troop = _troop(game, 6)
    foe = game.engine.spawn_unit(UnitType.SOLDIER, game.free_land_tiles()[0].id, 1)

    def frames():
        yield []
        selector, colon = hand.ui.marches.selector, hand.state.units[0]
        hand.ui._center_on_tile(colon.tile_id, 1.6)
        yield []
        hand.ui.renderer.show_minimap = False  # un geste commencé sur elle déplacerait la vue
        first, last = _around(hand, [colon, *troop])
        for start, end in ((first, last), (last, first)):  # dans les deux sens
            yield from hand.press(start)
            yield from hand.glide((start[0] + 3, start[1]))
            assert hand.ui.map_mouse.box is None  # encore un simple clic
            yield from hand.glide(end)
            assert hand.ui.map_mouse.box and hand.ui.renderer.framed_units >= {colon, *troop}
            assert not selector.group or start == last  # rien avant de relâcher
            yield from hand.release(end)
            assert set(selector.group) == {colon, *troop} and foe not in selector.group
            assert selector.selected_unit is None and hand.ui.selected_unit is None
            assert hand.ui.marches.rect.width
        yield _key(pygame.K_ESCAPE)
        yield []
        assert not selector.chosen and not hand.ui.marches.rect.width
        assert not hand.ui.renderer.framed_units
        # Un rectangle d'une seule unité donne la sélection ordinaire
        yield from hand.drag(*_around(hand, [colon], 4))
        assert selector.selected_unit is colon and selector.reachable_tiles
        with _modifier(pygame.KMOD_LSHIFT):
            yield from hand.click(hand.pos(troop[0].tile_id))
            assert selector.group == [colon, troop[0]]
            yield from hand.click(hand.pos(troop[1].tile_id))
            yield from hand.click(hand.pos(colon.tile_id))
            assert selector.group == troop[:2]
            yield from hand.drag(*_around(hand, [colon], 4))
            assert selector.group == [*troop[:2], colon]
        # Un rectangle vide désélectionne, et celui qui finit sur l'interface s'y arrête
        corner = hand.ui.map_area().right - 230, 100
        yield from hand.drag((corner[0], 80), corner[:1] + (110,))
        far = hand.ui.map_area().topleft
        yield from hand.drag(last, (first[0], last[1] - 20), (5, first[1]), far)
        assert colon in selector.group
        before = [(u.tile_id, u.hp) for u in hand.state.units]
        yield from hand.drag(last, (20, 20))  # relâché sur la barre latérale
        assert selector.group and before == [(u.tile_id, u.hp) for u in hand.state.units]
        # Au bord de la carte, une unité cachée sous la barre latérale n'est pas prise
        hand.camera.zoom = 6.0
        hand.camera.x = colon_x(hand, colon) + 200 / 6.0
        yield []
        assert hand.pos(colon.tile_id)[0] < hand.ui.map_area().left - 100
        yield from hand.drag((500, 350), (3, 3))
        assert colon not in selector.chosen
        done.append(True)

    def colon_x(hand, colon):
        size = compute_tile_size(hand.ui.screen_width, hand.ui.screen_height, hand.state.map)
        return hand.state.map.tiles[colon.tile_id].center[0] * size

    _play([game], frames(), hand.watch)
    assert done


def _far_goal(hand, unit, turns=3, stop=lambda tile_id: True):
    """Tuile libre à terre, visible à l'écran, à ce nombre de tours au moins.

    `stop` : condition sur la tuile où finira le premier tour.
    """
    state = hand.state
    for tile in sorted(state.map.tiles.values(), key=lambda t: -state.map.dist(unit.tile_id, t.id)):
        pos = hand.pos(tile.id)
        if tile.is_water() or tile.units or hand.ui.is_mouse_over_ui(pos):
            continue
        plan = hand.engine.orders.plan([unit], tile.id)
        if not plan.error and plan.turns >= turns and stop(plan.routes[unit].legs[0][-1]):
            return tile.id, plan.turns
    raise AssertionError("aucune destination lointaine")


def _peaceful_game():
    """Partie sans adversaire où tout est découvert, avec une recherche en cours."""
    game = Game()
    game.state.kingdoms = game.state.kingdoms[:1]
    game.state.discovered = (1 << len(game.state.map.tiles)) - 1
    game.engine.start_research(0, "forge")
    return game


def an_order_lasts_several_turns():
    """Trajet annoncé au survol, départ immédiat, suite à chaque fin de tour, annulation."""
    hand, game, done = Hand(), _peaceful_game(), []

    def frames():
        yield []
        ui, colon = hand.ui, hand.state.units[0]
        marches, orders = ui.marches, hand.engine.orders
        goal, turns = _far_goal(hand, colon)
        yield from hand.click(hand.pos(colon.tile_id))
        assert marches.selector.selected_unit is colon and not marches.rect.width
        with _pointing(hand, goal):
            for _ in range(40):
                yield []
            assert marches.preview.plan.turns == turns and ui.renderer.march_tiles == {goal}
            assert ui.tooltip.visible
            assert f"en {turns} tours" in marches.tooltip()[0].lines[0][0]
        origin = colon.tile_id
        yield from hand.click(hand.pos(goal))
        assert colon.tile_id != origin and orders.is_marching(colon)
        assert not marches.selector.chosen
        yield _key(pygame.K_SPACE)  # ne demande rien pour un colon qui suit un ordre
        yield []
        assert hand.state.turn == 1 and not ui._end_turn_warning
        before = colon.tile_id
        yield _key(pygame.K_SPACE)
        yield []
        assert hand.state.turn == 2 and colon.tile_id != before
        # La sélectionner montre son trajet ; X l'annule, et le colon redevient un oubli
        yield from hand.click(hand.pos(colon.tile_id))
        yield []
        assert marches.rect.width and list(marches.preview.routes) == [colon]
        assert marches._status([colon]).startswith("En marche : arrivée en")
        yield _key(pygame.K_x)
        yield []
        assert not hand.state.orders and marches.selector.selected_unit is colon
        yield _key(pygame.K_ESCAPE)
        yield _key(pygame.K_SPACE)
        yield []
        assert hand.state.turn == 2 and ui._end_turn_warning
        done.append(True)

    _play([game], frames(), hand.watch)
    assert done


@contextmanager
def _pointing(hand, tile_id):
    """La souris reste sur cette tuile."""
    original, size = pygame.mouse.get_pos, pygame.display.get_window_size()
    shown = hand.ui.screen_width, hand.ui.screen_height
    pos = tuple(round((p + 0.5) * w / n) for p, w, n in zip(hand.pos(tile_id), size, shown))
    pygame.mouse.get_pos = lambda: pos
    try:
        yield
    finally:
        pygame.mouse.get_pos = original


def a_group_spreads_out_and_halts():
    """Rectangle, clic, arrivée sur des tuiles différentes ; halte signalée, panneau et touches."""
    hand, game, done = Hand(), _peaceful_game(), []
    troop = _troop(game, 5)

    def frames():
        yield []
        ui, state = hand.ui, hand.state
        marches, orders, colon = ui.marches, hand.engine.orders, state.units[0]
        goal, _ = _far_goal(hand, troop[0])
        yield from hand.drag(*_around(hand, [colon, *troop]))
        assert len(marches.selector.group) == 6
        with _pointing(hand, goal):
            for _ in range(40):
                yield []
            assert len(ui.renderer.march_tiles) == 6 and goal in ui.renderer.march_tiles
        yield from hand.click(hand.pos(goal))
        assert not marches.selector.chosen and len(state.orders) >= 5
        # Une halte se voit sans rien sélectionner, et le panneau ne laisse rien passer
        halted = [u for u in state.units if orders.get(u)][:2]
        for unit in halted:
            orders.get(unit).halt = "foe"
        yield []
        assert marches.rect.width and marches.resume_button in marches._buttons
        yield from hand.click((marches.rect.right - 20, marches.rect.y + 12))
        assert marches.selector.group == halted
        yield from hand.click(marches.resume_button.rect.center)
        assert all(orders.is_marching(u) for u in halted) and not marches.selector.chosen
        for unit in halted:
            orders.get(unit).halt = "foe"
        yield _key(pygame.K_g)
        assert all(orders.is_marching(u) for u in halted)
        for _ in range(25):
            if state.orders:
                yield _key(pygame.K_SPACE)
                yield []
        ends = [u.tile_id for u in state.units]
        assert not state.orders and len(set(ends)) == 6 and goal in ends
        assert not any(state.map.tiles[t].is_water() for t in ends)
        done.append(True)

    _play([game], frames(), hand.watch)
    assert done


def _besiege(game, kinds, status):
    """Un soldat étranger entouré d'unités du joueur ; une dernière reste loin."""
    state, engine = game.state, game.engine
    free = {t.id for t in game.free_land_tiles()}
    spot = max(sorted(free), key=lambda t: len(state.map.tiles[t].neighbors & free))
    around = sorted(state.map.tiles[spot].neighbors & free)
    assert len(around) >= len(kinds)
    state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    foe = engine.spawn_unit(UnitType.SOLDIER, spot, 1)
    units = [engine.spawn_unit(kind, t, 0) for kind, t in zip(kinds, around)]
    hops = hop_distances(state.map, (spot,))
    empty = [t for t in free if not state.map.tiles[t].units]
    *_, camp, far = sorted(empty, key=lambda t: (hops.get(t, 0), t))
    assert hops[far] > 1
    units.append(engine.spawn_unit(UnitType.SOLDIER, far, 0))
    engine.spawn_unit(UnitType.COLON, camp, 1)  # sans colon ni ville, son royaume serait éliminé
    state.diplomacy.edit(0, 1).status = status
    state.diplomacy.met = {0: {1}, 1: {0}}
    return foe, units


def a_group_attacks_together():
    """Prévision au survol, une seule confirmation, arrêt à la chute de la cible, hors de portée."""
    hand, game, done = Hand(), Game(), []
    foe, units = _besiege(game, [UnitType.SOLDIER] * 3, Status.WAR)
    foe.hp = 40  # deux coups suffisent

    def frames():
        yield []
        ui, state = hand.ui, hand.state
        marches, dialog = ui.marches, ui.diplomacy.dialog
        ui._center_on_tile(foe.tile_id, 2.0)
        marches.select(units)
        before = [unit.tile_id for unit in units]
        with _pointing(hand, foe.tile_id):
            for _ in range(20):
                yield []
            texts = [text for text, _ in marches.tooltip()[0].lines]
            assert texts[0] == "Clic gauche : attaquer, 3 unités à portée"
            assert "2 coups : la cible tombe" in texts and "1 unité hors de portée" in texts
            assert marches.preview.plan is None  # la tuile n'est pas une destination
        yield from hand.click(hand.pos(foe.tile_id))
        assert dialog.visible and foe.hp == 40
        yield _key(pygame.K_ESCAPE)
        assert not dialog.visible and foe.hp == 40 and marches.selector.group == units
        yield from hand.click(hand.pos(foe.tile_id))
        yield _key(pygame.K_RETURN)
        yield []
        assert not dialog.visible and foe not in state.units  # une seule fenêtre
        assert sum(unit.unit_can_attack() for unit in units) == 2  # une à portée, et la lointaine
        assert before == [unit.tile_id for unit in units] and not state.orders
        assert marches.selector.group == units
        assert ui.renderer.animator.active and len(ui.renderer.damage_numbers) >= 2
        assert len({n["delay"] for n in ui.renderer.damage_numbers}) >= 2
        for _ in range(200):
            yield []
        assert not ui.renderer.animator.active and not ui.renderer.damage_numbers
        # Personne à portée : on le dit, rien ne bouge et rien n'est demandé
        far = hand.engine.spawn_unit(UnitType.SOLDIER, foe.tile_id, 1)
        ready = [unit for unit in units if unit.unit_can_attack()][-1:]
        spent = [unit for unit in units if not unit.unit_can_attack()]
        ui.renderer.clear_cache()
        marches.select(ready + spent)
        yield from hand.click(hand.pos(far.tile_id))
        assert not dialog.visible and far.hp == far.BASE_HP and not state.orders
        assert any("Aucune unité à portée" in text for text, _ in ui.notifications.messages)
        done.append(True)

    _play([game], frames(), hand.watch)
    assert done


def a_group_attack_may_declare_war():
    """En paix, la confirmation de guerre suffit ; un allié ne s'attaque pas."""
    for status in (Status.NEUTRAL, Status.ALLIANCE):
        hand, game, done = Hand(), Game(), []
        foe, units = _besiege(game, [UnitType.SOLDIER, UnitType.ARCHER], status)

        def frames():
            yield []
            ui, state = hand.ui, hand.state
            marches, dialog = ui.marches, ui.diplomacy.dialog
            ui._center_on_tile(foe.tile_id, 2.0)
            marches.select(units)
            yield []
            with _pointing(hand, foe.tile_id):
                yield []
                yield []
                line = marches.tooltip()[0].lines[0][0]
                assert ("déclarer la guerre" in line) is (status is Status.NEUTRAL)
                assert ("alliance" in line) is (status is Status.ALLIANCE)
            yield from hand.click(hand.pos(foe.tile_id))
            assert foe.hp == foe.BASE_HP and state.diplomacy.relation(0, 1).status is status
            assert dialog.visible is (status is Status.NEUTRAL)
            if dialog.visible:
                assert dialog._title.startswith("Guerre contre")
                assert any("2 coups" in text for text, *_ in dialog._lines)
                yield _key(pygame.K_RETURN)
                yield []
                assert not dialog.visible and foe.hp < foe.BASE_HP
                assert state.diplomacy.relation(0, 1).status is Status.WAR
                assert all(unit.has_attacked for unit in units[:2]) and not units[2].has_attacked
            else:
                assert any("alliance" in text for text, _ in ui.notifications.messages)
            done.append(True)

        _play([game], frames(), hand.watch)
        assert done


def an_unfinished_order_goes_before_the_next_input():
    """L'horaire n'est pas prêt au clic : il se finit avant toute autre entrée, sans rien perdre."""
    hand, game, done = Hand(), _peaceful_game(), []
    troop = _troop(game, 5)
    original = march_desk.work

    def frames():
        yield []
        marches = hand.ui.marches
        goal, _ = _far_goal(hand, troop[0])
        marches.select(troop)
        # Une machine si lente que rien n'est jamais prêt tant que rien ne presse
        march_desk.work = lambda job, seconds: (
            original(job, seconds) if seconds == float("inf") else (False, None))
        yield hand.event(pygame.MOUSEBUTTONDOWN, hand.pos(goal), button=1)
        yield hand.event(pygame.MOUSEBUTTONUP, hand.pos(goal), button=1)
        yield []
        assert marches._sending is not None and not hand.state.orders
        yield _key(pygame.K_c)  # touche sans rapport
        assert marches._sending is None and len(hand.state.orders) >= 4
        assert not marches.selector.chosen
        done.append(True)

    try:
        _play([game], frames(), hand.watch)
    finally:
        march_desk.work = original
    assert done


def orders_survive_save_and_load():
    """F5 puis F9 : la marche reprend où elle en était."""
    hand, game, done = Hand(), _peaceful_game(), []

    def frames():
        yield []
        colon = hand.state.units[0]
        goal, _ = _far_goal(hand, colon)
        yield from hand.click(hand.pos(colon.tile_id))
        yield from hand.click(hand.pos(goal))
        saved, orders = colon.tile_id, hand.state.orders
        yield _key(pygame.K_F5)
        yield _key(pygame.K_SPACE)
        yield _key(pygame.K_SPACE)
        yield []
        assert hand.state is game.state and colon.tile_id != saved
        yield _key(pygame.K_F9)
        yield []
        assert hand.state is not game.state and hand.state.orders.keys() == orders.keys()
        loaded = hand.state.units[0]
        assert loaded.tile_id == saved
        for _ in range(12):
            yield _key(pygame.K_SPACE)
            yield []
            if not hand.state.orders:
                break
        assert loaded.tile_id == goal
        done.append(True)

    home, folder = os.getcwd(), tempfile.mkdtemp()
    for name in ("img", "fonts", "audio"):
        shutil.copytree(name, f"{folder}/{name}")
    os.chdir(folder)  # la sauvegarde s'écrit dans le dossier courant
    try:
        _play([game], frames(), hand.watch)
    finally:
        os.chdir(home)
        shutil.rmtree(folder, ignore_errors=True)
    assert done


def two_humans_keep_their_orders_apart():
    """Rien de la marche d'un joueur n'est montré, ni joué, au tour de l'autre."""
    hand, game, done = Hand(), _hotseat_game(), []
    game.state.kingdoms.pop()  # sans IA
    game.state.discovered = (1 << len(game.state.map.tiles)) - 1
    first = game.engine.spawn_unit(UnitType.SOLDIER, game.state.cities[0].center_tile_id, 0)
    second = game.engine.spawn_unit(UnitType.SOLDIER, game.state.cities[1].center_tile_id, 1)

    def frames():
        yield []
        yield _key(pygame.K_RETURN)
        yield []
        hand.engine.start_research(0, "forge")
        hand.camera.reset()
        yield []
        marches, orders = hand.ui.marches, hand.engine.orders
        goal, _ = _far_goal(hand, first)
        yield from hand.click(hand.pos(first.tile_id))
        yield from hand.click(hand.pos(goal))
        assert orders.is_marching(first)
        yield from hand.click(hand.pos(first.tile_id))
        assert marches.selector.selected_unit is first and marches.rect.width
        place = first.tile_id
        yield _key(pygame.K_SPACE)
        yield []
        assert hand.ui.handoff.visible and not marches.selector.chosen
        yield _key(pygame.K_RETURN)
        yield []
        yield []
        assert hand.state.current_player == 1
        assert not marches.rect.width and not marches.preview.routes
        assert not hand.ui.renderer.march_tiles
        orders.get(first).halt = "foe"
        yield _key(pygame.K_g)  # les touches ne touchent pas aux ordres de l'autre
        yield _key(pygame.K_x)
        yield []
        assert orders.get(first).halt and not marches.rect.width
        orders.get(first).halt = ""
        hand.engine.start_research(1, "forge")
        yield _key(pygame.K_SPACE)
        yield []
        yield _key(pygame.K_RETURN)
        yield []
        assert hand.state.current_player == 0 and first.tile_id == place
        assert second.tile_id == hand.state.cities[1].center_tile_id
        done.append(True)

    _play([game], frames(), hand.watch)
    assert done


def the_tutorial_accepts_the_new_gestures():
    """Glisser la carte, rectangle et ordre lointain valident leurs étapes ; le reste suit."""
    pupil, hand, done = Pupil(), Hand(), []

    def watch(ui):
        hand.watch(ui)
        pupil.watch(ui)

    def frames():
        yield []
        yield from pupil.until("camera")
        area = hand.ui.map_area()
        with _modifier(pygame.KMOD_LCTRL):
            yield from hand.drag((area.right - 250, 200), (area.right - 300, 170))
        assert dict((label, ok) for label, ok in pupil.guide.tutorial.goals)[
            next(label for label, _ in pupil.guide.tutorial.goals if "Ctrl" in label)
        ]
        yield from pupil.until("selection")
        colon = hand.state.units[0]
        yield from hand.drag(*_around(hand, [colon]))
        assert hand.ui.selected_unit is colon
        yield from pupil.until("deplacement")
        hand.state.discovered = (1 << len(hand.state.map.tiles)) - 1
        # Le colon part pour plusieurs tours au lieu d'un seul, par un endroit où fonder une ville
        goal, _ = _far_goal(hand, colon, 2, lambda t: hand.engine.found_city_error(t) is None)
        yield from hand.click(hand.pos(goal))
        assert hand.engine.orders.is_marching(colon)
        yield from pupil.until("fin")
        done.append(True)

    with _window((1280, 720)):
        _play(None, frames(), watch, start=pygame.K_t)
    assert done


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        dragging_the_map_keeps_the_point_under_the_cursor,
        gestures_end_cleanly,
        a_rectangle_selects_units,
        an_order_lasts_several_turns,
        a_group_spreads_out_and_halts,
        a_group_attacks_together,
        a_group_attack_may_declare_war,
        an_unfinished_order_goes_before_the_next_input,
        orders_survive_save_and_load,
        two_humans_keep_their_orders_apart,
        the_tutorial_accepts_the_new_gestures,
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
