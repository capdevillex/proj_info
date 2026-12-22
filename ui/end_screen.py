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
from ui.palette import C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_RED, C_TEXT, C_TEXT_DIM

# Raccourci de la boucle principale qui lance une nouvelle partie
NEW_GAME_KEY = pygame.K_r
_CONTINUE_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE)
# Touches laissées à la boucle principale : nouvelle partie, sauvegarde, chargement
PASSTHROUGH_KEYS = (NEW_GAME_KEY, pygame.K_F5, pygame.K_F9)
INPUT_EVENTS = (
    pygame.KEYDOWN, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL,
)

_PANEL_SIZE = (520, 280)
_DEFEATS_HEIGHT = 30  # ligne ajoutée au panneau pour nommer les joueurs vaincus
_BUTTON_SIZE = (220, 40)
_BUTTON_GAP = 20
_VEIL = (4, 6, 12, 170)  # voile assombrissant la partie en arrière-plan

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
    """Panneau modal centré, avec ses deux boutons."""

    def __init__(self):
        family = "consolas,monospace"
        self._fnt_title = pygame.font.SysFont(family, 44, bold=True)
        self._fnt_long_title = pygame.font.SysFont(family, 30, bold=True)
        self._fnt_kind = pygame.font.SysFont(family, 22, bold=True)
        self._fnt_text = pygame.font.SysFont(family, 16)
        self.continue_button = Button(0, 0, *_BUTTON_SIZE, "Continuer (Entrée)", self._fnt_text)
        self.new_game_button = Button(0, 0, *_BUTTON_SIZE, "Nouvelle partie (R)", self._fnt_text)
        self._veil = None

    def handle_event(self, event, engine) -> bool:
        """Traite une entrée pendant que l'écran est affiché.

        La nouvelle partie passe par le raccourci clavier de la boucle principale.

        Returns:
            True si l'événement est consommé et ne doit pas atteindre la partie.
        """
        if event.type not in INPUT_EVENTS:
            return False
        if event.type == pygame.KEYDOWN:
            if event.key in PASSTHROUGH_KEYS:
                return False
            if event.key in _CONTINUE_KEYS:
                engine.continue_after_end()
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.continue_button.is_clicked(event.pos):
                engine.continue_after_end()
            elif self.new_game_button.is_clicked(event.pos):
                pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=NEW_GAME_KEY))
        return True

    def draw(self, screen, state, mouse_pos=None, dt=0.016) -> None:
        """Dessine le voile, le panneau et les boutons par-dessus la partie."""
        if self._veil is None or self._veil.get_size() != screen.get_size():
            self._veil = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
            self._veil.fill(_VEIL)
        screen.blit(self._veil, (0, 0))

        summary = end_summary(state)
        panel = pygame.Rect((0, 0), _PANEL_SIZE)
        if summary.defeats:
            panel.height += _DEFEATS_HEIGHT
        panel.center = screen.get_rect().center
        pygame.draw.rect(screen, C_PANEL_BG, panel)
        pygame.draw.rect(screen, C_BORDER_LIT, panel, 1)

        accent = C_GOLD if summary.won else C_RED
        pygame.draw.rect(screen, accent, (panel.x, panel.y, panel.width, 4))
        title_font = self._fnt_title
        if title_font.size(summary.title)[0] > panel.width - 40:
            title_font = self._fnt_long_title
        lines = (
            (title_font, summary.title, accent, 58),
            (self._fnt_kind, summary.kind, C_TEXT, 106),
            (self._fnt_text, summary.reason, C_TEXT, 146),
            (self._fnt_text, summary.turn, C_TEXT_DIM, 174),
            (self._fnt_text, summary.defeats, C_RED, 206),
        )
        for font, text, color, y in lines:
            surface = font.render(text, True, color)
            screen.blit(surface, surface.get_rect(center=(panel.centerx, panel.y + y)))

        mouse_pos = mouse_pos or pygame.mouse.get_pos()
        x = panel.centerx - _BUTTON_SIZE[0] - _BUTTON_GAP // 2
        for button in (self.continue_button, self.new_game_button):
            button.set_position(x, panel.bottom - _BUTTON_SIZE[1] - 26)
            button.update(mouse_pos, dt)
            button.draw(screen)
            x += _BUTTON_SIZE[0] + _BUTTON_GAP
