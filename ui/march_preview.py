"""
Trajet prévu sur la carte : celui qu'un clic donnerait, ou celui des ordres en cours.

Rien n'est calculé tant que la tuile survolée, la sélection et la partie ne changent pas. Une
longue recherche s'étale sur plusieurs images, pour ne jamais ralentir la souris.
"""

from time import perf_counter

import pygame

from core.systems.orders import turns_left
from core.systems.routes import Pathfinder
from ui.fonts import draw_text, text_width
from ui.glyphs import draw_glyph
from ui.palette import C_GOLD, C_RED, C_TEXT_BRIGHT, SHADOW
from ui.ui_utils import compute_tile_size, tile_position

_BUDGET = 0.004  # secondes de calcul par image
_GROUP_DELAY = 0.06  # secondes de survol avant de répartir un groupe
_DOT_GAP = 11  # pixels entre deux points du trajet


def plural(count: int, noun: str) -> str:
    """« 1 unité », « 3 unités »."""
    return f"{count} {noun}{'s' if count > 1 else ''}"


def draw_label(screen, text: str, pos, area, color=C_TEXT_BRIGHT) -> None:
    """Petite étiquette sombre au-dessus d'un point, gardée dans `area`."""
    rect = pygame.Rect(0, 0, text_width(text) + 14, 22)
    rect.midbottom = pos[0], pos[1] - 12
    rect.clamp_ip(area)
    pygame.draw.rect(screen, SHADOW, rect)
    pygame.draw.rect(screen, C_GOLD, rect, 1)
    draw_text(screen, text, color, center=rect.center)


class MarchPreview:
    """Calcule et dessine les trajets des unités sélectionnées."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.reset()

    def reset(self) -> None:
        self._key = self._finder_key = self._finder = self._job = None
        self._wait = 0.0
        self.goal = None  # tuile survolée, None pour les ordres en cours
        self.plan = None  # Plan d'un clic sur cette tuile, None tant qu'il n'est pas prêt
        self.routes = {}  # unité -> Route à montrer

    def follow(self, units, goal, dt: float) -> None:
        """Prépare ce qu'il faut montrer. À appeler à chaque image.

        Args:
            goal: tuile où un clic enverrait ces unités, None pour montrer leurs ordres
        """
        key = self._ui.renderer.version, tuple(unit.id for unit in units), goal
        if key != self._key:
            self._key, self.goal, self.plan, self.routes, self._job = key, goal, None, {}, None
            if units:
                orders, finder = self._ui.game_engine.orders, self._get_finder(units[0].owner)
                self._job = (orders.routing(units, finder) if goal is None
                             else orders.planning(units, goal, finder))
            self._wait = _GROUP_DELAY if len(units) > 1 and goal is not None else 0.0
        if self._wait > 0:
            self._wait -= dt
        elif self._job is not None:
            self._work()

    def _work(self) -> None:
        deadline = perf_counter() + _BUDGET
        try:
            while perf_counter() < deadline:
                next(self._job)
        except StopIteration as end:
            self._job = None
            if self.goal is None:
                self.routes = end.value
            else:
                self.plan, self.routes = end.value, end.value.routes

    def _get_finder(self, owner: int) -> Pathfinder:
        """Recherche de chemins de la situation présente, commune à toutes les tuiles survolées."""
        key = self._ui.renderer.version, owner
        if key != self._finder_key:
            self._finder_key, self._finder = key, Pathfinder(self._ui.game_engine.state, owner)
        return self._finder

    def plan_for(self, units, goal: int):
        """Plan déjà prêt pour ce clic, ou None."""
        key = self._ui.renderer.version, tuple(unit.id for unit in units), goal
        return self.plan if key == self._key else None

    def places(self) -> frozenset:
        """Tuiles d'arrivée à mettre en évidence."""
        return frozenset(self._end(unit, route) for unit, route in self.routes.items())

    @staticmethod
    def _end(unit, route) -> int:
        return route.legs[-1][-1] if route.legs else unit.tile_id

    @property
    def turns(self) -> int:
        """Tours jusqu'à la dernière arrivée, celui-ci compris."""
        return max((turns_left(u, route) for u, route in self.routes.items()), default=0)

    # ---------- Dessin ----------

    def draw(self, screen, area) -> None:
        """Pointillés, fin de chaque tour et durée."""
        if self.plan is not None and self.plan.error:
            draw_glyph(screen, "cross", C_RED, 2, center=self._position(self.goal))
            return
        if not self.routes:
            return
        at = {}
        edges = {
            tuple(sorted(edge)) for route in self.routes.values() for leg in route.legs
            for edge in zip(leg, leg[1:])
        }
        for a, b in sorted(edges):
            for tile_id in (a, b):
                if tile_id not in at:
                    at[tile_id] = self._position(tile_id)
            self._draw_dots(screen, at[a], at[b], area)
        alone = len(self.routes) == 1
        if alone:
            [(unit, route)] = self.routes.items()
            late = not unit.can_move()
            for number, leg in enumerate(route.legs[:-1], 1 + late):
                self._draw_stop(screen, at[leg[-1]], str(number))
        for tile_id in self.places():
            self._draw_stop(screen, self._position(tile_id))
        last = max(self.routes.items(), key=lambda pair: pair[1].turns)
        tip = self._position(self._end(*last) if self.goal is None else self.goal)
        text = plural(self.turns, "tour")
        if not alone:
            text = f"{plural(len(self.routes), 'unité')}, {text} au moins"  # elles se croisent
        if area.collidepoint(tip):
            draw_label(screen, text, tip, area)

    def _position(self, tile_id: int) -> tuple:
        ui, game_map = self._ui, self._ui.game_engine.state.map
        size = compute_tile_size(ui.screen_width, ui.screen_height, game_map)
        return tile_position(game_map, ui.camera, size, tile_id)

    @staticmethod
    def _draw_dots(screen, start, end, area) -> None:
        if not area.clipline(start, end):
            return
        dx, dy = end[0] - start[0], end[1] - start[1]
        count = max(1, round(max(abs(dx), abs(dy)) / _DOT_GAP))
        for i in range(count + 1):
            x, y = start[0] + dx * i // count, start[1] + dy * i // count
            screen.fill(SHADOW, (x - 3, y - 3, 6, 6))
            screen.fill(C_GOLD, (x - 2, y - 2, 4, 4))

    @staticmethod
    def _draw_stop(screen, center, text: str = "") -> None:
        """Fin d'un tour, numérotée, ou arrivée."""
        radius = 10 if text else 6
        pygame.draw.circle(screen, SHADOW, center, radius)
        pygame.draw.circle(screen, C_GOLD, center, radius - 1, 0 if not text else 2)
        if text:
            draw_text(screen, text, C_TEXT_BRIGHT, center=center)
