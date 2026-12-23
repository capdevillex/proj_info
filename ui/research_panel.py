"""
Panneau de recherche : l'arbre technologique, une colonne par étape.

Les fonctions du haut lisent l'état de la recherche, sans pygame ; la classe
ResearchPanel ne s'occupe que de la mise en page et du dessin. Le lancement d'une
recherche reste à la charge de l'appelant (voir UIManager), qui passe par le moteur.
"""

import math
from enum import Enum

import pygame

from core.systems.research import Research
from ui.fonts import HEADING, TEXT, draw_text, text_width
from ui.frames import notched, panel_image
from ui.glyphs import draw_glyph
from ui.labels import names_label
from ui.palette import (
    C_BLUE_ACC,
    C_BORDER,
    C_BORDER_LIT,
    C_GOLD,
    C_GREEN,
    C_PANEL_BG2,
    C_RED,
    C_TEXT,
    C_TEXT_BRIGHT,
    C_TEXT_DIM,
    SHADOW,
    mix,
)
from ui.tooltip_content import TooltipSection
from ui.widgets import gauge, small_button
from world.technology import BRANCHES, TECH_TREE

_NAMES_CHARS = 42  # longueur d'une énumération de technologies

# --- État de la recherche ---


class TechState(Enum):
    """Situation d'une technologie pour un royaume ; la valeur est le libellé affiché."""

    DONE = "Acquise"
    CURRENT = "En cours"
    QUEUED = "En file"
    AVAILABLE = "Disponible"
    LOCKED = "Verrouillée"


def tech_state(kingdom, tech) -> TechState:
    """Situation de la technologie pour ce royaume."""
    if tech.id in kingdom.researched:
        return TechState.DONE
    if tech.id == kingdom.current_research:
        return TechState.CURRENT
    if tech.id in kingdom.research_queue:
        return TechState.QUEUED
    if Research.can_research(kingdom, tech.id):
        return TechState.AVAILABLE
    return TechState.LOCKED


def missing_prerequisites(kingdom, tech) -> set[str]:
    """Identifiants de toutes les technologies à acquérir avant celle-ci, indirectes comprises."""
    missing = set()
    for tech_id in tech.prerequisites:
        if tech_id not in kingdom.researched:
            missing |= {tech_id} | missing_prerequisites(kingdom, TECH_TREE[tech_id])
    return missing


def remaining_science(kingdom, tech) -> float:
    """Science à produire pour acquérir la technologie, sans compter ses prérequis.

    Les points déjà accumulés servent à la prochaine recherche, quelle qu'elle soit : ils
    ne sont donc pas déduits d'une technologie verrouillée.
    """
    if not Research.can_research(kingdom, tech.id):
        return tech.cost
    return tech.cost - kingdom.research_progress


def estimated_turns(points: float, science_per_turn: float) -> int | None:
    """Nombre de tours pour produire ces points, None si le royaume n'a pas de science."""
    if science_per_turn <= 0:
        return None
    return max(1, math.ceil(points / science_per_turn))


def turns_label(turns: int | None) -> str:
    """Durée affichée : « 3 tours », ou « sans science » si elle est infinie."""
    if turns is None:
        return "sans science"
    return f"{turns} tour{'s' if turns > 1 else ''}"


class CardAction(Enum):
    """Boutons d'une carte survolée ; la valeur est leur pictogramme."""

    EARLIER = "left"
    LATER = "right"
    REMOVE = "cross"
    ADD = "plus"


_STEPS = {CardAction.EARLIER: -1, CardAction.LATER: 1}


def card_actions(kingdom, tech) -> tuple[CardAction, ...]:
    """Boutons utiles sur la carte d'une technologie."""
    situation = tech_state(kingdom, tech)
    if situation in (TechState.CURRENT, TechState.QUEUED):
        if not kingdom.research_queue:
            return (CardAction.REMOVE,)
        return CardAction.EARLIER, CardAction.LATER, CardAction.REMOVE
    if situation is TechState.LOCKED or situation is TechState.AVAILABLE and kingdom.current_research:
        return (CardAction.ADD,)
    return ()


def action_error(kingdom, tech, action: CardAction) -> str | None:
    """Raison pour laquelle un bouton est sans effet, ou None."""
    step = _STEPS.get(action)
    return None if step is None else Research.move_error(kingdom, tech.id, step)


def _action_line(kingdom, tech, action: CardAction) -> tuple:
    """Ce que fera le bouton survolé, ou pourquoi il est sans effet."""
    error = action_error(kingdom, tech, action)
    if error:
        return error, C_RED
    text = {
        CardAction.EARLIER: "Avancer d'un rang dans la file",
        CardAction.LATER: "Reculer d'un rang dans la file",
        CardAction.REMOVE: "Retirer de la file",
        CardAction.ADD: "Ajouter à la fin de la file",
    }[action]
    others = [TECH_TREE[key].name for key in Research.dependents(kingdom, tech.id)]
    if action is CardAction.REMOVE and others:
        text += f", avec {names_label(others, _NAMES_CHARS)}"
    return text, C_GOLD


def _usage_lines(kingdom, tech) -> list[tuple]:
    """Ce que fait un clic sur la carte."""
    situation = tech_state(kingdom, tech)
    if situation is TechState.LOCKED:
        added = Research.missing_chain(kingdom, tech.id)[:-1]
        text = "Cliquer pour l'ajouter à la file"
        if added:
            text += f", après {names_label([TECH_TREE[key].name for key in added], _NAMES_CHARS)}"
        return [(text, C_GOLD)]
    if situation is TechState.AVAILABLE and not kingdom.current_research:
        return [("Cliquer pour lancer la recherche", C_GOLD)]
    if situation in (TechState.AVAILABLE, TechState.QUEUED) and Research.can_research(kingdom, tech.id):
        lines = [("Cliquer pour la rechercher tout de suite", C_GOLD)]
        if situation is TechState.AVAILABLE:
            lines.append(("Maj + clic : l'ajouter à la file", C_GOLD))
        return lines
    return []


def queue_label(state, kingdom) -> str:
    """Longueur et durée de la file, vide si une seule recherche est prévue."""
    if not kingdom.research_queue:
        return ""
    durations = Research.schedule(state, kingdom)
    last = list(durations.values())[-1]
    return f"File : {len(durations)} technologies, {turns_label(last)}"


# Lignes choisies pour que les liens ne traversent aucune carte ; les autres se déduisent
_ROWS = {
    "cartographie": 0, "ambassades": 1, "outillage": 2, "ecriture": 3, "forge": 4,
    "agriculture": 6, "equitation": 1, "armures": 4, "phalange": 5, "medecine": 6,
    "intendance": 5,
}


def tree_layout(tree):
    """Coordonnées par profondeur : la colonne est l'étape, la ligne celle de la filière.

    Un enfant hérite de la ligne de son premier parent, ou de la première libre en dessous.
    Écriture garde une ligne libre à l'étape 2 pour ses deux liens directs à l'étape 3.
    """
    preferred_rows = _ROWS
    positions = {}
    occupied = set()

    def place(key):
        if key in positions:
            return positions[key]
        parents = [place(parent) for parent in tree[key].prerequisites]
        column = 1 + max((col for col, _ in parents), default=-1)
        row = preferred_rows.get(key, parents[0][1] if parents else 0)
        while (column, row) in occupied:
            row += 1
        positions[key] = column, row
        occupied.add((column, row))
        return column, row

    for key in (*preferred_rows, *tree):
        if key in tree:
            place(key)
    return positions


def highlighted_links(hovered):
    """Arêtes des chemins qui aboutissent à la carte ou en partent."""
    links = set()
    if hovered is None:
        return links
    for backwards in (True, False):
        pending = [hovered]
        while pending:
            key = pending.pop()
            neighbours = (TECH_TREE[key].prerequisites if backwards else
                          [t.id for t in TECH_TREE.values() if key in t.prerequisites])
            for other in neighbours:
                edge = (other, key) if backwards else (key, other)
                if edge not in links:
                    links.add(edge)
                    pending.append(other)
    return links


def technology_section(state, kingdom, tech, action: CardAction = None) -> TooltipSection:
    """Détail d'une technologie, pour son infobulle, ou celui du bouton survolé sur sa carte."""
    if action is not None:
        return TooltipSection(tech.name, (_action_line(kingdom, tech, action),), C_BLUE_ACC)
    science = Research.science_per_turn(state, kingdom.kingdom_id)
    situation = tech_state(kingdom, tech)
    lines = [(tech.description, C_TEXT)]
    if situation is TechState.QUEUED:
        turns = Research.schedule(state, kingdom)[tech.id]
        rank = Research.plan(kingdom).index(tech.id) + 1
        lines.append((f"Rang {rank}, coût {tech.cost} : acquise dans {turns_label(turns)}"
                      if turns else f"Rang {rank}, coût {tech.cost}", C_BLUE_ACC))
    for tech_id in tech.prerequisites:
        acquired = tech_id in kingdom.researched
        mark = "acquise" if acquired else "à acquérir"
        lines.append(
            (f"Requiert {TECH_TREE[tech_id].name} ({mark})", C_GREEN if acquired else C_RED)
        )
    if situation is TechState.LOCKED:
        path = tech.cost + sum(
            TECH_TREE[tech_id].cost for tech_id in missing_prerequisites(kingdom, tech)
        )
        turns = estimated_turns(path - kingdom.research_progress, science)
        lines.append((f"Avec ses prérequis : {turns_label(turns)}", C_TEXT_DIM))
    lines += _usage_lines(kingdom, tech)
    return TooltipSection(tech.name, tuple(lines), C_BLUE_ACC)


# --- Mise en page et dessin ---

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (1080, 660)
_PADDING = 12
_TITLE_H = 40
_BRANCH_H = 20
_GUTTER = 40  # couloir des liens, à droite de chaque colonne
_CARD_GAP = 6
_MIN_CARD_H = 47
_CARD_PAD = 10
_CLOSE_SIZE = 24
_ARROW = 4
_ACTION_SIZE = 20  # boutons d'une carte survolée
_BADGE = 18  # numéro d'ordre dans la file
_LARGE_CARD_H = 76  # hauteur de carte à partir de laquelle on utilise la grande police

_BRANCH_COLORS = ((206, 74, 62), (226, 172, 72), (92, 152, 200))

# État -> (fond, bordure, nom, texte de l'état, pictogramme)
_CARD_COLORS = {
    TechState.DONE: ((44, 54, 34), (112, 142, 74), C_TEXT_BRIGHT, C_GREEN, "check"),
    TechState.CURRENT: ((38, 58, 70), C_BLUE_ACC, C_TEXT_BRIGHT, C_BLUE_ACC, "hourglass"),
    TechState.QUEUED: ((54, 52, 56), mix(C_BORDER, C_BLUE_ACC, 0.6), C_TEXT_BRIGHT, C_BLUE_ACC, "list"),
    TechState.AVAILABLE: ((92, 65, 49), C_BORDER_LIT, C_TEXT_BRIGHT, C_GOLD, "science"),
    TechState.LOCKED: ((38, 27, 27), C_BORDER, C_TEXT_DIM, C_TEXT_DIM, "lock"),
}


class ResearchPanel:
    """Arbre des technologies, affiché par-dessus la carte."""

    def __init__(self):
        self.visible = False
        self._layout = tree_layout(TECH_TREE)
        self._columns = 1 + max(col for col, _ in self._layout.values())
        self._rows = 1 + max(row for _, row in self._layout.values())
        self._offset = [0, 0]
        self._buttons = []
        self._bounds = None
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._close_rect = pygame.Rect(0, 0, 0, 0)
        self._cards = {}  # tech_id -> Rect, relatif au panneau
        self._surface = None
        self._drawn_key = None  # contenu de la surface en cache

    def toggle(self) -> None:
        """Ouvre ou ferme le panneau."""
        self.visible = not self.visible

    def close(self) -> None:
        """Ferme le panneau."""
        self.visible = False

    def set_bounds(self, bounds) -> None:
        """Centre le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds == self._bounds:
            return
        self._bounds = bounds
        self._drawn_key = None
        left, top, right, bottom = bounds
        width = min(_MAX_SIZE[0], right - left - 2 * _MARGIN)
        height = min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN)
        self.rect = pygame.Rect(0, 0, width, height)
        self.rect.center = ((left + right) // 2, (top + bottom) // 2)
        self._close_rect = pygame.Rect(
            width - _CLOSE_SIZE - _PADDING, (_TITLE_H - _CLOSE_SIZE) // 2 + 3, _CLOSE_SIZE, _CLOSE_SIZE
        )

        cards_top = _TITLE_H + _BRANCH_H + _CARD_GAP
        self._viewport = pygame.Rect(_PADDING, cards_top, max(1, width - 2 * _PADDING),
                                     max(1, height - cards_top - _PADDING))
        pitch = max(_MIN_CARD_H + _CARD_GAP, (self._viewport.height + _CARD_GAP) // self._rows)
        step = max(205, (self._viewport.width + _GUTTER) // self._columns)
        limits = (max(0, self._columns * step - _GUTTER - self._viewport.width),
                  max(0, self._rows * pitch - _CARD_GAP - self._viewport.height))
        self._buttons = []
        for axis, (limit, distance) in enumerate(zip(limits, (step, pitch))):
            self._offset[axis] = min(self._offset[axis], limit)
            if limit:
                for direction in (-1, 1):
                    box = pygame.Rect(_PADDING + 28 * len(self._buttons), _TITLE_H, 24, 22)
                    delta = min(distance, self._viewport.size[axis])
                    value = max(0, min(limit, self._offset[axis] + direction * delta))
                    self._buttons.append((box, axis, direction, value))
        self._cards = {
            key: pygame.Rect(_PADDING + col * step - self._offset[0],
                             cards_top + row * pitch - self._offset[1],
                             step - _GUTTER, pitch - _CARD_GAP)
            for key, (col, row) in self._layout.items()
        }

    def scroll_at(self, pos):
        """Déplace le contenu d'une ligne ou d'une colonne sur clic d'une flèche."""
        for box, axis, _, value in self._buttons:
            if box.collidepoint(self._local(pos)):
                self._offset[axis] = value
                bounds, self._bounds = self._bounds, None
                self.set_bounds(bounds)
                return True
        return False

    def tooltip_span(self, pos):
        key = self.tech_at(pos)
        if key:
            card = self._cards[key].clip(self._viewport).move(self.rect.topleft)
            return card.left, card.right
        return None

    def card_rect(self, tech_id: str) -> pygame.Rect:
        """Partie visible de la carte d'une technologie, à l'écran ; vide si elle a défilé."""
        card = self._cards[tech_id].clip(self._viewport)
        return card.move(self.rect.topleft)

    # Zones sensibles, en coordonnées de l'écran

    def _local(self, pos) -> tuple[int, int]:
        return pos[0] - self.rect.x, pos[1] - self.rect.y

    def contains(self, pos) -> bool:
        """Le panneau est ouvert et recouvre ce point."""
        return self.visible and self.rect.collidepoint(pos)

    def tech_at(self, pos) -> str | None:
        """Identifiant de la technologie dont la carte est sous ce point, ou None."""
        if not self.contains(pos):
            return None
        local = self._local(pos)
        if not self._viewport.collidepoint(local):
            return None
        return next((i for i, card in self._cards.items() if card.collidepoint(local)), None)

    def _action_rects(self, tech_id: str, actions) -> dict:
        """Boutons d'une carte, alignés à droite sur sa seconde ligne, relatifs au panneau."""
        card, count = self._cards[tech_id], len(actions)
        y = self._rows_of(card, False)[1] - _ACTION_SIZE // 2
        left = card.right - _CARD_PAD + 4 - count * (_ACTION_SIZE + 2)
        return {
            action: pygame.Rect(left + i * (_ACTION_SIZE + 2), y, _ACTION_SIZE, _ACTION_SIZE)
            for i, action in enumerate(actions)
        }

    def action_rect(self, kingdom, tech_id: str, action: CardAction) -> pygame.Rect | None:
        """Emprise à l'écran d'un bouton de carte, None s'il n'est pas proposé."""
        rects = self._action_rects(tech_id, card_actions(kingdom, TECH_TREE[tech_id]))
        return rects[action].move(self.rect.topleft) if action in rects else None

    def action_at(self, kingdom, pos) -> CardAction | None:
        """Bouton de carte sous ce point, ou None."""
        tech_id = self.tech_at(pos)
        if tech_id is None:
            return None
        rects = self._action_rects(tech_id, card_actions(kingdom, TECH_TREE[tech_id]))
        return next((a for a, box in rects.items() if box.collidepoint(self._local(pos))), None)

    def is_on_close_button(self, pos) -> bool:
        """Le point est sur la croix de fermeture."""
        return self.contains(pos) and self._close_rect.collidepoint(self._local(pos))

    # Dessin

    def draw(self, screen, state, mouse_pos) -> None:
        """Dessine le panneau pour le joueur courant, s'il est ouvert."""
        kingdom = state.get_kingdom(state.current_player)
        if not self.visible or kingdom is None:
            return
        science = Research.science_per_turn(state, kingdom.kingdom_id)
        hovered = self.tech_at(mouse_pos)
        action = self.action_at(kingdom, mouse_pos)
        on_close = self.is_on_close_button(mouse_pos)
        # L'image n'est reconstruite que si son contenu change
        key = (
            kingdom.kingdom_id, frozenset(kingdom.researched), kingdom.current_research,
            tuple(kingdom.research_queue), kingdom.research_progress, science, hovered, action,
            on_close,
        )
        if key != self._drawn_key:
            self._surface = self._build(state, kingdom, science, hovered, action, on_close)
            self._drawn_key = key
        screen.blit(self._surface, self.rect)

    def _build(self, state, kingdom, science, hovered, action, on_close):
        surface = panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        self._draw_header(surface, science, queue_label(state, kingdom), on_close)
        if self._buttons:
            for box, axis, direction, value in self._buttons:
                arrow = (("left", "right"), ("up", "down"))[axis][direction > 0]
                small_button(surface, box, arrow, muted=value == self._offset[axis])
        else:
            for i in range(self._columns):
                first = next(self._cards[key] for key, (col, _) in self._layout.items() if col == i)
                title = "Départ" if i == 0 else f"Étape {i + 1}"
                draw_text(surface, title, C_GOLD, center=(first.centerx, _TITLE_H + 12))
        surface.set_clip(self._viewport)
        links = highlighted_links(hovered)
        highlighted = {key for edge in links for key in edge}
        self._draw_links(surface, kingdom, links)
        durations = Research.schedule(state, kingdom)
        for key, card in self._cards.items():
            self._draw_card(surface, kingdom, TECH_TREE[key], card, key == hovered,
                            key in highlighted, durations)
        if hovered:
            self._draw_actions(surface, kingdom, hovered, action)
        surface.set_clip(None)
        return surface

    def _draw_header(self, surface, science, queue, on_close) -> None:
        middle = _TITLE_H // 2 + 3
        title = draw_text(surface, "Recherche", C_TEXT_BRIGHT, HEADING,
                          midleft=(_PADDING + 2, middle - 1))
        if science > 0:
            text, color = f"Science : +{science:.4g} par tour", C_GREEN
        else:
            text, color = "Fondez une ville pour produire de la science", C_RED
        x = title.right + 20
        if x + text_width(text) < self._close_rect.x:
            x = draw_text(surface, text, color, midleft=(x, middle)).right
        if queue and x + 20 + text_width(queue) < self._close_rect.x:
            x = draw_text(surface, queue, C_BLUE_ACC, midleft=(x + 20, middle)).right
        hint = "Échap : fermer"
        if x < self._close_rect.x - text_width(hint) - 20:
            draw_text(surface, hint, C_TEXT_DIM, midright=(self._close_rect.x - 10, middle))
        small_button(surface, self._close_rect, "cross", on_close)

    @staticmethod
    def _is_large(card) -> bool:
        return card.height >= _LARGE_CARD_H and card.width >= 220

    @classmethod
    def _rows_of(cls, card, current: bool) -> tuple[int, int]:
        """Hauteurs du nom et de l'état ; la jauge de la recherche en cours les remonte."""
        large = cls._is_large(card)
        first = card.centery - (16 if large else 11) - 5 * current
        return first, first + (27 if large else 20)

    def _draw_actions(self, surface, kingdom, tech_id, hovered) -> None:
        """Boutons de la carte survolée, à la place de son coût ou de sa durée."""
        tech = TECH_TREE[tech_id]
        rects = self._action_rects(tech_id, card_actions(kingdom, tech))
        for action, box in rects.items():
            muted = action_error(kingdom, tech, action) is not None
            small_button(surface, box, action.value, action is hovered and not muted, muted)

    def _draw_card(self, surface, kingdom, tech, card, hovered, highlighted, durations) -> None:
        situation = tech_state(kingdom, tech)
        background, border, name_color, state_color, symbol = _CARD_COLORS[situation]
        large = self._is_large(card)
        notched(surface, SHADOW, card)
        frame = card.inflate(-2, -2)
        notched(surface, C_GOLD if hovered or highlighted else border, frame)
        width = 2 if hovered else 1
        pygame.draw.rect(surface, mix(background, C_BORDER_LIT, 0.18 * hovered),
                         frame.inflate(-2 * width, -2 * width))
        branch = _BRANCH_COLORS[BRANCHES.index(tech.branch)]
        pygame.draw.rect(surface, branch, (card.left + 4, card.top + 4, 5, card.height - 8))

        left, right = card.x + _CARD_PAD + 6, card.right - _CARD_PAD
        current = situation is TechState.CURRENT
        first, second = self._rows_of(card, current)
        name_right = right
        if tech.id in durations and kingdom.research_queue:
            name_right = self._draw_rank(surface, card, first, list(durations).index(tech.id) + 1) - 4
        draw_text(surface, tech.name, name_color, HEADING if large else TEXT, name_right - left,
                  midleft=(left, first))
        cost = f"{int(kingdom.research_progress)}/{tech.cost}" if current else str(tech.cost)
        icon = draw_glyph(surface, symbol, state_color, 2 if large else 1, midleft=(left, second))
        draw_text(surface, situation.value, state_color, midleft=(icon.right + 6, second))
        if situation is TechState.QUEUED:
            detail = turns_label(durations[tech.id])
        else:
            detail = f"{cost} science" if large else cost
        if not (hovered and card_actions(kingdom, tech)):  # ses boutons prennent cette place
            draw_text(surface, detail, C_TEXT, midright=(right, second))
        if current:
            gauge(surface, pygame.Rect(left, card.bottom - (14 if large else 11), right - left, 7),
                  kingdom.research_progress / tech.cost, C_BLUE_ACC)

    @staticmethod
    def _draw_rank(surface, card, y, rank: int) -> int:
        """Numéro d'ordre dans la file, au coin de la carte. Rend son bord gauche."""
        box = pygame.Rect(0, 0, max(_BADGE, text_width(str(rank)) + 8), _BADGE)
        box.midright = card.right - _CARD_PAD + 4, y
        notched(surface, SHADOW, box, 1)
        pygame.draw.rect(surface, C_BLUE_ACC, box.inflate(-2, -2))
        draw_text(surface, str(rank), SHADOW, center=box.center)
        return box.left

    # Liens de prérequis

    def _draw_links(self, surface, kingdom, highlighted) -> None:
        links = [(source, tech.id) for tech in TECH_TREE.values() for source in tech.prerequisites]
        for source, target in sorted(links, key=lambda edge: edge in highlighted):
            color = C_GREEN if source in kingdom.researched else C_BORDER_LIT
            if (source, target) in highlighted:
                color = C_GOLD
            start, end = self._cards[source], self._cards[target]
            # Les liaisons longues empruntent la ligne laissée libre par Écriture.
            # Donner à chaque prérequis son propre point d'entrée, du haut vers le bas.
            parents = sorted(TECH_TREE[target].prerequisites, key=lambda p: self._cards[p].centery)
            offset = parents.index(source) * 2 - len(parents) + 1
            y = end.centery + offset * 10
            x = end.left - _GUTTER // 2 + offset * 5
            out = y if start.centery == end.centery else start.centery
            if self._layout[target][0] - self._layout[source][0] > 1 and start.centery < y:
                out = start.centery + 20
            points = [(start.right, out), (x, out), (x, y), (end.left - 1, y)]
            pygame.draw.lines(surface, color, False, points, 2)
            tail = end.left - _ARROW - 1
            pygame.draw.polygon(surface, color, [
                (end.left - 1, y), (tail, y - _ARROW), (tail, y + _ARROW)
            ])
