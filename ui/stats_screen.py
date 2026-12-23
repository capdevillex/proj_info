"""
Bilan de la partie : courbes de tous les royaumes, moments marquants et résumé chiffré.

Ne s'ouvre qu'une fois la partie finie, car il montre aussi ce que cachait le brouillard. Le
tableau du bas sert de légende, et donne les valeurs du tour survolé. Un royaume se reconnaît
à sa couleur, à son trait et à son nom au bout de sa courbe.
"""

import math
from typing import NamedTuple

import pygame

from core.history import (
    ARMY, CAPTURE, CITIES, ELIMINATION, GOLD, LAND, METRICS, POPULATION, TECHS, WAR,
)
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel, parchment
from ui.glyphs import draw_glyph
from ui.palette import (
    C_BORDER, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW,
    contrast, ink, mix,
)
from ui.widgets import button_face, small_button
from world.technology import TECH_TREE

STATS_KEY = pygame.K_b
_CLOSE_KEYS = (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER, STATS_KEY)
# Laissées à la boucle principale : nouvelle partie, sauvegarde, chargement
_PASSTHROUGH_KEYS = (pygame.K_r, pygame.K_F5, pygame.K_F9)
_INPUT_EVENTS = (
    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL,
)

# Chiffre -> (onglet, intitulé de colonne, titre de l'axe)
_LABELS = {
    GOLD: ("Or", "Or", "Or en réserve"),
    POPULATION: ("Population", "Pop.", "Habitants"),
    CITIES: ("Villes", "Villes", "Nombre de villes"),
    ARMY: ("Armée", "Armée", "Puissance militaire : attaque des unités, selon leur vie"),
    TECHS: ("Technologies", "Techs", f"Technologies acquises, sur {len(TECH_TREE)}"),
    LAND: ("Territoire", "Tuiles", "Tuiles possédées"),
}

# Trait de chaque courbe : longueurs dessinées et sautées, en alternance ; vide pour un trait plein
_PATTERNS = ((), (10, 5), (3, 4), (12, 4, 3, 4), (20, 6), (12, 4, 3, 4, 3, 4), (6, 9), (3, 9))
_CITY_STATES = -1  # courbe moyenne des cités-états, qui n'est celle d'aucun royaume
_CITY_STATES_COLOR = (190, 180, 165)
_MIN_CONTRAST = 3.5  # entre une courbe et le fond du tracé

_MARGIN, _PAD = 8, 14
_MAX_SIZE = (1500, 900)
_HEAD_H, _TAB_H = 42, 26
_ROW_H = 17
_AXIS_W, _NAMES_W = 50, 150  # à gauche et à droite du tracé
_LANE_H = 22  # bande des moments marquants, au-dessus du tracé
_BUCKET = 14  # largeur d'un pictogramme : les moments plus proches n'en font qu'un
_LABEL_GAP = 15  # entre deux noms au bout des courbes
_TIP_W, _TIP_MOMENTS = 330, 5
_CLOSE = 24
_RESULT_W = 150  # bouton « Voir le résultat »

_MOMENT_GLYPHS = {ELIMINATION: "cross", WAR: "swords", CAPTURE: "flag"}  # du plus au moins marquant


class Series(NamedTuple):
    """Courbe d'un royaume, ou moyenne des cités-états."""

    key: int
    name: str
    color: tuple
    pattern: tuple
    points: dict  # tour -> {chiffre: valeur}
    end: int | None = None  # tour de son élimination


# --- Contenu, sans dessin ---


def readable(color) -> tuple:
    """Couleur d'un royaume, éclaircie s'il le faut pour ressortir sur le fond du tracé."""
    for step in range(11):
        lighter = mix(color, (255, 255, 255), step / 10)
        if contrast(lighter, C_PANEL_BG) >= _MIN_CONTRAST:
            return lighter
    return (255, 255, 255)


def build_series(state, with_city_states: bool = False) -> list[Series]:
    """Courbes des grands royaumes, dans l'ordre du tour, puis moyenne des cités-états."""
    history, series = state.history, []
    ends = {m.actor: m.turn for m in history.moments if m.kind == ELIMINATION}
    great = [k for k in state.kingdoms if not k.is_city_state and k.kingdom_id in history.curves]
    for i, kingdom in enumerate(great):
        kid = kingdom.kingdom_id
        curve = history.curves[kid]
        points = {
            turn: {name: curve.values[name][turn - curve.start] for name in METRICS}
            for turn in range(curve.start, min(curve.last_turn, ends.get(kid, math.inf)) + 1)
        }
        series.append(Series(kid, kingdom.name, readable(kingdom.color),
                             _PATTERNS[i % len(_PATTERNS)], points, ends.get(kid)))
    curves = [history.curves[k.kingdom_id] for k in state.kingdoms
              if k.is_city_state and k.kingdom_id in history.curves]
    if with_city_states and curves:
        turns = range(min(c.start for c in curves), max(c.last_turn for c in curves) + 1)
        points = {
            turn: {
                name: round(sum(c.at(name, turn) or 0 for c in curves) / len(curves), 1)
                for name in METRICS
            } for turn in turns
        }
        series.append(Series(_CITY_STATES, "Cités-états (moy.)", _CITY_STATES_COLOR, (1, 3), points))
    return series


def axis_step(span: float, max_ticks: int) -> int:
    """Écart rond entre deux graduations, pour en avoir `max_ticks` au plus."""
    step = 1
    while span / step > max_ticks:
        digits = str(step)[0]
        step = step * 5 // 2 if digits == "2" else step * 2
    return step


def number(value) -> str:
    """Nombre écrit à la française : « 1 250 », « 2,5 »."""
    if value != int(value):
        return f"{value:.1f}".replace(".", ",")
    return f"{int(value):,}".replace(",", " ")


def moment_text(state, moment) -> str:
    """Un moment marquant en une phrase."""
    def name(kingdom_id):
        kingdom = state.get_kingdom(kingdom_id)
        return kingdom.name if kingdom else f"Royaume {kingdom_id}"

    if moment.kind == WAR:
        return f"Guerre : {name(moment.actor)} contre {name(moment.other)}"
    if moment.kind == CAPTURE:
        return f"{name(moment.actor)} prend {moment.city} à {name(moment.other)}"
    return f"{name(moment.actor)} est éliminé"


def outcome(state, series: Series) -> tuple[str, tuple]:
    """Sort d'un royaume : (texte, couleur)."""
    if state.winner is not None and series.key == state.winner:
        return f"Vainqueur, tour {state.victory_turn}", C_GOLD
    if series.end is not None:
        return f"Éliminé, tour {series.end}", C_RED
    if series.key in state.history.gone:
        return "Éliminé", C_RED
    return "", C_TEXT_DIM


def spread_labels(wanted: list[int], gap: int, top: int, bottom: int) -> list[int]:
    """Écarte des hauteurs trop proches d'au moins `gap`, dans l'ordre et entre les bornes."""
    order = sorted(range(len(wanted)), key=lambda i: wanted[i])
    placed = {}
    y = top - gap
    for i in order:
        y = placed[i] = max(y + gap, wanted[i])
    limit = bottom + gap
    for i in reversed(order):  # remonter ce qui dépasse en bas
        limit = placed[i] = min(limit - gap, placed[i])
    return [placed[i] for i in range(len(wanted))]


def draw_pattern(surface, color, points, pattern, width: int = 2) -> None:
    """Ligne brisée au trait donné ; le motif se poursuit d'un segment à l'autre."""
    if len(points) < 2:
        return
    if not pattern:
        pygame.draw.lines(surface, color, False, points, width)
        return
    index, left = 0, pattern[0]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        length = math.hypot(x2 - x1, y2 - y1)
        done = 0.0
        while length - done > 1e-6:
            step = min(left, length - done)
            if index % 2 == 0:
                a, b = done / length, (done + step) / length
                pygame.draw.line(surface, color, (x1 + (x2 - x1) * a, y1 + (y2 - y1) * a),
                                 (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b), width)
            done += step
            left -= step
            if left <= 1e-6:
                index = (index + 1) % len(pattern)
                left = pattern[index]


# --- Écran ---


class StatsScreen:
    """Écran modal : tout ce qui se passe dessous attend sa fermeture."""

    def __init__(self):
        self.visible = False
        self.on_result = None  # rouvre l'écran de fin ; sans elle, pas de bouton
        self.metric = GOLD
        self.with_city_states = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.plot = pygame.Rect(0, 0, 0, 0)
        self._state = None
        self._series: list[Series] = []
        self._turns = (0, 0)
        self._top = 1  # haut de l'axe vertical
        self._buckets = {}  # colonne de la bande -> moments
        self._key = self._base = None  # image sans la souris, en cache

    def open(self, state) -> None:
        """Affiche le bilan d'une partie finie."""
        if state.victory_type is None:
            return
        self.visible, self._state, self._key = True, state, None

    def close(self) -> None:
        self.visible, self._state, self._base, self._key = False, None, None, None

    # ---------- Entrées ----------

    def handle_event(self, event) -> bool:
        """Traite une entrée tant que l'écran est ouvert ; True si elle est consommée."""
        if not self.visible or event.type not in _INPUT_EVENTS:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key in _PASSTHROUGH_KEYS:
                return False
            if event.key in _CLOSE_KEYS:
                self.close()
            elif event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                step = 1 if event.key == pygame.K_RIGHT else -1
                self.metric = METRICS[(METRICS.index(self.metric) + step) % len(METRICS)]
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            zone = self.zone_at(event.pos)
            if zone == "close":
                self.close()
            elif zone == "result":
                self.close()
                self.on_result()
            elif zone == "city_states":
                self.with_city_states = not self.with_city_states
            elif zone in METRICS:
                self.metric = zone
        return True

    def zones(self) -> dict:
        """Boutons, à l'écran : onglets, cités-états et fermeture."""
        rect = self.rect
        zones = {"close": pygame.Rect(rect.right - _PAD - _CLOSE, rect.y + 11, _CLOSE, _CLOSE)}
        if self.on_result:
            close = zones["close"]
            zones["result"] = pygame.Rect(close.x - 8 - _RESULT_W, close.y, _RESULT_W, _CLOSE)
        y, toggle_w = rect.y + _HEAD_H, 0
        if self._state is not None and any(k.is_city_state for k in self._state.kingdoms):
            toggle_w = 176
            zones["city_states"] = pygame.Rect(rect.right - _PAD - toggle_w, y, toggle_w, _TAB_H)
        width = min(120, (rect.width - 2 * _PAD - toggle_w - 12) // len(METRICS))
        for i, metric in enumerate(METRICS):
            zones[metric] = pygame.Rect(rect.x + _PAD + i * width, y, width - 4, _TAB_H)
        return zones

    def zone_at(self, pos):
        return next((name for name, box in self.zones().items() if box.collidepoint(pos)), None)

    # ---------- Dessin ----------

    def draw(self, screen, state, mouse_pos) -> None:
        """Dessine le bilan s'il est ouvert. Seul le survol est redessiné à chaque image."""
        if not self.visible:
            return
        if state is not self._state:
            self.close()  # la partie a changé
            return
        history = state.history
        key = (screen.get_size(), self.metric, self.with_city_states, state.turn,
               len(history.moments))
        if key != self._key:
            self._key = key
            self._layout(screen.get_size(), state)
            self._base = pygame.Surface(self.rect.size)
            self._draw_base(self._base, state)
        screen.blit(self._base, self.rect)
        self._draw_buttons(screen, mouse_pos)
        turn = self._turn_at(mouse_pos)
        nearest = self._nearest(turn, mouse_pos)
        self._draw_table(screen, state, turn, nearest)
        if turn is not None:
            self._draw_hover(screen, state, turn, nearest, mouse_pos)

    def _layout(self, size, state) -> None:
        """Place le tracé, ses échelles et les moments."""
        width, height = (min(m, n - 2 * _MARGIN) for m, n in zip(_MAX_SIZE, size))
        self.rect = pygame.Rect((size[0] - width) // 2, (size[1] - height) // 2, width, height)
        self._series = build_series(state, self.with_city_states)
        table_h = (len(self._series) + 1) * _ROW_H + 10
        top = self.rect.y + _HEAD_H + _TAB_H + 28 + _LANE_H
        self.plot = pygame.Rect(
            self.rect.x + _PAD + _AXIS_W, top, width - 2 * _PAD - _AXIS_W - _NAMES_W,
            max(40, self.rect.bottom - _PAD - table_h - 22 - top),
        )
        turns = [t for s in self._series for t in (min(s.points), max(s.points))] or [0]
        self._turns = min(turns), max(turns)
        highest = max((row[self.metric] for s in self._series for row in s.points.values()), default=0)
        step = axis_step(max(1, highest), max(2, self.plot.height // 36))
        self._step, self._top = step, max(1, math.ceil(highest / step)) * step
        self._buckets = {}
        for moment in state.history.moments:
            if self._turns[0] <= moment.turn <= self._turns[1]:
                column = round((self._x(moment.turn) - self.plot.x) / _BUCKET)
                self._buckets.setdefault(column, []).append(moment)

    def _x(self, turn) -> int:
        first, last = self._turns
        return self.plot.x + round((turn - first) / max(1, last - first) * (self.plot.width - 1))

    def _y(self, value) -> int:
        return self.plot.bottom - 1 - round(value / self._top * (self.plot.height - 1))

    def curve_points(self, series: Series) -> list[tuple[int, int]]:
        """Points d'une courbe à l'écran, un par tour."""
        return [(self._x(turn), self._y(row[self.metric])) for turn, row in series.points.items()]

    def _draw_base(self, surface, state) -> None:
        """Tout ce qui ne dépend pas de la souris."""
        origin = self.rect.topleft
        shift = pygame.math.Vector2(-origin[0], -origin[1])
        panel(surface, surface.get_rect(), bg=C_PANEL_BG2)
        title = draw_text(surface, "Bilan de la partie", C_TEXT_BRIGHT, HEADING,
                          midleft=(_PAD, _HEAD_H // 2 + 2))
        first, last = self._turns
        note = f"Tours {first} à {last}"
        if first > 1:
            note += " : la sauvegarde d'origine ne retenait pas les tours précédents"
        draw_text(surface, note, C_TEXT_DIM, max_width=surface.get_width() - title.right - 80 - _RESULT_W,
                  midleft=(title.right + 16, _HEAD_H // 2 + 3))

        plot = self.plot.move(shift)
        draw_text(surface, _LABELS[self.metric][2], C_TEXT, midleft=(_PAD, _HEAD_H + _TAB_H + 14))
        area = pygame.Rect(plot.x, plot.y - _LANE_H, plot.width, plot.height + _LANE_H)
        pygame.draw.rect(surface, C_PANEL_BG, area)
        for value in range(0, self._top + 1, self._step):
            y = self._y(value) - origin[1]
            pygame.draw.line(surface, C_BORDER if value == 0 else mix(C_PANEL_BG, C_BORDER, 0.45),
                             (plot.x, y), (plot.right - 1, y))
            draw_text(surface, number(value), C_TEXT_DIM, midright=(plot.x - 6, y))
        self._draw_turns(surface, plot, origin)
        if not self._series:
            draw_text(surface, "Les courbes commenceront au prochain tour", C_TEXT_DIM,
                      center=plot.center)
        if state.victory_turn is not None and first <= state.victory_turn < last:
            x = self._x(state.victory_turn) - origin[0]
            pygame.draw.line(surface, C_GOLD, (x, plot.y), (x, plot.bottom - 1))
            side = {"topright": (x - 4, plot.y + 2)} if x > plot.centerx else {"topleft": (x + 4, plot.y + 2)}
            draw_text(surface, "Fin de la partie", C_GOLD, **side)
        for column, moments in self._buckets.items():
            kind = next(k for k in _MOMENT_GLYPHS if any(m.kind == k for m in moments))
            center = plot.x + column * _BUCKET, plot.y - _LANE_H // 2
            draw_glyph(surface, _MOMENT_GLYPHS[kind], C_RED if kind == ELIMINATION else C_TEXT_DIM,
                       center=center)
        self._draw_curves(surface, plot, origin)

    def _draw_turns(self, surface, plot, origin) -> None:
        """Graduations de l'axe des tours."""
        first, last = self._turns
        step = axis_step(max(1, last - first), max(2, plot.width // 60))
        for turn in range(math.ceil(first / step) * step, last + 1, step):
            x = self._x(turn) - origin[0]
            pygame.draw.line(surface, C_BORDER, (x, plot.bottom), (x, plot.bottom + 3))
            draw_text(surface, str(turn), C_TEXT_DIM, midtop=(x, plot.bottom + 3))
        draw_text(surface, "Tour", C_TEXT_DIM, midleft=(plot.right + 22, plot.bottom + 10))

    def _draw_curves(self, surface, plot, origin) -> None:
        """Courbes, croix des éliminés, et noms des autres au bout de leur courbe."""
        shown = []
        for series in self._series:
            points = [(x - origin[0], y - origin[1]) for x, y in self.curve_points(series)]
            draw_pattern(surface, series.color, points, series.pattern)
            if series.end is not None:
                draw_glyph(surface, "cross", SHADOW, 2, center=points[-1])
                draw_glyph(surface, "cross", series.color, center=points[-1])
            else:
                pygame.draw.rect(surface, series.color, (points[-1][0] - 2, points[-1][1] - 2, 5, 5))
                shown.append((series, points[-1]))
        heights = spread_labels([y for _, (_, y) in shown], _LABEL_GAP, plot.y + 4, plot.bottom - 6)
        for (series, (x, y)), label_y in zip(shown, heights):
            left = plot.right + 14
            pygame.draw.line(surface, series.color, (x + 3, y), (left - 3, label_y))
            draw_text(surface, series.name, C_TEXT, max_width=_NAMES_W - 14, midleft=(left, label_y))

    def _draw_buttons(self, screen, mouse_pos) -> None:
        for name, box in self.zones().items():
            hovered = box.collidepoint(mouse_pos)
            if name == "close":
                small_button(screen, box, "cross", hovered)
                continue
            if name == "result":
                face, color = button_face(screen, box, float(hovered))
                draw_text(screen, "Voir le résultat", color, max_width=face.width - 6,
                          center=face.center)
                continue
            if name == "city_states":
                active = self.with_city_states
                text = "Cités-états : moyenne" if active else "Cités-états : masquées"
            else:
                active, text = name == self.metric, _LABELS[name][0]
            face, color = button_face(screen, box, float(hovered), active=active)
            draw_text(screen, text, color, max_width=face.width - 6, center=face.center)

    # ---------- Survol ----------

    def _turn_at(self, pos) -> int | None:
        """Tour sous la souris, None hors du tracé."""
        area = self.plot.inflate(8, 0)
        area.y, area.height = area.y - _LANE_H, area.height + _LANE_H
        if not self._series or not area.collidepoint(pos):
            return None
        first, last = self._turns
        ratio = (pos[0] - self.plot.x) / max(1, self.plot.width - 1)
        return max(first, min(last, first + round(ratio * (last - first))))

    def _nearest(self, turn, pos) -> int | None:
        """Royaume dont la courbe passe le plus près de la souris, ou dont on survole la ligne."""
        for i, series in enumerate(self._series):
            if self._row_rect(i).collidepoint(pos):
                return series.key
        candidates = [s for s in self._series if turn in s.points]
        if turn is None or not candidates or pos[1] < self.plot.y:
            return None
        return min(candidates, key=lambda s: abs(self._y(s.points[turn][self.metric]) - pos[1])).key

    def _draw_hover(self, screen, state, turn, nearest, mouse_pos) -> None:
        """Repère du tour, valeurs sur les courbes et étiquette."""
        x = self._x(turn)
        pygame.draw.line(screen, C_TEXT_DIM, (x, self.plot.y - _LANE_H), (x, self.plot.bottom - 1))
        lines = [(f"Tour {turn}", C_TEXT_BRIGHT)]
        for series in self._series:
            if turn in series.points:
                value = series.points[turn][self.metric]
                size = 9 if series.key == nearest else 5
                box = pygame.Rect(0, 0, size, size)
                box.center = x, self._y(value)
                pygame.draw.rect(screen, SHADOW, box.inflate(2, 2))
                pygame.draw.rect(screen, series.color, box)
                if series.key == nearest:
                    lines.append((f"{series.name} : {number(value)}", C_TEXT))
        moments = self._buckets.get(round((x - self.plot.x) / _BUCKET), [])
        for moment in moments[:_TIP_MOMENTS]:
            lines.append((f"T{moment.turn}  {moment_text(state, moment)}",
                          C_RED if moment.kind == ELIMINATION else C_TEXT_DIM))
        if len(moments) > _TIP_MOMENTS:
            lines.append((f"et {len(moments) - _TIP_MOMENTS} de plus", C_TEXT_DIM))
        width = min(_TIP_W, max(text_width(text) for text, _ in lines) + 22)
        tip = parchment((width, len(lines) * 18 + 14))
        for i, (text, color) in enumerate(lines):
            draw_text(tip, text, ink(color), max_width=width - 20, midleft=(11, 16 + 18 * i))
        box = tip.get_rect(midleft=(x + 14, mouse_pos[1]))
        if box.right > self.plot.right:
            box.right = x - 14
        screen.blit(tip, box.clamp(self.rect.inflate(-12, -12)))

    # ---------- Résumé chiffré ----------

    def _row_rect(self, index: int) -> pygame.Rect:
        """Ligne du tableau d'une courbe ; -1 pour les intitulés."""
        top = self.rect.bottom - _PAD - (len(self._series) - index) * _ROW_H
        return pygame.Rect(self.rect.x + _PAD, top, self.rect.width - 2 * _PAD, _ROW_H)

    def _draw_table(self, screen, state, turn, nearest) -> None:
        """Une ligne par courbe : son trait, ses chiffres au tour survolé ou au dernier, son sort."""
        if not self._series:
            return
        head = self._row_rect(-1)
        name_w = 200
        step = (head.width - name_w - 250) // len(METRICS)
        rights = [head.x + name_w + step * (i + 1) for i in range(len(METRICS))]
        captures_x, outcome_x = rights[-1] + 80, rights[-1] + 98
        shown = self._turns[1] if turn is None else turn
        draw_text(screen, f"Au tour {shown}", C_GOLD, midleft=(head.x + 4, head.centery))
        for metric, right in zip(METRICS, rights):
            color = C_TEXT_BRIGHT if metric == self.metric else C_GOLD
            draw_text(screen, _LABELS[metric][1], color, midright=(right, head.centery))
        draw_text(screen, "Prises", C_GOLD, midright=(captures_x, head.centery))
        pygame.draw.line(screen, C_BORDER, (head.x, head.bottom - 1), (head.right - 1, head.bottom - 1))
        for i, series in enumerate(self._series):
            row = self._row_rect(i)
            if series.key == nearest:
                pygame.draw.rect(screen, mix(C_PANEL_BG2, C_BORDER, 0.6), row)
            y = row.centery
            draw_pattern(screen, series.color, [(row.x + 4, y), (row.x + 44, y)], series.pattern)
            draw_text(screen, series.name, C_TEXT, max_width=name_w - 56, midleft=(row.x + 52, y))
            values = series.points.get(shown)
            for metric, right in zip(METRICS, rights):
                text = "-" if values is None else number(values[metric])
                draw_text(screen, text, C_TEXT_BRIGHT if metric == self.metric else C_TEXT,
                          midright=(right, y))
            taken = [m for m in state.history.moments
                     if m.kind == CAPTURE and m.actor == series.key and m.turn <= shown]
            if series.key != _CITY_STATES:
                draw_text(screen, str(len(taken)), C_TEXT, midright=(captures_x, y))
            text, color = outcome(state, series)
            draw_text(screen, text, color, max_width=row.right - outcome_x, midleft=(outcome_x, y))
