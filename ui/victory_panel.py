"""
Suivi des trois victoires pendant la partie : où en est le joueur courant, et ce qu'il sait des
rivaux qui lui restent à éliminer (touche V, ou bouton sous celui de la diplomatie).

Les chiffres viennent de Victory.progress. Ceux des autres royaumes restent cachés : le panneau ne
montre que les rivaux rencontrés, avec leur relation et la rumeur de l'écran de diplomatie. Les
autres sont seulement comptés, comme à la création de la partie, et leur chute n'est pas révélée.
"""

from math import ceil
from typing import NamedTuple, Optional, Tuple

import pygame

from config import GameConfig as gc
from core.relations import are_allied, status_of
from core.systems.victory import DOMINATION, TECHNOLOGY, WEALTH, Victory
from ui.diplomacy_content import STATUS_LOOK, Line, relation_label, rumor_line
from ui.fonts import HEADING, draw_text
from ui.frames import panel_image
from ui.glyphs import draw_glyph
from ui.palette import (
    C_BLUE_ACC, C_BORDER, C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT,
    C_TEXT_DIM, SHADOW,
)
from ui.rule_values import count
from ui.widgets import gauge, pennant, small_button

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_WIDTH = 700
_PAD = 14
_FOOT = 12  # marge du bas
_HEAD_H = 42
_CLOSE = 24
_TITLE_H = 28  # intitulé d'une victoire, avec son compte
_GAUGE_H = 10
_LINE_H = 18
_PIPS_H = 16  # un carreau par tour où le trésor doit tenir
_ROW_H = 36  # un rival : son nom, puis sa relation
_COLUMNS = 2
_GAP = 10  # entre deux victoires, et entre les deux colonnes de rivaux


class Rival(NamedTuple):
    """Ce que le joueur sait d'un grand royaume qu'il a rencontré."""

    name: str
    color: tuple
    fallen: bool
    symbol: str  # pictogramme de la relation, ou croix d'un royaume éliminé
    tint: tuple
    note: Line  # relation, ou rumeur d'une victoire proche


class Goal(NamedTuple):
    """Avancement vers une victoire."""

    kind: str
    title: str
    symbol: str
    color: tuple
    amount: str
    ratio: float
    lines: Tuple[Line, ...]


class Report(NamedTuple):
    """Tout ce que montre le panneau : il n'est redessiné que si cela change."""

    goals: Tuple[Goal, ...]
    rivals: Tuple[Rival, ...]
    turns: Tuple[int, int]  # tours tenus au-dessus du seuil d'or, et tours demandés
    ended: str  # rappel d'une partie déjà finie, vide sinon


def victory_report(state, player: int) -> Report:
    """Avancement du joueur vers chaque victoire, sans rien révéler de caché."""
    progress = Victory.progress(state, player)
    everyone = Victory.rivals(state, player)
    known = [k for k in everyone if state.diplomacy.knows(player, k)]
    fallen = {k for k in known if Victory.is_eliminated(state, k)}
    rivals = sorted((_rival(state, player, k, k in fallen) for k in known),
                    key=lambda rival: (rival.fallen, rival.symbol != "danger"))
    wealth = progress[WEALTH]
    ended = "" if state.victory_type is None else f"Partie déjà finie, au tour {state.victory_turn}"
    return Report(
        (_domination(state, player, everyone, known, fallen), _technology(progress[TECHNOLOGY]),
         _wealth(state, player, wealth)),
        tuple(rivals), (wealth["turns_held"], wealth["turns_target"]), ended,
    )


def _rival(state, player: int, other: int, fallen: bool) -> Rival:
    kingdom = state.get_kingdom(other)
    if fallen:
        return Rival(kingdom.name, kingdom.color, True, "cross", C_TEXT_DIM, ("Éliminé", C_TEXT_DIM))
    symbol, tint = STATUS_LOOK[status_of(state, player, other)]
    note = relation_label(state, player, other), tint
    if rumor := rumor_line(state, other):
        symbol, tint, note = "danger", C_RED, rumor
    return Rival(kingdom.name, kingdom.color, False, symbol, tint, note)


def _rivals(number: int) -> str:
    return f"{number} {'rivaux' if number > 1 else 'rival'}"


def _domination(state, player: int, everyone, known, fallen) -> Goal:
    """Le compte des chutes ignore celle d'un royaume jamais rencontré."""
    unknown, standing = len(everyone) - len(known), len(known) - len(fallen)
    parts = [f"{_rivals(standing)} rencontré{'s' if standing > 1 else ''}"] if standing else []
    if unknown:
        parts.append(f"{unknown if standing else _rivals(unknown)} "
                     f"jamais rencontré{'s' if unknown > 1 else ''}, au sort inconnu")
    if not everyone:
        line = "Aucun rival : cette victoire est hors d'atteinte", C_TEXT_DIM
    elif not parts:
        line = "Tous vos rivaux sont tombés", C_GREEN
    else:
        line = f"À éliminer : {' et '.join(parts)}", C_TEXT
    lines = [line]
    if any(are_allied(state, player, k) for k in known if k not in fallen):
        lines.append(("Vos alliés comptent aussi parmi les rivaux", C_TEXT_DIM))
    return Goal(DOMINATION, "Domination", "swords", C_RED,
                f"{len(fallen)} / {_rivals(len(everyone))}",
                len(fallen) / len(everyone) if everyone else 0.0, tuple(lines))


def _technology(entry: dict) -> Goal:
    left = entry["target"] - entry["current"]
    line = (f"Encore {count(left, 'technologie')} à acquérir", C_TEXT) if left else (
        "Toutes les technologies sont acquises", C_GREEN)
    return Goal(TECHNOLOGY, "Technologie", "science", C_BLUE_ACC,
                f"{entry['current']} / {entry['target']}", entry["ratio"], (line,))


def _wealth(state, player: int, entry: dict) -> Goal:
    goal, held, turns = entry["target"], entry["turns_held"], entry["turns_target"]
    missing = ceil(goal - entry["current"])
    kept = f"{held} {'tours tenus' if held > 1 else 'tour tenu'} sur {turns}"
    if missing > 0 and held:
        lines = [(f"{kept}, perdus si le trésor finit ce tour sous le seuil : il manque {missing} or",
                  C_RED)]
    elif missing > 0:
        lines = [(f"Il manque {missing} or, à garder ensuite {count(turns, 'tour')} de suite", C_TEXT)]
    elif held < turns:
        lines = [(f"Seuil atteint : {kept}, encore {turns - held}", C_GREEN)]
    else:
        lines = [(f"Seuil tenu pendant {count(turns, 'tour')}", C_GREEN)]
    room = state.player_resources[player].capacity("gold")
    if room < goal:
        lines.append((f"Vos villes ne gardent que {room} or : il faut d'autres villes ou entrepôts",
                      C_GOLD))
    return Goal(WEALTH, "Richesse", "coins", C_GOLD, f"{goal - missing} / {goal} or",
                entry["ratio"], tuple(lines))


class VictoryPanel:
    """Panneau posé sur la carte, dont la hauteur suit le contenu."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._bounds = None
        self._report = self._drawn_key = self._surface = None

    def toggle(self, state) -> None:
        """Ouvre le panneau pour le joueur courant, ou le ferme."""
        self.visible = not self.visible
        self._refresh(state)

    def close(self) -> None:
        self.visible = False

    def set_bounds(self, bounds) -> None:
        """Centre le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds != self._bounds:
            self._bounds = bounds
            if self._report is not None:
                self._layout()

    def _refresh(self, state) -> None:
        """Relit la partie, qui peut changer à tout moment du tour."""
        report = victory_report(state, state.current_player) if self.visible else None
        if report != self._report:
            self._report = report
            if report is not None:
                self._layout()

    def _layout(self) -> None:
        report, (left, top, right, bottom) = self._report, self._bounds
        width = min(_MAX_WIDTH, right - left - 2 * _MARGIN)
        fixed = _HEAD_H + _PIPS_H + 4 + 2 * _GAP + _FOOT
        fixed += sum(_TITLE_H + _GAUGE_H + 4 + _LINE_H * len(goal.lines) for goal in report.goals)
        rows = -(-len(report.rivals) // _COLUMNS)
        self._rows = max(0, min(rows, (bottom - top - 2 * _MARGIN - fixed) // _ROW_H))
        self.rect = pygame.Rect(0, 0, width, fixed + self._rows * _ROW_H)
        self.rect.center = (left + right) // 2, (top + bottom) // 2

    # ---------- Souris ----------

    def contains(self, pos) -> bool:
        """Le panneau est ouvert et recouvre ce point."""
        return self.visible and self.rect.collidepoint(pos)

    def close_rect(self) -> pygame.Rect:
        """Emprise de la croix à l'écran."""
        return pygame.Rect(self.rect.right - _CLOSE - _PAD, self.rect.y + 10, _CLOSE, _CLOSE)

    def click(self, pos) -> None:
        if self.close_rect().collidepoint(pos):
            self.close()

    # ---------- Dessin ----------

    def draw(self, screen, state, mouse_pos) -> None:
        """Dessine l'avancement du joueur courant, si le panneau est ouvert."""
        self._refresh(state)
        if not self.visible:
            return
        key = self._report, self.rect.size, self.close_rect().collidepoint(mouse_pos)
        if key != self._drawn_key:
            self._surface, self._drawn_key = self._build(key[-1]), key
        screen.blit(self._surface, self.rect)

    def _build(self, on_close: bool):
        surface = panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        report, right = self._report, self.rect.width - _PAD
        close = self.close_rect().move(-self.rect.x, -self.rect.y)
        title = draw_text(surface, "Victoires", C_TEXT_BRIGHT, HEADING, midleft=(_PAD, 22))
        small_button(surface, close, "cross", on_close)
        draw_text(surface, report.ended, C_GOLD, max_width=close.x - title.right - 24,
                  midright=(close.x - 12, 22))
        y = _HEAD_H
        for goal in report.goals:
            y = self._draw_goal(surface, goal, y, right)
            if goal.kind == DOMINATION:
                self._draw_rivals(surface, y)
                y += self._rows * _ROW_H
            y += _GAP
        return surface

    def _draw_goal(self, surface, goal: Goal, y: int, right: int) -> int:
        """Une victoire : intitulé et compte, jauge, explications. Rend l'ordonnée où elle finit."""
        middle = y + _TITLE_H // 2
        icon = draw_glyph(surface, goal.symbol, goal.color, 2, midleft=(_PAD, middle))
        draw_text(surface, goal.title, C_TEXT_BRIGHT, HEADING,
                  midleft=(max(icon.right, _PAD + 20) + 6, middle))
        draw_text(surface, goal.amount, goal.color, HEADING, midright=(right, middle))
        y += _TITLE_H
        gauge(surface, pygame.Rect(_PAD, y, right - _PAD, _GAUGE_H), goal.ratio, goal.color)
        y += _GAUGE_H + 4
        if goal.kind == WEALTH:
            self._draw_turns(surface, y, right)
            y += _PIPS_H + 4
        for text, color in goal.lines:
            draw_text(surface, text, color, max_width=right - _PAD, midleft=(_PAD, y + _LINE_H // 2))
            y += _LINE_H
        return y

    def _draw_turns(self, surface, y: int, right: int) -> None:
        """Un carreau par tour demandé, plein et coché s'il a été tenu."""
        held, turns = self._report.turns
        width = right - _PAD
        for i in range(turns):
            x = _PAD + i * width // turns
            box = pygame.Rect(x, y, _PAD + (i + 1) * width // turns - x - 3, _PIPS_H)
            if i == turns - 1:
                box.width += 3
            pygame.draw.rect(surface, SHADOW, box)
            pygame.draw.rect(surface, C_GOLD if i < held else C_BORDER, box.inflate(-2, -2),
                             0 if i < held else 1)
            if i < held:
                draw_glyph(surface, "check", SHADOW, center=box.center)

    def _draw_rivals(self, surface, top: int) -> None:
        """Rivaux rencontrés, sur deux colonnes ; s'il en manque, la dernière case dit combien."""
        rivals, room = self._report.rivals, self._rows * _COLUMNS
        shown = rivals if len(rivals) <= room else rivals[:max(0, room - 1)]
        width = (self.rect.width - 2 * _PAD - _GAP) // _COLUMNS
        for i in range(min(room, len(rivals))):
            row, column = divmod(i, _COLUMNS)
            x, y = _PAD + column * (width + _GAP), top + row * _ROW_H
            if i >= len(shown):
                draw_text(surface, f"Et {len(rivals) - len(shown)} autres rivaux rencontrés",
                          C_TEXT_DIM, max_width=width, midleft=(x, y + _ROW_H // 2))
                return
            rival = shown[i]
            pennant(surface, pygame.Rect(x, y + 5, 16, _ROW_H - 10), rival.color)
            left, end = x + 24, x + width
            draw_text(surface, rival.name, C_TEXT_DIM if rival.fallen else C_TEXT_BRIGHT,
                      max_width=end - left, midleft=(left, y + 11))
            icon = draw_glyph(surface, rival.symbol, rival.tint, midleft=(left, y + 27))
            text, color = rival.note
            draw_text(surface, text, color, max_width=end - icon.right - 5,
                      midleft=(icon.right + 5, y + 27))
