"""
Unités sélectionnées ensemble : choix, nombre affiché, et panneau en bas à gauche de la carte.

UnitSelector retient la sélection ; ce module la change et la montre. Un groupe compte au moins
deux unités : une seule redevient la sélection ordinaire, avec ses tuiles bleues et rouges.
"""

from collections import Counter

import pygame

from config import GameConfig as gc
from ui.animation import unit_shift
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel
from ui.labels import unit_label
from ui.palette import C_BORDER_LIT, C_GOLD, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, SHADOW
from ui.terrain import PIXELS_PER_CELL
from ui.ui_utils import compute_tile_size, tile_position
from ui.view_mode import visible_tile_ids
from world.selector import UnitSelector

_WIDTH = 330
_PAD = 12
_MARGIN = 12  # écart avec les bords de la carte
_LINE_H = 19
_UNIT_BOX = 10  # côté de la zone d'une unité que le rectangle doit toucher, en pixels du monde


def choose_units(selector: UnitSelector, units, state) -> None:
    """Sélectionne des unités, sans trahir les ennemis que cache le brouillard."""
    selector.select_units(units, state)
    selector.attackable_tiles = visible_tile_ids(state, selector.attackable_tiles)


def plural(count: int, noun: str) -> str:
    """« 1 unité », « 3 unités »."""
    return f"{count} {noun}{'s' if count > 1 else ''}"


def _composition(units) -> str:
    """« 3 × Soldat, 2 × Archer », du plus au moins nombreux."""
    counts = Counter(unit_label(unit.unit_type) for unit in units)
    return ", ".join(f"{count} × {name}" for name, count in counts.most_common())


class MarchDesk:
    """Sélection de plusieurs unités du joueur courant."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.selector = UnitSelector()  # celui de la boucle de jeu, qu'elle donne ici
        self.rect = pygame.Rect(0, 0, 0, 0)  # panneau, vide quand il est caché

    @property
    def _state(self):
        return self._ui.game_engine.state

    def reset(self) -> None:
        """Une autre partie ou un autre joueur : plus rien n'est sélectionné."""
        self.selector.deselect_unit()
        self._ui.renderer.framed_units = frozenset()
        self.rect = pygame.Rect(0, 0, 0, 0)

    # ---------- Sélection ----------

    def units_in(self, rect) -> list:
        """Unités du joueur courant que touche un rectangle de l'écran, par ancienneté."""
        ui, state, camera = self._ui, self._state, self._ui.camera
        size = compute_tile_size(ui.screen_width, ui.screen_height, state.map)
        scale = size * camera.zoom / PIXELS_PER_CELL
        centers = {city.center_tile_id for city in state.cities}
        box = pygame.Rect(0, 0, max(4, round(_UNIT_BOX * scale)), max(4, round(_UNIT_BOX * scale)))
        found = []
        for unit in state.units:
            if unit.owner != state.current_player:
                continue
            x, y = tile_position(state.map, camera, size, unit.tile_id)
            dx, dy = unit_shift(state.map.tiles[unit.tile_id], unit.tile_id in centers)
            box.center = round(x + dx * scale), round(y + dy * scale)
            if box.colliderect(rect):
                found.append(unit)
        return found

    def _own_chosen(self) -> list:
        """Sélection, sans l'unité d'un autre royaume que permet le mode Admin."""
        return [u for u in self.selector.chosen if u.owner == self._state.current_player]

    def select(self, units, add: bool = False) -> None:
        """Remplace la sélection, ou la complète."""
        kept = [u for u in self._own_chosen() if u not in units] if add else []
        choose_units(self.selector, kept + list(units), self._state)

    def toggle(self, tile) -> None:
        """Maj + clic : ajoute les unités du joueur sur cette tuile, ou les retire."""
        chosen = self._own_chosen()
        here = [u for u in tile.units if u.owner == self._state.current_player]
        if not here:
            return
        if all(unit in chosen for unit in here):
            chosen = [unit for unit in chosen if unit not in here]
        else:
            chosen = chosen + [unit for unit in here if unit not in chosen]
        choose_units(self.selector, chosen, self._state)

    def click(self, tile) -> bool:
        """Clic gauche sur la carte. True s'il est traité ici."""
        if pygame.key.get_mods() & pygame.KMOD_SHIFT:
            self.toggle(tile)
            return True
        return bool(self.selector.group)

    # ---------- Panneau ----------

    def contains(self, pos) -> bool:
        """Le panneau est affiché et recouvre ce point."""
        return self.rect.collidepoint(pos)

    def update(self) -> None:
        """Suit la sélection. À appeler à chaque image."""
        selector, units = self.selector, self._state.units
        if any(unit not in units for unit in selector.group):  # un colon a fondé une ville
            choose_units(selector, [u for u in selector.group if u in units], self._state)
        box = self._ui.map_mouse.box
        self._ui.renderer.framed_units = frozenset(
            [*selector.group, *(self.units_in(box) if box else ())]
        )
        self.rect = pygame.Rect(0, 0, 0, 0)
        if selector.group:
            self.rect.size = _WIDTH, 2 * _PAD + 3 * _LINE_H + 4
            self.rect.bottomleft = (
                gc.SIDEBAR_WIDTH + _MARGIN, self._ui.screen_height - gc.STATUS_H - _MARGIN
            )

    def draw(self, screen) -> None:
        """Nombre et composition du groupe."""
        if not self.rect.width:
            return
        panel(screen, self.rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)
        group, width = self.selector.group, self.rect.width - 2 * _PAD
        x, y = self.rect.x + _PAD, self.rect.y + _PAD + _LINE_H // 2
        draw_text(screen, plural(len(group), "unité"), C_GOLD, HEADING, width, midleft=(x, y))
        draw_text(screen, _composition(group), C_TEXT_BRIGHT, max_width=width,
                  midleft=(x, y + _LINE_H + 4))
        draw_text(screen, "Maj + clic : ajouter ou retirer", C_TEXT, max_width=width,
                  midleft=(x, y + 2 * _LINE_H + 4))

    # ---------- Carte ----------

    def draw_map(self, screen) -> None:
        """Rectangle de sélection, avec le nombre d'unités qu'il touche."""
        box = self._ui.map_mouse.box
        if not box:
            return
        inside = pygame.Surface(box.size, pygame.SRCALPHA)
        inside.fill((*C_GOLD, 36))
        screen.blit(inside, box)
        pygame.draw.rect(screen, SHADOW, box.inflate(2, 2), 3)
        pygame.draw.rect(screen, C_GOLD, box, 1)
        count = len(self.units_in(box))
        total = plural(count, "unité") if count else "Aucune unité"
        self._label(screen, total, self._ui.map_mouse.pos)

    def _label(self, screen, text: str, pos) -> None:
        """Petite étiquette sombre au-dessus d'un point, gardée dans la zone de carte."""
        rect = pygame.Rect(0, 0, text_width(text) + 14, 22)
        rect.midbottom = pos[0], pos[1] - 12
        rect.clamp_ip(self._ui.map_area())
        pygame.draw.rect(screen, SHADOW, rect)
        pygame.draw.rect(screen, C_GOLD, rect, 1)
        draw_text(screen, text, C_TEXT_BRIGHT, center=rect.center)
