"""
Écran de fin de partie, plein écran : le résultat, le classement des royaumes et la suite.

Le contenu (end_summary, standings) vient de fonctions pures, séparées du dessin. Il s'ouvre
de lui-même quand la partie s'achève, se cache le temps de regarder la carte, et se rouvre
depuis le bilan. Dans la boucle principale :
    if end_screen.handle_event(event, game_engine):
        continue  # l'événement est consommé
    ...
    end_screen.draw(screen, state)  # ne dessine rien tant qu'il est fermé
"""

from typing import NamedTuple

import pygame

from config import GameConfig as gc
from core.history import LAND
from core.systems.victory import DOMINATION, ELIMINATION, TECHNOLOGY, WEALTH, Victory
from ui.backdrop import draw_backdrop
from ui.button import Button
from ui.fonts import DISPLAY, HEADING, TEXT, draw_text, text_image, text_width
from ui.frames import panel as draw_panel
from ui.palette import (
    C_BORDER, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW,
    mix, text_on,
)
from ui.stats_screen import (
    STATS_KEY, StatsScreen, build_series, draw_pattern, moment_text, number, readable,
)
from ui.widgets import banner

# Raccourci de la boucle principale qui lance une nouvelle partie
NEW_GAME_KEY = pygame.K_r
_CONTINUE_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
# Touches laissées à la boucle principale : nouvelle partie, sauvegarde, chargement
PASSTHROUGH_KEYS = (NEW_GAME_KEY, pygame.K_F5, pygame.K_F9)
INPUT_EVENTS = (
    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL,
)

INPUT_DELAY = 0.8  # secondes pendant lesquelles l'écran qui apparaît ignore les entrées
_RESULT, _MAP = "result", "map"  # l'écran en entier, ou sa seule barre au-dessus de la carte

_MAX_SIZE = (1040, 680)
_MARGIN, _PAD = 10, 16
_BUTTON_H, _BUTTON_GAP = 36, 8
_ROW_H = 21
_NAME_X = 52  # début d'un nom au classement, après son rang et son trait
_TITLE_H = 74  # le mot Victoire ou Défaite, à double taille
_PREVIEW_MIN_H = 96  # en dessous, l'aperçu du bilan est laissé de côté
_BAR_H = 52  # barre qui reste quand on regarde la carte
# Colonnes du classement : (intitulé, part de la largeur)
_COLUMNS = (
    ("Royaume", 0.27), ("Villes", 0.08), ("Tuiles", 0.09), ("Troupes", 0.1), ("Techs", 0.08),
    ("Or", 0.1), ("Sort", 0.28),
)

VICTORY_LABELS = {
    DOMINATION: "Domination",
    TECHNOLOGY: "Technologie",
    WEALTH: "Richesse",
    ELIMINATION: "Élimination",
}

_REASONS = {
    DOMINATION: "{name} : tous les royaumes rivaux sont tombés.",
    TECHNOLOGY: "{name} : l'arbre technologique est achevé.",
    WEALTH: "{name} : un trésor sans égal.",
    ELIMINATION: "Votre royaume n'a plus ni ville ni colon.",
}
_ALL_ELIMINATED = "Plus aucun joueur n'a de ville ni de colon."  # à plusieurs humains


class EndSummary(NamedTuple):
    """Textes de l'écran de fin."""

    won: bool
    title: str
    kind: str
    reason: str
    turn: str
    defeats: str = ""  # joueurs humains vaincus, précisés s'ils sont plusieurs à jouer


def end_summary(state) -> EndSummary:
    """Décrit la fin de partie enregistrée dans l'état.

    Du point de vue du joueur s'il est seul ; sinon, victoire et défaites sont nommées.
    """
    if len(state.human_ids) > 1:
        return _shared_summary(state)
    won = state.winner == state.current_player
    kingdom = state.get_kingdom(state.winner)
    name = kingdom.name if kingdom else "Personne"
    return EndSummary(
        won=won,
        title="Victoire" if won else "Défaite",
        kind=VICTORY_LABELS.get(state.victory_type, state.victory_type),
        reason=_REASONS.get(state.victory_type, "{name}").format(name=name),
        turn=f"Tour {state.victory_turn}",
    )


def _shared_summary(state) -> EndSummary:
    """Fin d'une partie à plusieurs joueurs humains, qui regardent le même écran."""
    winner = state.get_kingdom(state.winner)
    losers = [state.get_kingdom(kid).name for kid in state.human_ids if kid != state.winner]
    return EndSummary(
        won=state.winner in state.human_ids,
        title=f"Victoire : {winner.name}" if winner else "Défaite générale",
        kind=VICTORY_LABELS.get(state.victory_type, state.victory_type),
        reason=(
            _REASONS.get(state.victory_type, "{name}").format(name=winner.name)
            if winner else _ALL_ELIMINATED
        ),
        turn=f"Tour {state.victory_turn}",
        defeats=f"Défaite : {', '.join(losers)}",
    )


class Standing(NamedTuple):
    """Une ligne du classement final."""

    kingdom_id: int
    name: str
    color: tuple
    cities: int
    land: int
    troops: int
    techs: int
    gold: int
    fate: str  # vainqueur, éliminé, ou vide


def standings(state) -> list[Standing]:
    """Classement des grands royaumes : le vainqueur, les survivants, puis les éliminés."""
    fallen = {m.actor: m.turn for m in state.history.moments if m.kind == ELIMINATION}
    rows = []
    for kingdom in Victory.great_kingdoms(state):
        kid = kingdom.kingdom_id
        cities = [c for c in state.cities if c.owner == kid]
        out = Victory.is_eliminated(state, kid)
        if kid == state.winner:
            fate = "Vainqueur"
        elif out:
            fate = f"Éliminé, tour {fallen[kid]}" if kid in fallen else "Éliminé"
        else:
            fate = ""
        row = Standing(
            kid, kingdom.name, kingdom.color, len(cities), sum(len(c.tile_ids) for c in cities),
            sum(u.owner == kid for u in state.units), len(kingdom.researched),
            round(state.player_resources.get(kid, {}).get("gold", 0)), fate,
        )
        order = (kid != state.winner, out, -fallen.get(kid, 0), -row.cities, -row.land,
                 -row.techs, -row.gold, kid)
        rows.append((order, row))
    return [row for _, row in sorted(rows)]


def city_states_line(state) -> str:
    """Ce qu'il reste des cités-états, qui ne sont pas classées ; vide s'il n'y en avait pas."""
    ids = [k.kingdom_id for k in state.kingdoms if k.is_city_state]
    if not ids:
        return ""
    standing = sum(any(c.owner == kid for c in state.cities) for kid in ids)
    return f"Cités-états encore debout : {standing} sur {len(ids)}"


def can_continue(state) -> bool:
    """La partie peut se poursuivre : un joueur humain a encore une ville ou un colon."""
    return not Victory.all_humans_eliminated(state)


class EndScreen:
    """Écran plein, avec ses boutons ; une simple barre quand on regarde la carte."""

    def __init__(self, stats: StatsScreen = None, on_home=None):
        """
        Args:
            stats: écran des graphiques que la boucle principale affiche au besoin
            on_home: retour à l'accueil ; sans elle, le bouton est absent
        """
        self.stats = stats or StatsScreen()
        self._on_home = on_home

        def button(text, **options):
            return Button(0, 0, 10, _BUTTON_H, text, **options)

        self.continue_button = button("Continuer (Entrée)", primary=True)
        self.stats_button = button("Voir le bilan (B)")
        self.map_button = button("Voir la carte (Échap)")
        self.new_game_button = button("Nouvelle partie (R)")
        self.home_button = button("Accueil")
        self.bar = pygame.Rect(0, 0, 0, 0)
        self._state = None  # partie suivie
        self._mode = None  # _RESULT, _MAP ou None (fermé)
        self._announced = False  # la fin de cette partie a déjà ouvert l'écran
        self._recalled = False  # rouvert par le joueur après avoir continué
        self._age = 0.0  # temps depuis lequel il est ouvert
        self._pressed = None  # où le bouton de la souris a été pressé sur cet écran
        self._key = self._base = None  # image sans les boutons, en cache

    # ---------- Ouverture ----------

    @property
    def visible(self) -> bool:
        """L'écran couvre toute la fenêtre."""
        return self._mode == _RESULT

    @property
    def watching(self) -> bool:
        """La partie est finie et le joueur regarde la carte, la barre de retour affichée."""
        return self._mode == _MAP

    def sync(self, state) -> None:
        """Suit la partie affichée : ouvre l'écran quand elle s'achève, le ferme quand elle change."""
        if state is not self._state:
            self._state, self._announced, self._key = state, False, None
            self.close()
        pending = state.victory_type is not None and not state.end_acknowledged
        if pending and not self._announced:
            self._announced = True
            self._open(recalled=False)
        elif not pending and self._mode is not None and not self._recalled:
            self.close()

    def recall(self, state) -> None:
        """Rouvre l'écran d'une partie finie, à la demande du joueur."""
        self.sync(state)
        if state.victory_type is not None:
            self._open(recalled=state.end_acknowledged)

    def close(self) -> None:
        self._mode, self._recalled, self._pressed = None, False, None

    def _open(self, recalled: bool) -> None:
        self._mode, self._recalled, self._pressed = _RESULT, recalled, None
        self._age, self._key = 0.0, None

    # ---------- Entrées ----------

    def handle_event(self, event, engine, passing: bool = False) -> bool:
        """Traite une entrée tant que l'écran ou sa barre sont affichés.

        La nouvelle partie passe par le raccourci clavier de la boucle principale. Pendant
        INPUT_DELAY, tout est ignoré : une touche ou un clic déjà en route au moment où la
        partie s'achève (pendant le tour des IA, par exemple) ne doit pas fermer l'écran
        avant qu'on l'ait vu. Un clic ne compte que s'il a aussi commencé après ce délai.

        Args:
            passing: l'écran de passage de main attend sous la barre, et reçoit le reste

        Returns:
            True si l'événement est consommé et ne doit pas atteindre la partie.
        """
        self.sync(engine.state)
        if self._mode is None or event.type not in INPUT_EVENTS:
            return False
        if self._age < INPUT_DELAY:
            return True
        if event.type == pygame.KEYDOWN:
            if event.key in PASSTHROUGH_KEYS:
                return False
            if passing:
                return False
            if event.key in _CONTINUE_KEYS:
                self._continue(engine)
            elif event.key == pygame.K_ESCAPE:
                self._toggle_map()
            elif event.key == STATS_KEY:
                self.stats.open(engine.state)
        elif event.type == pygame.MOUSEWHEEL:
            return self._mode == _RESULT  # sur la carte, la molette zoome
        elif event.button == 1:
            if event.type == pygame.MOUSEBUTTONDOWN:
                self._pressed = event.pos
            else:
                self._click(event.pos, engine)
        return not (passing and not self.bar.collidepoint(event.pos))

    def _click(self, pos, engine) -> None:
        pressed, self._pressed = self._pressed, None
        button = next((b for b in self._buttons(engine.state) if b.is_clicked(pos)), None)
        if pressed is None or button is None or not button.is_clicked(pressed):
            return
        if button is self.continue_button:
            self._continue(engine)
        elif button is self.stats_button:
            self.stats.open(engine.state)
        elif button is self.map_button:
            self._toggle_map()
        elif button is self.new_game_button:
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=NEW_GAME_KEY))
        else:
            self._on_home()

    def _continue(self, engine) -> None:
        if self._recalled:
            self.close()
        elif can_continue(engine.state):
            engine.continue_after_end()
            self.close()

    def _toggle_map(self) -> None:
        if self._recalled:
            self.close()  # la partie a repris : il n'y a qu'à fermer
        else:
            self._mode = _MAP if self._mode == _RESULT else _RESULT

    # ---------- Dessin ----------

    def _buttons(self, state) -> list:
        """Boutons affichés, dans l'ordre, avec leur intitulé du moment."""
        if self._recalled:
            self.continue_button.text = "Revenir à la partie"
        elif self._mode == _MAP:
            self.continue_button.text = "Continuer à jouer"
        else:
            self.continue_button.text = "Continuer (Entrée)"
        going_on = self._recalled or can_continue(state)
        shown = [self.continue_button] if going_on else []
        if self._mode == _MAP:
            self.map_button.text = "Résultat (Échap)"
            return [self.map_button, *shown, self.stats_button, self.new_game_button]
        self.map_button.text = "Voir la carte (Échap)"
        shown.append(self.stats_button)
        if not self._recalled:
            shown.append(self.map_button)
        shown.append(self.new_game_button)
        if self._on_home:
            shown.append(self.home_button)
        return shown

    def layout(self, size, state) -> pygame.Rect:
        """Place les boutons dans une fenêtre de cette taille ; rend le panneau ou la barre."""
        width = min(_MAX_SIZE[0], size[0] - 2 * _MARGIN)
        if self._mode == _MAP:
            panel = pygame.Rect(0, 0, min(820, width), _BAR_H)
            panel.midbottom = size[0] // 2, size[1] - gc.STATUS_H - _MARGIN
        else:
            panel = pygame.Rect(0, 0, width, min(_MAX_SIZE[1], size[1] - 2 * _MARGIN))
            panel.center = size[0] // 2, size[1] // 2
        buttons = self._buttons(state)
        room = panel.width - 2 * _PAD - _BUTTON_GAP * (len(buttons) - 1)
        each = min(210, room // len(buttons))
        x = panel.centerx - (each * len(buttons) + _BUTTON_GAP * (len(buttons) - 1)) // 2
        y = panel.y + 8 if self._mode == _MAP else panel.bottom - _PAD - _BUTTON_H
        for button in buttons:
            button.set_size(each, _BUTTON_H)
            button.set_position(x, y)
            x += each + _BUTTON_GAP
        self.bar = panel
        return panel

    def draw(self, screen, state, mouse_pos=None, dt=0.016) -> None:
        """Dessine l'écran ou sa barre par-dessus la partie ; rien s'il est fermé."""
        self.sync(state)
        if self._mode is None:
            return
        self._age += dt
        panel = self.layout(screen.get_size(), state)
        if self._mode == _MAP:
            draw_panel(screen, panel)
        else:
            key = (screen.get_size(), state.turn, len(state.history.moments), self._recalled)
            if key != self._key:
                self._key = key
                self._base = pygame.Surface(screen.get_size())
                self._draw_result(self._base, state, panel)
            screen.blit(self._base, (0, 0))
        mouse_pos = mouse_pos or pygame.mouse.get_pos()
        for button in self._buttons(state):
            button.update(mouse_pos, dt)
            button.draw(screen)

    def _draw_result(self, surface, state, panel) -> None:
        """Tout ce qui ne dépend pas de la souris : titre, raison, classement et aperçu."""
        summary = end_summary(state)
        draw_backdrop(surface)  # opaque : rien de la carte ne transparaît
        draw_panel(surface, panel)
        inner = panel.inflate(-2 * _PAD, -2 * _PAD)
        accent = C_GOLD if summary.won else C_RED

        headline = "Victoire" if summary.won else "Défaite"
        image = text_image(headline, accent, DISPLAY)
        image = pygame.transform.scale_by(image, 2)
        surface.blit(image, image.get_rect(midtop=(inner.centerx, inner.y - 6)))
        y = inner.y + _TITLE_H

        winner = state.get_kingdom(state.winner)
        color = winner.color if winner else C_PANEL_BG2
        name = f"{winner.name} l'emporte" if winner else "Aucun vainqueur"
        line = f"{name} · {summary.kind} · {summary.turn}"
        cloth = pygame.Rect(0, y, min(inner.width, max(480, text_width(line, HEADING) + 60)), 40)
        cloth.centerx = inner.centerx
        area = banner(surface, cloth, color)
        draw_text(surface, line, text_on(color), HEADING, area.width, center=area.center)
        y = cloth.bottom + 14
        for text, tint in ((summary.reason, C_TEXT), (summary.defeats, C_RED)):
            if text:
                draw_text(surface, text, tint, TEXT, inner.width, center=(inner.centerx, y))
                y += 19

        bottom = panel.bottom - _PAD - _BUTTON_H - 8
        y = self._draw_table(surface, state, pygame.Rect(inner.x, y - 2, inner.width, bottom - y + 2))
        if bottom - y >= _PREVIEW_MIN_H:
            self._draw_preview(surface, state, pygame.Rect(inner.x, y + 4, inner.width, bottom - y - 4))

    def _draw_table(self, surface, state, area) -> int:
        """Classement ; rend la hauteur atteinte."""
        rows = standings(state)
        note = city_states_line(state)
        row_h = min(_ROW_H, (area.height - (18 if note else 0)) // (len(rows) + 1))
        edges, x = [], area.x
        for _, share in _COLUMNS:
            edges.append((x, int(area.width * share)))
            x += int(area.width * share)

        def write(values, color, y, height):
            for i, ((left, width), text) in enumerate(zip(edges, values)):
                anchor = ({"midleft": (left + _NAME_X, y + height // 2)} if i == 0 else
                          {"midright": (left + width - 6, y + height // 2)} if i < len(edges) - 1 else
                          {"midleft": (left + 14, y + height // 2)})
                draw_text(surface, text, color, TEXT, width - (_NAME_X + 6 if i == 0 else 14),
                          **anchor)

        # Le trait de chaque royaume est celui de sa courbe : il sert de légende à l'aperçu
        lines = {s.key: s for s in build_series(state)}
        y = area.y
        write([title for title, _ in _COLUMNS], C_TEXT_DIM, y, row_h)
        y += row_h
        pygame.draw.line(surface, C_BORDER, (area.x, y), (area.right - 1, y))
        for rank, row in enumerate(rows, 1):
            if row.kingdom_id == state.winner:
                pygame.draw.rect(surface, mix(C_PANEL_BG, C_GOLD, 0.18), (area.x, y + 1, area.width, row_h))
            draw_text(surface, str(rank), C_TEXT_DIM, midright=(area.x + 14, y + row_h // 2))
            line = lines.get(row.kingdom_id)
            draw_pattern(surface, readable(row.color), [
                (area.x + 20, y + row_h // 2), (area.x + 44, y + row_h // 2),
            ], line.pattern if line else (), 3)
            write(
                [row.name, number(row.cities), number(row.land), number(row.troops),
                 number(row.techs), number(row.gold), row.fate],
                C_GOLD if row.kingdom_id == state.winner else
                C_TEXT_DIM if row.fate else C_TEXT, y, row_h,
            )
            y += row_h
        if note:
            draw_text(surface, note, C_TEXT_DIM, TEXT, area.width, topleft=(area.x + 4, y + 2))
            y += 18
        return y

    def _draw_preview(self, surface, state, area) -> None:
        """Aperçu du bilan : le territoire tour après tour, et les derniers faits marquants."""
        pygame.draw.line(surface, C_BORDER, area.topleft, (area.right - 1, area.y))
        facts_w = min(340, area.width * 2 // 5)
        facts = pygame.Rect(area.right - facts_w, area.y + 6, facts_w, area.height - 6)
        chart = pygame.Rect(area.x, area.y + 6, area.width - facts_w - _PAD, area.height - 6)
        draw_text(surface, "Territoire au fil des tours", C_TEXT_BRIGHT, topleft=chart.topleft)
        plot = pygame.Rect(chart.x, chart.y + 22, chart.width, chart.height - 22)
        pygame.draw.rect(surface, C_PANEL_BG, plot)
        series = [s for s in build_series(state) if s.points]
        turns = [t for s in series for t in s.points]
        if turns and max(turns) > min(turns):
            first, last = min(turns), max(turns)
            top = max(row[LAND] for s in series for row in s.points.values()) or 1
            inside = plot.inflate(-8, -8)
            for line in series:
                points = [
                    (inside.x + (turn - first) * (inside.width - 1) // (last - first),
                     inside.bottom - 1 - round(row[LAND] / top * (inside.height - 1)))
                    for turn, row in line.points.items()
                ]
                draw_pattern(surface, readable(line.color), points, line.pattern)
        else:
            draw_text(surface, "Pas encore de courbe", C_TEXT_DIM, center=plot.center)
        draw_text(surface, "Derniers faits", C_TEXT_BRIGHT, topleft=facts.topleft)
        count = max(0, (facts.height - 22) // 18)
        latest = state.history.moments[-count:] if count else []
        for i, moment in enumerate(reversed(latest)):
            draw_text(surface, f"Tour {moment.turn} : {moment_text(state, moment)}", C_TEXT_DIM,
                      TEXT, facts.width, topleft=(facts.x, facts.y + 22 + 18 * i))
        if not latest:
            draw_text(surface, "Aucun", C_TEXT_DIM, topleft=(facts.x, facts.y + 22))
