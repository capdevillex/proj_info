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


def tree_layout(tree):
    """Coordonnées par profondeur. Chaque filière commence sur sa propre ligne.

    Un enfant hérite de la ligne de son premier parent, sauf si elle est occupée.
    Écriture garde une ligne libre à l'étape 2 pour ses deux liens directs à l'étape 3.
    """
    lanes = ("cartographie", "equitation", "outillage", "ecriture", "forge", "agriculture")
    preferred_rows = {key: row for row, key in enumerate(lanes)}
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

    for key in (*lanes, *tree):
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
_GUTTER = 40  # couloir des liens, à droite de chaque colonne
_CARD_GAP = 6
_MIN_CARD_H = 56
_CARD_PAD = 10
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
            width - _CLOSE_SIZE - 6, (_TITLE_H - _CLOSE_SIZE) // 2 + 1, _CLOSE_SIZE, _CLOSE_SIZE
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
                    box = pygame.Rect(10 + 28 * len(self._buttons), _TITLE_H, 24, 20)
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
        if self._buttons:
            for box, axis, direction, value in self._buttons:
                color = C_GOLD if value != self._offset[axis] else C_BORDER
                pygame.draw.rect(surface, color, box, 1)
                points = [(direction * 4, 0), (-direction * 4, -5), (-direction * 4, 5)]
                pygame.draw.polygon(surface, color, [
                    (box.centerx + point[axis], box.centery + point[1 - axis])
                    for point in points
                ])
        else:
            for i in range(self._columns):
                first = next(self._cards[key] for key, (col, _) in self._layout.items() if col == i)
                title = "DÉPART" if i == 0 else f"ÉTAPE {i + 1}"
                label = self._head_font.render(title, True, C_GOLD)
                surface.blit(label, label.get_rect(center=(first.centerx, _TITLE_H + 12)))
        surface.set_clip(self._viewport)
        links = highlighted_links(hovered)
        highlighted = {key for edge in links for key in edge}
        self._draw_links(surface, kingdom, links)
        for key, card in self._cards.items():
            self._draw_card(surface, kingdom, TECH_TREE[key], card, key == hovered, key in highlighted)
        surface.set_clip(None)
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
        x = _PADDING + title.get_width() + 20
        if x + label.get_width() < self._close_rect.x:
            surface.blit(label, (x, 8))
        hint = self._head_font.render("Échap : fermer", True, C_TEXT_DIM)
        if x + label.get_width() < self._close_rect.x - hint.get_width() - 20:
            surface.blit(hint, (self._close_rect.x - hint.get_width() - 10, 8))

        box = self._close_rect
        color = C_TEXT_BRIGHT if on_close else C_TEXT_DIM
        pygame.draw.rect(surface, color, box, 1)
        cross = box.inflate(-10, -10)
        pygame.draw.line(surface, color, cross.topleft, cross.bottomright, 2)
        pygame.draw.line(surface, color, cross.topright, cross.bottomleft, 2)

    def _draw_card(self, surface, kingdom, tech, card, hovered, highlighted) -> None:
        situation = tech_state(kingdom, tech)
        background, border, name_color, state_color = _CARD_COLORS[situation]
        large = card.height >= _LARGE_CARD_H and card.width >= 220
        name_font, text_font, _ = self._large_fonts if large else self._small_fonts
        pygame.draw.rect(surface, background, card)
        if hovered or highlighted:
            border = C_GOLD
        pygame.draw.rect(surface, border, card, 2 if hovered else 1)
        branch = _BRANCH_COLORS[BRANCHES.index(tech.branch)]
        pygame.draw.rect(surface, branch, (card.left + 3, card.top + 4, 3, card.height - 8))
        left, right = card.x + _CARD_PAD, card.right - _CARD_PAD
        name = name_font.render(tech.name, True, name_color)
        surface.blit(name, (left, card.centery - name.get_height() - 2))
        cost = str(tech.cost)
        if situation is TechState.CURRENT:
            cost = f"{int(kingdom.research_progress)}/{tech.cost}"
        if large:
            cost += " science"
        amount = text_font.render(cost, True, C_TEXT)
        label = text_font.render(situation.value, True, state_color)
        surface.blit(label, (left, card.centery + 3))
        surface.blit(amount, (right - amount.get_width(), card.centery + 3))

        if situation is TechState.CURRENT:
            ratio = min(1.0, kingdom.research_progress / tech.cost)
            bar = pygame.Rect(card.x, card.bottom - 3, card.width, 3)
            pygame.draw.rect(surface, C_BORDER, bar)
            bar.width = int(bar.width * ratio)
            pygame.draw.rect(surface, C_BLUE_ACC, bar)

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
