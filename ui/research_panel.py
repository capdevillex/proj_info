"""
Panneau de recherche : l'arbre technologique, une colonne par branche.

Les fonctions du haut lisent l'état de la recherche, sans pygame ; la classe
ResearchPanel ne s'occupe que de la mise en page et du dessin. Le lancement d'une
recherche reste à la charge de l'appelant (voir UIManager), qui passe par le moteur.
"""

import math
from enum import Enum

import pygame

from core.systems.research import Research
from ui.notifications import wrap_text
from ui.palette import (
    C_BLUE_ACC,
    C_BORDER,
    C_BORDER_LIT,
    C_GOLD,
    C_GREEN,
    C_PANEL_BG,
    C_PANEL_BG2,
    C_RED,
    C_TEXT,
    C_TEXT_BRIGHT,
    C_TEXT_DIM,
)
from ui.tooltip_content import TooltipSection
from world.technology import BRANCHES, TECH_TREE

# --- État de la recherche ---


class TechState(Enum):
    """Situation d'une technologie pour un royaume ; la valeur est le libellé affiché."""

    DONE = "Acquise"
    CURRENT = "En cours"
    AVAILABLE = "Disponible"
    LOCKED = "Verrouillée"


def tech_state(kingdom, tech) -> TechState:
    """Situation de la technologie pour ce royaume."""
    if tech.id in kingdom.researched:
        return TechState.DONE
    if tech.id == kingdom.current_research:
        return TechState.CURRENT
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
    if tech_state(kingdom, tech) is TechState.LOCKED:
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


def branch_order(branch: str) -> list:
    """Technologies d'une branche, chacune placée dès que possible après ses prérequis."""
    techs = [tech for tech in TECH_TREE.values() if tech.branch == branch]
    ids = {tech.id for tech in techs}
    ordered = []

    def place(tech):
        """Place la technologie, puis celles de la branche qu'elle finit de débloquer."""
        ordered.append(tech)
        for child in techs:
            needed = ids.intersection(child.prerequisites)
            if tech.id in needed and needed <= {t.id for t in ordered}:
                place(child)

    for tech in techs:
        if not ids.intersection(tech.prerequisites):
            place(tech)
    return ordered


def technology_section(state, kingdom, tech) -> TooltipSection:
    """Détail d'une technologie, pour son infobulle."""
    science = Research.science_per_turn(state, kingdom.kingdom_id)
    situation = tech_state(kingdom, tech)
    lines = [(tech.description, C_TEXT)]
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
    elif situation is TechState.AVAILABLE:
        lines.append(("Cliquer pour lancer la recherche", C_GOLD))
    return TooltipSection(tech.name, tuple(lines), C_BLUE_ACC)


# --- Mise en page et dessin ---

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (1080, 660)
_PADDING = 8
_TITLE_H = 28
_BRANCH_H = 20
_GUTTER = 22  # couloir des liens, à droite de chaque colonne
_CARD_GAP = 5
_CARD_PAD = 5
_CLOSE_SIZE = 18
_ARROW = 4
_LARGE_CARD_H = 85  # hauteur de carte à partir de laquelle on utilise les grandes polices

_BRANCH_COLORS = ((180, 35, 45), (200, 160, 70), (70, 130, 180))

# État -> (fond, bordure, nom, texte de l'état)
_CARD_COLORS = {
    TechState.DONE: ((18, 40, 30), C_GREEN, C_TEXT_BRIGHT, C_GREEN),
    TechState.CURRENT: ((20, 42, 68), C_BLUE_ACC, C_TEXT_BRIGHT, C_BLUE_ACC),
    TechState.AVAILABLE: ((28, 36, 52), C_BORDER_LIT, C_TEXT_BRIGHT, C_GOLD),
    TechState.LOCKED: (C_PANEL_BG, C_BORDER, C_TEXT_DIM, C_TEXT_DIM),
}


class ResearchPanel:
    """Arbre des technologies, affiché par-dessus la carte."""

    def __init__(self):
        def fonts(name_size, text_size):
            """(police des noms, police des textes, hauteur d'une ligne de texte)"""
            text = pygame.font.SysFont("consolas,monospace", text_size)
            return (
                pygame.font.SysFont("consolas,monospace", name_size, bold=True),
                text,
                text_size + 1,
            )

        self.visible = False
        self._title_font = pygame.font.SysFont("consolas,monospace", 17, bold=True)
        self._head_font = pygame.font.SysFont("consolas,monospace", 13)
        self._small_fonts = fonts(13, 12)
        self._large_fonts = fonts(17, 14)

        self._columns = [branch_order(branch) for branch in BRANCHES]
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
            width - _CLOSE_SIZE - 6, (_TITLE_H - _CLOSE_SIZE) // 2 + 1, _CLOSE_SIZE, _CLOSE_SIZE
        )

        cards_top = _TITLE_H + _BRANCH_H + _CARD_GAP
        rows = max(len(column) for column in self._columns)
        pitch = (height - cards_top - _PADDING + _CARD_GAP) // rows
        card_w = (width - 2 * _PADDING) // len(self._columns) - _GUTTER
        self._cards = {
            tech.id: pygame.Rect(
                _PADDING + i * (card_w + _GUTTER), cards_top + row * pitch,
                card_w, pitch - _CARD_GAP,
            )
            for i, column in enumerate(self._columns)
            for row, tech in enumerate(column)
        }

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
        return next((i for i, card in self._cards.items() if card.collidepoint(local)), None)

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
        on_close = self.is_on_close_button(mouse_pos)
        # L'image n'est reconstruite que si son contenu change
        key = (
            kingdom.kingdom_id, frozenset(kingdom.researched), kingdom.current_research,
            kingdom.research_progress, science, hovered, on_close,
        )
        if key != self._drawn_key:
            self._surface = self._build(kingdom, science, hovered, on_close)
            self._drawn_key = key
        screen.blit(self._surface, self.rect)

    def _build(self, kingdom, science, hovered, on_close):
        surface = pygame.Surface(self.rect.size)
        surface.fill(C_PANEL_BG2)
        self._draw_header(surface, science, on_close)
        for i, column in enumerate(self._columns):
            first = self._cards[column[0].id]
            band = pygame.Rect(first.x, _TITLE_H, first.width, _BRANCH_H - 2)
            pygame.draw.rect(surface, _BRANCH_COLORS[i % len(_BRANCH_COLORS)], band)
            label = self._head_font.render(BRANCHES[i].upper(), True, C_TEXT_BRIGHT)
            surface.blit(label, label.get_rect(center=band.center))
        self._draw_links(surface, kingdom, hovered)
        for tech_id, card in self._cards.items():
            self._draw_card(surface, kingdom, TECH_TREE[tech_id], card, science, hovered)
        pygame.draw.rect(surface, C_BORDER_LIT, surface.get_rect(), 1)
        return surface

    def _draw_header(self, surface, science, on_close) -> None:
        title = self._title_font.render("Recherche", True, C_TEXT_BRIGHT)
        surface.blit(title, (_PADDING, 5))
        if science > 0:
            text, color = f"Science : +{science:.4g} par tour", C_GREEN
        else:
            text, color = "Fondez une ville pour produire de la science", C_RED
        label = self._head_font.render(text, True, color)
        surface.blit(label, (_PADDING + title.get_width() + 20, 8))
        hint = self._head_font.render("Échap : fermer", True, C_TEXT_DIM)
        surface.blit(hint, (self._close_rect.x - hint.get_width() - 10, 8))

        box = self._close_rect
        color = C_TEXT_BRIGHT if on_close else C_TEXT_DIM
        pygame.draw.rect(surface, color, box, 1)
        cross = box.inflate(-10, -10)
        pygame.draw.line(surface, color, cross.topleft, cross.bottomright, 2)
        pygame.draw.line(surface, color, cross.topright, cross.bottomleft, 2)

    def _draw_card(self, surface, kingdom, tech, card, science, hovered) -> None:
        situation = tech_state(kingdom, tech)
        background, border, name_color, state_color = _CARD_COLORS[situation]
        large = card.height >= _LARGE_CARD_H
        name_font, text_font, line_h = self._large_fonts if large else self._small_fonts
        if tech.id == hovered and situation is TechState.AVAILABLE:
            border = C_TEXT_BRIGHT
        pygame.draw.rect(surface, background, card)
        pygame.draw.rect(surface, border, card, 1)

        left, right = card.x + _CARD_PAD, card.right - _CARD_PAD
        name = name_font.render(tech.name, True, name_color)
        surface.blit(name, (left, card.y + 2))
        cost = text_font.render(f"{tech.cost} science", True, C_TEXT_DIM)
        surface.blit(cost, (right - cost.get_width(), card.y + 3))

        y = card.y + 2 + name.get_height()
        effect_color = C_TEXT_DIM if situation is TechState.LOCKED else C_TEXT
        for line in wrap_text(tech.description, right - left, lambda t: text_font.size(t)[0]):
            surface.blit(text_font.render(line, True, effect_color), (left, y))
            y += line_h

        text = situation.value
        if situation is TechState.CURRENT:
            text += f" {int(kingdom.research_progress)}/{tech.cost}"
        if situation is not TechState.DONE:
            turns = estimated_turns(remaining_science(kingdom, tech), science)
            text += f" · {turns_label(turns)}"
        label = text_font.render(text, True, state_color)
        surface.blit(label, (left, card.bottom - line_h - 3))

        if situation is TechState.CURRENT:
            ratio = min(1.0, kingdom.research_progress / tech.cost)
            bar = pygame.Rect(card.x, card.bottom - 3, card.width, 3)
            pygame.draw.rect(surface, C_BORDER, bar)
            bar.width = int(bar.width * ratio)
            pygame.draw.rect(surface, C_BLUE_ACC, bar)

    # Liens de prérequis

    def _links(self) -> list[tuple]:
        """Liens (prérequis, technologie, couloir) ; un couloir longe chaque colonne à droite."""
        column_of = {tech.id: i for i, column in enumerate(self._columns) for tech in column}
        return [
            (source, tech.id, min(column_of[source], column_of[tech.id]))
            for column in self._columns
            for tech in column
            for source in tech.prerequisites
        ]

    def _lanes(self, links) -> dict:
        """Abscisse du trait vertical de chaque prérequis dans chaque couloir.

        Les liens d'un même prérequis partagent leur trait ; deux prérequis dont les
        traits se chevaucheraient en ont des différents.
        """
        lanes = {}
        for gutter, column in enumerate(self._columns):
            spans = {}  # prérequis -> (haut, bas)
            for source, target, link_gutter in links:
                if link_gutter == gutter:
                    ys = [self._exit_y(source), self._entry_y(target), *spans.get(source, ())]
                    spans[source] = (min(ys), max(ys))
            tracks = []  # bas du dernier trait de chaque voie
            track_of = {}
            for source, (top, bottom) in sorted(spans.items(), key=lambda item: item[1]):
                free = next((i for i, end in enumerate(tracks) if end < top), len(tracks))
                tracks[free:free + 1] = [bottom]
                track_of[source] = free
            left = self._cards[column[0].id].right
            for source, track in track_of.items():
                lanes[source, gutter] = left + (track + 1) * _GUTTER // (len(tracks) + 1)
        return lanes

    def _exit_y(self, tech_id: str) -> int:
        """Ordonnée de départ des liens, dans le bas de la carte."""
        card = self._cards[tech_id]
        return card.y + card.height * 7 // 10

    def _entry_y(self, tech_id: str) -> int:
        """Ordonnée d'arrivée des liens, dans le haut de la carte."""
        card = self._cards[tech_id]
        return card.y + card.height * 3 // 10

    def _draw_links(self, surface, kingdom, hovered) -> None:
        links = self._links()
        lanes = self._lanes(links)
        # Les liens de la carte survolée passent au-dessus des autres
        links.sort(key=lambda link: hovered in link[:2])
        for source, target, gutter in links:
            color = C_GREEN if source in kingdom.researched else C_BORDER_LIT
            if hovered in (source, target):
                color = C_GOLD
            x = lanes[source, gutter]
            start, end = self._cards[source], self._cards[target]
            start_x = start.right if start.right <= x else start.left
            from_left = end.right > x  # la carte cible est à droite du couloir
            end_x = end.left - 1 if from_left else end.right
            y_out, y_in = self._exit_y(source), self._entry_y(target)
            points = [(start_x, y_out), (x, y_out), (x, y_in), (end_x, y_in)]
            pygame.draw.lines(surface, color, False, points, 2)
            tail = end_x - _ARROW if from_left else end_x + _ARROW
            arrow = [(end_x, y_in), (tail, y_in - _ARROW), (tail, y_in + _ARROW)]
            pygame.draw.polygon(surface, color, arrow)
