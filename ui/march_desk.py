"""
Sélection de plusieurs unités et ordres de marche : gestes, panneau en bas à gauche de la carte.

UnitSelector retient la sélection ; ce module la change et la montre. Un groupe compte au moins
deux unités : une seule redevient la sélection ordinaire, avec ses tuiles bleues et rouges.

Les ordres sont donnés et suivis par core/systems/orders.py, et leurs trajets dessinés par
ui/march_preview.py. Sans sélection, le panneau rappelle les unités en halte.
"""

from collections import Counter
from time import perf_counter

import pygame

from core.systems.orders import HALTS
from ui.animation import unit_shift
from ui.assault_desk import AssaultDesk
from ui.button import Button
from ui.fonts import HEADING, draw_text
from ui.frames import panel
from ui.labels import unit_label
from ui.march_preview import MarchPreview, draw_label, plural, work
from ui.palette import (
    C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT, SHADOW,
)
from ui.terrain import PIXELS_PER_CELL
from ui.tooltip_content import TooltipSection
from ui.ui_utils import compute_tile_size, tile_position
from ui.view_mode import visible_tile_ids
from world.selector import UnitSelector
from world.unit import UnitType

_WIDTH = 330
_PAD = 12
_MARGIN = 12  # écart avec les bords de la carte
_LINE_H = 19
_BUTTON_H = 26
_CLICK_TIME = 0.012  # secondes de calcul par image pour l'ordre qui vient d'être donné
_UNIT_BOX = 10  # côté de la zone d'une unité que le rectangle doit toucher, en pixels du monde


def choose_units(selector: UnitSelector, units, state) -> None:
    """Sélectionne des unités, sans trahir les ennemis que cache le brouillard."""
    selector.select_units(units, state)
    selector.attackable_tiles = visible_tile_ids(state, selector.attackable_tiles)


def _composition(units) -> str:
    """« 3 × Soldat, 2 × Archer », du plus au moins nombreux."""
    counts = Counter(unit_label(unit.unit_type) for unit in units)
    return ", ".join(f"{count} × {name}" for name, count in counts.most_common())


class MarchDesk:
    """Sélection et ordres du joueur courant."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.selector = UnitSelector()  # celui de la boucle de jeu, qu'elle donne ici
        self.preview = MarchPreview(ui_manager)
        self.assault = AssaultDesk(ui_manager)
        self.rect = pygame.Rect(0, 0, 0, 0)  # panneau, vide quand il est caché
        self.cancel_button = Button(0, 0, 0, _BUTTON_H, "Annuler l'ordre (X)")
        self.resume_button = Button(0, 0, 0, _BUTTON_H, "Reprendre (G)", primary=True)
        self.phalanx_button = Button(0, 0, 0, _BUTTON_H, "Former une phalange")
        self.leader_button = Button(0, 0, 0, _BUTTON_H, "Confier à un personnage")
        self._buttons = []  # ceux du panneau affiché, sauf celui de la phalange
        self._led, self._followers = [], []  # unités sélectionnées menées, ou confiables
        self._soldiers = []  # sélection que ce dernier réunirait, vide quand il est caché
        self._sending = None  # ordre donné dont l'horaire n'est pas prêt : (unités, calcul, plan)

    @property
    def _state(self):
        return self._ui.game_engine.state

    @property
    def _orders(self):
        return self._ui.game_engine.orders

    def reset(self) -> None:
        """Une autre partie ou un autre joueur : plus rien n'est sélectionné."""
        self._sending = None
        self.selector.deselect_unit()
        self.preview.reset()
        self._ui.renderer.framed_units = self._ui.renderer.march_tiles = frozenset()
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._buttons, self._soldiers = [], []
        self._led, self._followers = [], []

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
        elif self.selector.group:
            if not self.assault.click(self.selector.group, tile):
                self.send(tile)
        else:
            return False
        return True

    # ---------- Ordres ----------

    def send(self, tile) -> None:
        """Envoie la sélection vers une tuile, ou dit pourquoi c'est impossible.

        Si l'aperçu n'est pas prêt, le calcul finit pendant les images suivantes. Rien d'autre ne
        peut changer la partie d'ici là : settle() le termine avant toute autre entrée.
        """
        units = self.selector.chosen
        self._sending = units, self.preview.planning(units, tile.id), None
        self._go_on_sending(_CLICK_TIME)

    def settle(self) -> None:
        """Le joueur fait autre chose : l'ordre donné juste avant s'exécute d'abord."""
        if self._sending is not None:
            self._go_on_sending(float("inf"))

    def _go_on_sending(self, seconds: float) -> None:
        units, job, plan = self._sending
        if plan is None:
            start = perf_counter()
            done, plan = work(job, seconds)
            self._sending = units, job, plan
            tired = seconds == _CLICK_TIME and perf_counter() - start > seconds / 2
            if not done or tired:  # le départ, lui aussi un peu long, attend l'image suivante
                return
        self._sending = None
        self._depart(units, plan)

    def _depart(self, units, plan) -> None:
        """Fait partir les unités et dit ce qu'il faut savoir."""
        ui = self._ui
        origins = [unit.tile_id for unit in units]
        plan = ui.game_engine.orders.give(units, plan.goal, plan)
        if plan.error:
            ui.audio.play("refuse")
            ui.notifications.push(plan.error, "info")
            return
        if plan.left_out:
            count = len(plan.left_out)
            verb = "peut" if count == 1 else "peuvent"
            ui.notifications.push(f"{plural(count, 'unité')} ne {verb} pas y aller", "info")
        if origins == [unit.tile_id for unit in units]:
            ui.audio.play("click")  # le départ attend le prochain tour
        self.selector.deselect_unit()
        ui.renderer.clear_cache()

    def _concerned(self) -> list:
        """Unités dont parlent le panneau et les touches : la sélection, à défaut celles en halte."""
        return self._own_chosen() or self._orders.halted(self._state.current_player)

    def cancel(self) -> None:
        """Annule les ordres de ces unités (X)."""
        count = self._orders.cancel(self._concerned())
        if count:
            self._ui.audio.play("click")
            self._ui.notifications.push(
                "Ordre annulé" if count == 1 else f"{count} ordres annulés", "info"
            )
            self._ui.renderer.clear_cache()

    def resume(self) -> None:
        """Remet en marche celles de ces unités qui sont en halte (G)."""
        if self._orders.resume(self._concerned()):
            self._ui.audio.play("click")
            self.selector.deselect_unit()
            self._ui.renderer.clear_cache()

    # ---------- Suivi ----------

    def update(self, dt: float) -> None:
        """Suit la sélection et la tuile survolée. À appeler à chaque image."""
        ui, selector, state = self._ui, self.selector, self._state
        if any(unit not in state.units for unit in selector.group):  # un colon a fondé une ville
            choose_units(selector, [u for u in selector.group if u in state.units], state)
        box = ui.map_mouse.box
        ui.renderer.framed_units = frozenset(
            [*selector.group, *(self.units_in(box) if box else ())]
        )
        if self._sending is not None:
            self._go_on_sending(_CLICK_TIME)
        else:
            self.preview.follow(self._own_chosen(), self._goal(), dt)
        ui.renderer.march_tiles = self.preview.places()
        self._layout()

    def _goal(self):
        """Tuile survolée où un clic enverrait la sélection, None si un clic ferait autre chose."""
        selector, tile = self.selector, self._ui.hovered_tile
        if tile is None or not selector.chosen or pygame.key.get_mods() & pygame.KMOD_SHIFT:
            return None
        if self.assault.forecast(selector.group, tile) is not None:
            return None
        unit = selector.selected_unit
        if unit is not None and (
            tile.id == unit.tile_id or selector.is_tile_reachable(tile.id)
            or selector.is_tile_attackable(tile.id)
            or self._ui.diplomacy.peaceful_target(unit, tile) is not None
        ):
            return None
        return tile.id

    def tooltip(self) -> list:
        """Section d'infobulle qui explique ce que ferait un clic sur la tuile survolée."""
        if not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            sections = self.assault.tooltip(self.selector.group, self._ui.hovered_tile)
            if sections:
                return sections
        plan = self.preview.plan
        if plan is None:
            return []
        if plan.error:
            return [TooltipSection("Destination", ((plan.error, C_RED),))]
        turns, count = plural(plan.turns, "tour"), len(plan.routes)
        if count == 1 and not plan.left_out:
            lines = [(f"Clic gauche : s'y rendre en {turns}", C_GREEN)]
        else:
            what = f"{count} unités s'y répartissent" if count > 1 else "1 unité s'y rend"
            lines = [(f"Clic gauche : {what} en {turns}", C_GREEN)]
        if plan.left_out:
            verb = "peut" if len(plan.left_out) == 1 else "peuvent"
            lines.append((f"{plural(len(plan.left_out), 'unité')} ne {verb} pas y aller", C_RED))
        return [TooltipSection("Destination", tuple(lines))]

    # ---------- Panneau ----------

    def contains(self, pos) -> bool:
        """Le panneau est affiché et recouvre ce point."""
        return self.rect.collidepoint(pos)

    def formation_at(self, pos) -> list:
        """Soldats que réunirait le bouton « Former une phalange », s'il est sous ce point."""
        return self._soldiers if self.phalanx_button.rect.collidepoint(pos) else []

    def _layout(self) -> None:
        """Place le panneau s'il a quelque chose à dire : groupe, ordre en cours, halte ou chef."""
        orders, units, formation = self._orders, self._concerned(), self._ui.formation
        ordered = [unit for unit in units if orders.get(unit)]
        self._buttons = []
        group = self._own_chosen()
        self._soldiers = group if formation.is_choice(group) else []
        if ordered:
            self.cancel_button.set_text(
                "Annuler l'ordre (X)" if len(ordered) == 1 else "Tout annuler (X)"
            )
            self._buttons.append(self.cancel_button)
            if any(orders.get(unit).halt for unit in ordered):
                self._buttons.insert(0, self.resume_button)
        self._led = [unit for unit in group if self._ui.characters.leader_of(unit)]
        if not ordered and not self.selector.group and not self._led:
            self.rect = pygame.Rect(0, 0, 0, 0)
            return
        self._followers = group if all(u.unit_type is not UnitType.COLON for u in group) else []
        rows = bool(self._buttons) + bool(self._soldiers) + bool(self._followers)
        height = 2 * _PAD + 3 * _LINE_H + 4 + (_BUTTON_H + 6) * rows
        self.rect = pygame.Rect(0, 0, _WIDTH, height)
        area = self._ui.map_area()
        self.rect.bottomleft = area.left + _MARGIN, area.bottom - _MARGIN
        share = (_WIDTH - 2 * _PAD - 6 * (len(self._buttons) - 1)) // max(1, len(self._buttons))
        for i, button in enumerate(self._buttons):
            button.set_size(share, _BUTTON_H)
            button.set_position(self.rect.x + _PAD + i * (share + 6),
                                self.rect.bottom - _PAD - _BUTTON_H)
        if self._soldiers:
            self.phalanx_button.muted = formation.refusal(self._soldiers) is not None
            self.phalanx_button.set_size(_WIDTH - 2 * _PAD, _BUTTON_H)
            self.phalanx_button.set_position(
                self.rect.x + _PAD,
                self.rect.bottom - _PAD - _BUTTON_H - (_BUTTON_H + 6) * bool(self._buttons)
            )
        if self._followers:
            self.leader_button.set_text(
                "Reprendre au personnage" if self._led else "Confier à un personnage"
            )
            self.leader_button.set_size(_WIDTH - 2 * _PAD, _BUTTON_H)
            self.leader_button.set_position(
                self.rect.x + _PAD,
                self.rect.bottom - _PAD - _BUTTON_H - (_BUTTON_H + 6) * (rows - 1)
            )

    def _extra_buttons(self) -> list:
        return [button for button, shown in ((self.phalanx_button, self._soldiers),
                                             (self.leader_button, self._followers)) if shown]

    def update_buttons(self, mouse_pos, dt: float) -> None:
        for button in (*self._buttons, *self._extra_buttons()):
            button.update(mouse_pos, dt)

    def click_panel(self, pos) -> None:
        """Clic sur le panneau : un bouton, ou le reste pour aller voir ces unités."""
        for button, action in ((self.cancel_button, self.cancel), (self.resume_button, self.resume)):
            if button in self._buttons and button.is_clicked(pos):
                action()
                return
        if self._followers and self.leader_button.is_clicked(pos):
            if self._led:
                self._ui.characters.take_back(self._led)
            else:
                self._ui.characters.appoint_group(self._followers)
            return
        if self._soldiers and self.phalanx_button.is_clicked(pos):
            self._ui.formation.ask(self._soldiers)
            return
        units = self._concerned()
        if units:
            choose_units(self.selector, units, self._state)
            self._ui.show_tile(units[0].tile_id)

    def _status(self, units) -> str:
        """Où en sont les ordres de ces unités."""
        found = [order for order in map(self._orders.get, units) if order is not None]
        halted = [order for order in found if order.halt]
        reasons = " ou ".join(dict.fromkeys(HALTS[order.halt] for order in halted))
        if not found:
            return "Clic gauche : " + ("s'y répartir" if len(units) > 1 else "s'y rendre") + ", ou attaquer"
        if len(units) == 1:
            if halted:
                return f"En halte : {reasons}"
            if found[0].cut:
                return "Chemin coupé : attend qu'il rouvre"
            if self.preview.goal is None and self.preview.routes:
                return f"En marche : arrivée en {plural(self.preview.turns, 'tour')}"
            return "En marche"
        marching = len(found) - len(halted)
        parts = [f"{marching} en marche"] if marching else []
        if halted:
            parts.append(f"{len(halted)} en halte ({reasons})")
        return ", ".join(parts)

    def draw(self, screen) -> None:
        """Nombre et composition des unités, puis leurs ordres."""
        if not self.rect.width:
            return
        units = self._concerned()
        if not units:
            return
        panel(screen, self.rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)
        width = self.rect.width - 2 * _PAD
        x, y = self.rect.x + _PAD, self.rect.y + _PAD + _LINE_H // 2
        alone = len(units) == 1
        title = unit_label(units[0].unit_type) if alone else plural(len(units), "unité")
        if not self.selector.chosen:
            title += " en halte"
        draw_text(screen, title, C_GOLD, HEADING, width, midleft=(x, y))
        draw_text(screen, self._status(units), C_TEXT_BRIGHT, max_width=width,
                  midleft=(x, y + _LINE_H + 4))
        if not self.selector.chosen:
            hint = "Cliquez ici pour voir"
        elif alone:
            hint = "Clic gauche ailleurs : changer d'ordre"
        else:
            hint = _composition(units)
        leader = self._ui.characters.leader_of(units[0])
        if leader is not None:
            hint = f"Mené par {leader.name}"
        draw_text(screen, hint, C_TEXT, max_width=width, midleft=(x, y + 2 * _LINE_H + 4))
        for button in (*self._buttons, *self._extra_buttons()):
            button.draw(screen)

    # ---------- Carte ----------

    def draw_map(self, screen) -> None:
        """Trajets, et rectangle de sélection avec le nombre d'unités qu'il touche."""
        area, box = self._ui.map_area(), self._ui.map_mouse.box
        self.preview.draw(screen, area)
        if self._goal() is None and not pygame.key.get_mods() & pygame.KMOD_SHIFT:
            plan = self.assault.forecast(self.selector.group, self._ui.hovered_tile)
            if plan is not None:
                self.preview.draw_assault(screen, area, plan)
        if not box:
            return
        inside = pygame.Surface(box.size, pygame.SRCALPHA)
        inside.fill((*C_GOLD, 36))
        screen.blit(inside, box)
        pygame.draw.rect(screen, SHADOW, box.inflate(2, 2), 3)
        pygame.draw.rect(screen, C_GOLD, box, 1)
        count = len(self.units_in(box))
        draw_label(screen, plural(count, "unité") if count else "Aucune unité",
                   self._ui.map_mouse.pos, area)
