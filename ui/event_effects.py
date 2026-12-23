"""
Effets visuels des événements : tempête, incendie, révolte, famine et âge d'or.

Purement visuel. Les annonces du joueur courant (ui/ui_manager.py) lancent les moments forts,
brefs ; les événements qui durent laissent une marque, lue à chaque image dans
GameState.active_events, qui revient donc d'elle-même après un chargement.

Brouillard : rien n'est dessiné hors des tuiles que voit le joueur courant, et les marques
suivent visible_events() (core/systems/events.py). Un moment fort hors de l'écran attend qu'on
y regarde, jusqu'au round suivant. Son son l'accompagne.

Aucun tirage : le désordre des particules vient de _noise(), une fonction de leur rang. Le
hasard de la partie et le générateur global ne sont jamais touchés.

Sans animations (F6), seule une marque fixe reste.
"""

import math
from dataclasses import dataclass

import pygame

from config import GameConfig as gc
from core.placement import hop_distances
from core.systems.events import (
    FAMINE, FIRE, GOLDEN_AGE, INFO, REVOLT, STORM, UNREST, visible_events,
)
from ui import event_art
from ui.event_brush import Brush, noise
from ui.event_famine import PAINTERS as FAMINE_PAINTERS
from ui.event_fire import PAINTERS as FIRE_PAINTERS
from ui.event_golden import PAINTERS as GOLDEN_PAINTERS
from ui.event_revolt import PAINTERS as REVOLT_PAINTERS
from ui.event_storm import PAINTERS as STORM_PAINTERS
from ui.view_mode import is_tile_visible

_DURABLE = (GOLDEN_AGE, FAMINE, REVOLT, UNREST)
_STAGGER = 0.45  # secondes entre les moments forts d'un même round
_PATIENCE = 45.0  # secondes pendant lesquelles un moment fort hors de l'écran est attendu
_BADGE_TIME = 4.0  # durée de la marque fixe d'un événement instantané, animations coupées


@dataclass
class Scene:
    """Un effet en un lieu."""

    kind: str
    phase: str  # "instant", "intro", "outro" ou "loop"
    kingdom_id: int
    tile_id: int  # tuile d'ancrage
    tiles: tuple  # tuiles concernées
    age: float = 0.0
    delay: float = 0.0
    waited: float = 0.0
    city_id: int | None = None
    sounded: bool = False


# (sorte, phase) -> Painter ; chaque module de dessin apporte les siens
PAINTERS = {
    **STORM_PAINTERS, **FIRE_PAINTERS, **REVOLT_PAINTERS, **FAMINE_PAINTERS, **GOLDEN_PAINTERS,
}


class EventEffects:
    """Les effets en cours, et les marques des événements qui durent."""

    def __init__(self):
        self.on_sound = None  # appelée avec le nom d'un son et son atténuation
        self.scenes: list[Scene] = []
        self.brush = Brush()
        self._frame: list = []  # (scène, peintre, tuiles visibles) à dessiner cette image
        self._animate = True

    def clear(self) -> None:
        """Oublie les moments forts : nouvelle partie ou changement de joueur."""
        self.brush.forget()
        self.scenes.clear()
        self._frame.clear()

    def announce(self, state, events) -> None:
        """Lance les moments forts des événements annoncés au joueur courant."""
        self.scenes.clear()  # ceux du round précédent sont passés
        delay = 0.0
        for event in visible_events(state, events):
            started = self._scenes_of(state, event)
            for scene in started:
                scene.delay = delay
            if started:
                self.scenes += started
                delay += _STAGGER

    def calm(self, state, city) -> None:
        """Petite fin d'une révolte apaisée."""
        self.scenes = [
            s for s in self.scenes if s.city_id != city.id or s.kind not in (REVOLT, UNREST)
        ]
        self.scenes.append(Scene(
            REVOLT, "outro", city.owner, city.center_tile_id, (city.center_tile_id,),
            city_id=city.id,
        ))

    @staticmethod
    def _scenes_of(state, event) -> list:
        kind, owner = event.kind, event.kingdom_id
        if kind in (STORM, FIRE):
            if event.tile_id is None:
                return []
            tiles = (event.tile_id,)
            if kind == STORM:
                tiles = tuple(hop_distances(
                    state.map, [event.tile_id], limit=gc.EVENT_STORM_RADIUS))
            return [Scene(kind, "instant", owner, event.tile_id, tiles)]
        phase = "outro" if event.level == INFO else "intro"
        cities = state.get_cities_by_owner(owner)
        if event.tile_id is not None:
            cities = [c for c in cities if c.center_tile_id == event.tile_id]
        return [
            Scene(kind, phase, owner, city.center_tile_id, tuple(city.tile_ids), city_id=city.id)
            for city in cities
        ]

    @staticmethod
    def marks(state) -> list:
        """Marques des événements en cours que le joueur courant peut connaître."""
        player = state.current_player
        marks = []
        for active in getattr(state, "active_events", ()):
            if active.kind not in _DURABLE:
                continue
            own = active.kingdom_id == player
            if not own and active.kind != REVOLT:
                continue
            if active.city_id is None:
                cities = state.get_cities_by_owner(active.kingdom_id)
            else:
                city = state.get_city_by_id(active.city_id)
                cities = [city] if city and city.owner == active.kingdom_id else []
            marks += [
                Scene(active.kind, "loop", active.kingdom_id, city.center_tile_id,
                      tuple(city.tile_ids), city_id=city.id)
                for city in cities if own or is_tile_visible(state, city.center_tile_id)
            ]
        return marks

    def update(self, screen, state, world, view, dt: float, animate: bool) -> None:
        """Prépare les effets de cette image et fait avancer ceux que l'on voit."""
        brush = self.brush
        brush.screen, brush.state, brush.world, brush.view = screen, state, world, view
        brush.factor = max(1, round(view.scale))
        brush.time += dt
        self._animate = animate
        frame, remaining = [], []
        started = set()  # moments forts en cours, dont la marque attend la fin
        for scene in self.scenes:
            painter = PAINTERS.get((scene.kind, scene.phase))
            duration = painter.duration if painter else 0.0
            if not animate:
                duration = _BADGE_TIME if scene.phase == "instant" else 0.0
            visible = self._in_sight(scene)
            if visible:
                if scene.delay > 0:
                    scene.delay -= dt
                else:
                    scene.age += dt
                    self._sound(scene, painter)
            else:
                scene.waited += dt
            if scene.age >= duration or scene.waited > _PATIENCE:
                continue
            remaining.append(scene)
            if scene.phase == "intro":
                started.add((scene.kind, scene.city_id))
            if visible and scene.delay <= 0:
                frame.append((scene, painter, visible))
        self.scenes = remaining
        for mark in self.marks(state):
            if (mark.kind, mark.city_id) in started:
                continue
            visible = self._in_sight(mark)
            if visible:
                mark.age = brush.time + noise(mark.city_id, 3) * 7  # les villes se désynchronisent
                frame.insert(0, (mark, PAINTERS.get((mark.kind, "loop")), visible))
        self._frame = frame

    def _in_sight(self, scene: Scene) -> list:
        """Tuiles de la scène visibles du joueur, vides si aucune n'est aussi à l'écran."""
        brush = self.brush
        tiles = [t for t in scene.tiles if is_tile_visible(brush.state, t)]
        margin = 24 * brush.view.scale
        area = brush.view.area.inflate(margin, margin)
        on_screen = any(area.collidepoint(brush.point(*brush.center(t))) for t in tiles)
        return tiles if on_screen else []

    def _sound(self, scene: Scene, painter) -> None:
        if scene.sounded or painter is None or not painter.sound:
            return
        for other in self.scenes:  # une fois pour toutes les villes du même événement
            if other.kind == scene.kind and other.phase == scene.phase:
                other.sounded = True
        if self.on_sound is not None:
            self.on_sound(*painter.sound)

    def draw_ground(self) -> None:
        """Ce qui passe sous les unités."""
        if self._animate:
            self._paint("ground")

    def draw_sky(self) -> None:
        """Ce qui passe au-dessus des unités, sous les noms des villes."""
        if self._animate:
            self._paint("sky")
            return
        brush = self.brush
        for scene, _, visible in self._frame:
            if scene.tile_id in visible:
                x, y = brush.center(scene.tile_id)
                side = 11 if scene.phase == "instant" else -11  # deux marques ne se couvrent pas
                brush.draw(event_art.badge(scene.kind), f"badge_{scene.kind}", x + side, y - 6)

    def _paint(self, layer: str) -> None:
        brush = self.brush
        for scene, painter, visible in self._frame:
            paint = painter and getattr(painter, layer)
            if paint is not None:
                brush.visible = visible
                paint(brush, scene, scene.age)
