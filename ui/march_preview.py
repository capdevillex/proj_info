"""
Trajet prévu sur la carte : celui qu'un clic donnerait, ou celui des ordres en cours.

Rien n'est calculé tant que la tuile survolée, la sélection et la partie ne changent pas. Une
longue recherche s'étale sur plusieurs images, pour ne jamais ralentir la souris. Le temps qui
reste sert à refaire les horaires que la fin du tour devrait sinon refaire d'un coup.
"""

from time import perf_counter

import pygame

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


def work(job, seconds: float):
    """Avance un calcul qui rend la main de temps en temps. Rend (terminé, résultat)."""
    deadline = perf_counter() + seconds
    try:
        while perf_counter() < deadline:
            next(job)
    except StopIteration as end:
        return True, end.value
    return False, None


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
        self._ahead_key = self._ahead = None  # horaires préparés pour la fin du tour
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
                orders = self._ui.game_engine.orders
                if goal is None:
                    routes = {unit: orders.route(unit) for unit in units}
                    self.routes = {unit: route for unit, route in routes.items() if route}
                else:
                    self._job = orders.planning(units, goal, self._get_finder(units[0].owner))
            self._wait = _GROUP_DELAY if len(units) > 1 and goal is not None else 0.0
        if self._wait > 0:
            self._wait -= dt
        elif self._job is not None:
            done, plan = work(self._job, _BUDGET)
            if done:
                self._job, self.plan, self.routes = None, plan, plan.routes
        else:
            self._work_ahead()

    def _work_ahead(self) -> None:
        """Prépare la fin du tour quand il n'y a rien d'autre à calculer."""
        engine = self._ui.game_engine
        if engine.input_locked:
            return
        key = self._ui.renderer.version, engine.state.turn, engine.state.current_player
        if key != self._ahead_key:
            self._ahead_key, self._ahead = key, engine.orders.preparing(engine.state.current_player)
        if self._ahead is not None and work(self._ahead, _BUDGET)[0]:
            self._ahead = None

    def _get_finder(self, owner: int) -> Pathfinder:
        """Recherche de chemins de la situation présente, commune à toutes les tuiles survolées."""
        key = self._ui.renderer.version, owner
        if key != self._finder_key:
            self._finder_key, self._finder = key, Pathfinder(self._ui.game_engine.state, owner)
        return self._finder

    def planning(self, units, goal: int):
        """Calcul du plan de ce clic, là où l'aperçu en est ; il se poursuit avec work()."""
        key = self._ui.renderer.version, tuple(unit.id for unit in units), goal
        if key == self._key and self._job is not None:
            return self._job
        plan = self.plan if key == self._key else None

        def planned():
            if plan is not None:
                return plan
            finder = self._get_finder(units[0].owner)
            return (yield from self._ui.game_engine.orders.planning(units, goal, finder))

        return planned()

    def places(self) -> frozenset:
        """Tuiles d'arrivée à mettre en évidence."""
        return frozenset(self._end(unit, route) for unit, route in self.routes.items())

    @staticmethod
    def _end(unit, route) -> int:
        return route.legs[-1][-1] if route.legs else unit.tile_id

    @property
    def turns(self) -> int:
        """Tours jusqu'à la dernière arrivée, celui-ci compris."""
        if self.goal is None:
            return max(map(self._ui.game_engine.orders.turns_left, self.routes), default=0)
        return max((route.turns for route in self.routes.values()), default=0)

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
            [route] = self.routes.values()
            first = 1 + self.turns - route.turns
            stops = {leg[-1]: number for number, leg in enumerate(route.legs[:-1], first)}
            for tile_id, number in stops.items():  # le dernier tour d'une attente
                self._draw_stop(screen, self._position(tile_id), str(number))
        for tile_id in self.places():
            self._draw_stop(screen, self._position(tile_id))
        last = max(self.routes.items(), key=lambda pair: pair[1].turns)
        tip = self._position(self._end(*last) if self.goal is None else self.goal)
        text = plural(self.turns, "tour")
        if not alone:
            text = f"{plural(len(self.routes), 'unité')}, {text}"
        if area.collidepoint(tip):
            draw_label(screen, text, tip, area)

    def _position(self, tile_id: int) -> tuple:
        ui, game_map = self._ui, self._ui.game_engine.state.map
        size = compute_tile_size(ui.screen_width, ui.screen_height, game_map)
        return tile_position(game_map, ui.camera, size, tile_id)

    def draw_assault(self, screen, area, plan) -> None:
        """Qui frapperait la cible, et dans quel ordre."""
        target = self._position(plan.defender.tile_id)
        places = [self._position(blow.attacker.tile_id) for blow in plan.blows]
        for place in places:
            self._draw_dots(screen, place, target, area, C_RED)
        for number, place in enumerate(places, 1):
            if area.collidepoint(place):
                self._draw_stop(screen, place, str(number))

    @staticmethod
    def _draw_dots(screen, start, end, area, color=C_GOLD) -> None:
        if not area.clipline(start, end):
            return
        dx, dy = end[0] - start[0], end[1] - start[1]
        count = max(1, round(max(abs(dx), abs(dy)) / _DOT_GAP))
        for i in range(count + 1):
            x, y = start[0] + dx * i // count, start[1] + dy * i // count
            screen.fill(SHADOW, (x - 3, y - 3, 6, 6))
            screen.fill(color, (x - 2, y - 2, 4, 4))

    @staticmethod
    def _draw_stop(screen, center, text: str = "") -> None:
        """Fin d'un tour, numérotée, ou arrivée."""
        radius = 10 if text else 6
        pygame.draw.circle(screen, SHADOW, center, radius)
        pygame.draw.circle(screen, C_GOLD, center, radius - 1, 0 if not text else 2)
        if text:
            draw_text(screen, text, C_TEXT_BRIGHT, center=center)
