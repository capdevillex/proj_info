"""
Gestes de souris sur la carte : Ctrl + glisser déplace la vue, glisser sélectionne des unités.
Quand on ne fait que regarder la carte d'une partie finie, glisser la déplace.

La boucle de jeu montre chaque entrée à MapMouse avant tout autre traitement. Un clic sans
mouvement lui échappe et garde ses usages. Un geste commencé sur l'interface ne touche pas la
carte ; commencé sur la minicarte, il y promène la vue ; commencé sur la carte, il finit
proprement où que le bouton soit relâché, et s'arrête si un panneau s'ouvre, si une touche de jeu est pressée ou si la fenêtre perd la main.
"""

from typing import Optional

import pygame

from ui.camera import screen_to_world, world_to_screen
from ui.ui_utils import compute_tile_size

THRESHOLD = 5  # pixels de l'interface au-delà desquels un clic devient un geste

# États : attente, bouton pressé sur la carte, sur l'interface, vue déplacée, rectangle, geste terminé
_IDLE, _PRESSED, _ON_UI, _PAN, _BOX, _OVER = "idle", "pressed", "on_ui", "pan", "box", "over"
_MINIMAP = "minimap"  # bouton pressé sur la minicarte, qui guide la vue
_HARMLESS_KEYS = {
    pygame.K_z, pygame.K_q, pygame.K_s, pygame.K_d, pygame.K_LCTRL, pygame.K_RCTRL,
    pygame.K_LSHIFT, pygame.K_RSHIFT,
}


class MapMouse:
    """Suit le bouton gauche de la souris, de sa pression à son relâchement."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self._state = _IDLE
        self._start = self.pos = (0, 0)  # pression, et dernière position connue
        self._anchor = (0.0, 0.0)  # point saisi, en cellules de la carte

    @property
    def active(self) -> bool:
        """Un geste est en cours : la carte et l'interface ne réagissent plus au survol."""
        return self._state in (_PAN, _BOX, _MINIMAP)

    @property
    def box(self) -> Optional[pygame.Rect]:
        """Rectangle de sélection à l'écran, limité à la zone de carte, None sans ce geste."""
        if self._state != _BOX:
            return None
        camera, size = self._ui.camera, self._tile_size()
        (column, row), (x, y) = self._anchor, self.pos
        left, top = world_to_screen(column * size, row * size, camera.x, camera.y, camera.zoom)
        rect = pygame.Rect(min(left, x), min(top, y), abs(left - x) + 1, abs(top - y) + 1)
        return rect.clip(self._ui.map_area())

    @property
    def _moved(self) -> bool:
        return max(abs(a - b) for a, b in zip(self._start, self.pos)) >= THRESHOLD

    def handle_event(self, event) -> bool:
        """Suit une entrée. True si elle appartient à un geste et ne doit rien faire d'autre."""
        if event.type in (pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self._ui.marches.settle()
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._press(event.pos)
            return self._state == _MINIMAP
        elif event.type == pygame.MOUSEMOTION:
            self.pos = event.pos
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            return self._release(event.pos)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self.cancel()
        elif event.type == pygame.KEYDOWN and self.active and event.key not in _HARMLESS_KEYS:
            self.cancel()
            return event.key == pygame.K_ESCAPE  # elle n'a servi qu'à cela
        return self.active and event.type == pygame.MOUSEBUTTONUP  # clic droit pendant un geste

    def _press(self, pos) -> None:
        self.cancel()
        self._start = self.pos = pos
        self._anchor = self._cell(pos)
        if self._ui.minimap.reacts_at(pos):
            self._state = _MINIMAP
            self._ui.tutorial.note("minimap")
            self.update()
        elif self._is_blocked() or self._ui.is_mouse_over_ui(pos) or self._is_on_sound(pos):
            self._state = _ON_UI
        elif self._ui.map_viewing or pygame.key.get_mods() & pygame.KMOD_CTRL:
            self._state = _PAN
        else:
            self._state = _PRESSED

    def _release(self, pos) -> bool:
        self.pos = pos
        self.update()
        box = self.box
        state, self._state = self._state, _IDLE
        self._ui.camera.held = False
        if state == _ON_UI:  # un bouton pressé puis relâché ailleurs
            return self._moved and not self._ui.is_mouse_over_ui(pos)
        if state == _BOX:
            self._select(box)
            return True
        return state in (_PAN, _MINIMAP, _OVER)

    def cancel(self) -> None:
        """Abandonne le geste en cours ; le relâchement du bouton ne fera rien."""
        if self._state != _IDLE:
            self._state = _OVER
        self._ui.camera.held = False

    def update(self) -> None:
        """Applique le geste en cours. À appeler à chaque image, avant la caméra."""
        if self._state == _MINIMAP:
            self._ui.minimap.look_at(self.pos)
            self._ui.camera.held = True
            return
        if self.active and self._is_blocked():
            self.cancel()
        if self._state == _PRESSED and self._moved and not self._ui.is_placing():
            if self._is_blocked():
                self._state = _OVER
            else:
                self._state = _BOX
                self._ui.close_construction_menu()
        if self._state == _PAN:
            self._pan()

    def _select(self, box) -> None:
        """Choisit les unités du rectangle ; avec Maj, elles s'ajoutent aux autres."""
        marches = self._ui.marches
        marches.select(marches.units_in(box), add=bool(pygame.key.get_mods() & pygame.KMOD_SHIFT))

    def _pan(self) -> None:
        """Ramène le point saisi sous le curseur, quels que soient le zoom et la fenêtre."""
        camera, size = self._ui.camera, self._tile_size()
        (x, y), (column, row) = self._cell(self.pos), self._anchor
        camera.x += (column - x) * size
        camera.y += (row - y) * size
        camera.dx = camera.dy = 0
        camera.held = self.pos != self._start

    # ---------- Repères ----------

    def _tile_size(self) -> int:
        ui = self._ui
        return compute_tile_size(ui.screen_width, ui.screen_height, ui.game_engine.state.map)

    def _cell(self, pos) -> tuple:
        """Point de la carte sous une position de l'écran, en cellules."""
        camera, size = self._ui.camera, self._tile_size()
        x, y = screen_to_world(*pos, camera.x, camera.y, camera.zoom)
        return x / size, y / size

    def _is_blocked(self) -> bool:
        """La carte n'est pas aux mains du joueur : panneau ouvert, écran de fin, tour des IA…"""
        ui, engine = self._ui, self._ui.game_engine
        return (engine.input_locked or (engine.game_over_pending and not ui.map_viewing)
                or ui.handoff.visible
                or any(panel.visible for panel in ui.big_panels()))

    def _is_on_sound(self, pos) -> bool:
        rect = self._ui.sound_rect
        return rect is not None and rect.collidepoint(pos)
