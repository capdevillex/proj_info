"""
Écran de fin de partie : victoire ou défaite, puis continuer ou recommencer.

Le contenu (end_summary) est une fonction pure, séparée du dessin. Dans la boucle
principale, tant que GameEngine.game_over_pending est vrai :
    if end_screen.handle_event(event, game_engine):
        continue  # l'événement est consommé
    ...
    end_screen.draw(screen, state)
"""

from typing import NamedTuple

import pygame

from core.systems.victory import DOMINATION, ELIMINATION, TECHNOLOGY, WEALTH
from ui.button import Button
from ui.fonts import DISPLAY, HEADING, TEXT, TITLE, draw_text, text_width
from ui.frames import panel as draw_panel
from ui.palette import C_GOLD, C_RED, C_TEXT, C_TEXT_DIM
from ui.stats_screen import STATS_KEY, StatsScreen

# Raccourci de la boucle principale qui lance une nouvelle partie
NEW_GAME_KEY = pygame.K_r
_CONTINUE_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
# Touches laissées à la boucle principale : nouvelle partie, sauvegarde, chargement
PASSTHROUGH_KEYS = (NEW_GAME_KEY, pygame.K_F5, pygame.K_F9)
INPUT_EVENTS = (
    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL,
)

_PANEL_SIZE = (520, 280)
_DEFEATS_HEIGHT = 30  # ligne ajoutée au panneau pour nommer les joueurs vaincus
_BUTTON_SIZE = (220, 40)
_BUTTON_GAP = 20
INPUT_DELAY = 0.8  # secondes pendant lesquelles l'écran qui apparaît ignore les entrées
_STATS_H = 46  # ligne du bouton des graphiques, sous les deux autres
_VEIL = (16, 9, 8, 175)  # voile assombrissant la partie en arrière-plan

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


class EndScreen:
    """Panneau modal centré, avec ses boutons."""

    def __init__(self, stats: StatsScreen = None):
        """
        Args:
            stats: écran des graphiques que la boucle principale affiche au besoin
        """
        self.stats = stats or StatsScreen()
        self.stats_button = Button(0, 0, 2 * _BUTTON_SIZE[0] + _BUTTON_GAP, 34, "Bilan de la partie (B)")
        self.continue_button = Button(0, 0, *_BUTTON_SIZE, "Continuer (Entrée)", HEADING, primary=True)
        self.new_game_button = Button(0, 0, *_BUTTON_SIZE, "Nouvelle partie (R)", HEADING)
        self._veil = None
        self._shown = None  # état dont la fin est affichée
        self._age = 0.0  # temps depuis lequel elle l'est
        self._pressed = None  # où le bouton de la souris a été pressé sur cet écran

    def _watch(self, state) -> None:
        """Repart de zéro quand l'écran apparaît pour une autre partie."""
        if state is not self._shown:
            self._shown, self._age, self._pressed = state, 0.0, None

    def handle_event(self, event, engine) -> bool:
        """Traite une entrée pendant que l'écran est affiché.

        La nouvelle partie passe par le raccourci clavier de la boucle principale. Pendant
        INPUT_DELAY, tout est ignoré : une touche ou un clic déjà en route au moment où la
        partie s'achève (pendant le tour des IA, par exemple) ne doit pas fermer l'écran
        avant qu'on l'ait vu. Un clic ne compte que s'il a aussi commencé après ce délai.

        Returns:
            True si l'événement est consommé et ne doit pas atteindre la partie.
        """
        if event.type not in INPUT_EVENTS:
            return False
        self._watch(engine.state)
        if self._age < INPUT_DELAY:
            return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._pressed = event.pos
        if event.type == pygame.KEYDOWN:
            if event.key in PASSTHROUGH_KEYS:
                return False
            if event.key in _CONTINUE_KEYS:
                engine.continue_after_end()
            elif event.key == STATS_KEY:
                self.stats.open(engine.state)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            pressed, self._pressed = self._pressed, None
            button = next((b for b in (self.continue_button, self.stats_button,
                                       self.new_game_button) if b.is_clicked(event.pos)), None)
            if pressed is None or button is None or not button.is_clicked(pressed):
                return True
            if button is self.continue_button:
                engine.continue_after_end()
            elif button is self.stats_button:
                self.stats.open(engine.state)
            else:
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=NEW_GAME_KEY))
        return True

    def draw(self, screen, state, mouse_pos=None, dt=0.016) -> None:
        """Dessine le voile, le panneau et les boutons par-dessus la partie."""
        if self._veil is None or self._veil.get_size() != screen.get_size():
            self._veil = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
            self._veil.fill(_VEIL)
        screen.blit(self._veil, (0, 0))
        self._watch(state)
        self._age += dt

        summary = end_summary(state)
        panel = pygame.Rect((0, 0), _PANEL_SIZE)
        if summary.defeats:
            panel.height += _DEFEATS_HEIGHT
        panel.height += _STATS_H
        panel.center = screen.get_rect().center
        draw_panel(screen, panel)

        accent = C_GOLD if summary.won else C_RED
        long_title = text_width(summary.title, DISPLAY) > panel.width - 60
        lines = (
            (TITLE if long_title else DISPLAY, summary.title, accent, 52),
            (HEADING, summary.kind, C_TEXT, 96),
            (TEXT, summary.reason, C_TEXT, 136),
            (TEXT, summary.turn, C_TEXT_DIM, 162),
            (TEXT, summary.defeats, C_RED, 192),
        )
        for role, text, color, y in lines:
            draw_text(screen, text, color, role, panel.width - 40,
                      center=(panel.centerx, panel.y + y))

        mouse_pos = mouse_pos or pygame.mouse.get_pos()
        x = panel.centerx - _BUTTON_SIZE[0] - _BUTTON_GAP // 2
        for button in (self.continue_button, self.new_game_button):
            button.set_position(x, panel.bottom - _BUTTON_SIZE[1] - 26 - _STATS_H)
            button.update(mouse_pos, dt)
            button.draw(screen)
            x += _BUTTON_SIZE[0] + _BUTTON_GAP
        self.stats_button.set_position(self.continue_button.rect.x, panel.bottom - 34 - 24)
        self.stats_button.update(mouse_pos, dt)
        self.stats_button.draw(screen)
