"""
Panneau des inventaires : tous ceux du royaume, réglés et agrandis au même endroit.

Un bloc par réseau de villes, puisque c'est lui qui possède l'inventaire, sous une ligne qui
additionne et règle tout le royaume. Déplié, un bloc montre ses villes et leurs entrepôts.

Comme les autres panneaux, il ne modifie pas la partie : click() dit ce que demande un clic, et
UIManager le transmet au moteur. Les chiffres viennent de core/systems/forecast.py ; ils ne sont
recalculés, et l'image refaite, que si un stock, un réglage ou le survol change.
"""

import pygame

from config import GameConfig as gc
from core.systems.forecast import kingdom_forecast, warehouse_plan
from core.treasury import MATERIALS, RESOURCES
from ui.fonts import HEADING, TEXT, draw_text, text_width
from ui.frames import panel_image
from ui.glyphs import draw_glyph
from ui.labels import names_label, resource_label
from ui.palette import (
    C_BLUE_ACC, C_BORDER, C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG, C_PANEL_BG2, C_RED, C_TEXT,
    C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW, mix,
)
from ui.sprites import load_image
from ui.stock_widgets import (
    RESOURCE_COLORS, change_color, draw_step, next_reserve, payer_label, reserve_label,
    warehouse_gain, warehouse_label,
)
from ui.tooltip_content import TooltipSection, cost_section
from ui.widgets import button_face, gauge, small_button

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (1080, 820)
_MIN_H = 300
_PAD = 12
_HEAD_H = 42
_ALERTS_H = 28
_TOTAL_H = 92  # ligne du royaume, intitulés des colonnes compris
_GAP = 6
_FOOT_H = 44  # bouton qui améliore tous les entrepôts
_BLOCK_H = 74
_CITY_H = 30
_SCROLL_W = 10
_WHEEL_STEP = 48
_STEP = 22  # côté des boutons − et +
_SMALL = 24
_COST_W = 270  # place du verbe et du prix le plus long dans un bouton d'entrepôt

# Part de la capacité à garder, réglée d'un coup pour tous les réseaux
KEEP_CHOICES = ((0, "Rien"), (0.5, "Moitié"), (1, "Tout"))

# Problème d'un réseau -> (pictogramme, couleur, libellé du décompte)
ISSUES = {
    "famine": ("danger", C_RED, "Pénurie de nourriture"),
    "lost": ("overflow", C_GOLD, "Surplus perdu"),
    "isolated": ("unlinked", C_BLUE_ACC, "Ville isolée"),
}


def network_issues(forecast, alone: bool) -> dict:
    """Problèmes d'un réseau, du plus au moins grave : {clé de ISSUES: texte court}.

    Args:
        alone: vrai si le royaume n'a que ce réseau, dont la ville unique n'est isolée de rien.
    """
    issues = {}
    if forecast.famine_in is not None:
        turns = forecast.famine_in
        issues["famine"] = f"Famine dans {turns} tours" if turns > 1 else "Famine imminente"
    if forecast.lost:
        issues["lost"] = f"Perd {sum(forecast.lost.values()):g} par tour"
    if len(forecast.network.cities) == 1 and not alone:
        issues["isolated"] = "Ville isolée"
    return issues


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count > 1 else ''}"


class InventoryPanel:
    """Grand panneau posé sur la carte, avec une zone qui défile entre deux lignes fixes."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._bounds = None
        self._state = None
        self.reset()

    def reset(self) -> None:
        """Ferme le panneau et oublie tout de la partie ou du joueur précédent."""
        self.visible = False
        self._expanded = None  # réseaux dépliés, None tant que le joueur n'y a pas touché
        self._offset = 0
        self._signature = None  # état des villes ayant servi aux derniers calculs
        self._forecast = None
        self._drawn_key = self._surface = None
        self._zones = {}

    def toggle(self, state) -> None:
        """Ouvre le panneau pour le joueur courant, ou le ferme."""
        self.visible = not self.visible
        if self.visible:
            self._signature = None  # une liaison a pu changer sans toucher aux villes
            self._refresh(state)

    def close(self) -> None:
        self.visible = False

    def set_bounds(self, bounds) -> None:
        """Place le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds != self._bounds:
            self._bounds = bounds
            if self.visible:
                self._layout()

    # ---------- Données ----------

    def _refresh(self, state) -> None:
        """Relit les inventaires du joueur courant s'ils ont changé."""
        player = state.current_player
        signature = (id(state), state.turn, player, len(state.units), tuple(
            (c.id, c.population, c.warehouse, c.converted, *c.stock.values(), *c.reserves.items())
            for c in state.cities if c.owner == player
        ))
        if signature == self._signature:
            return
        self._signature, self._state = signature, state
        self._forecast = kingdom_forecast(state, player)
        self._plan = warehouse_plan(state, player)
        # Un réseau est désigné par sa plus ancienne ville
        self._networks = {f.network.cities[0].id: f for f in self._forecast.networks}
        self._cities = {c.id: c for f in self._forecast.networks for c in f.network.cities}
        self._payers = {c.id: f.network for f in self._forecast.networks for c in f.network.cities}
        alone = len(self._networks) == 1
        self._issues = {key: network_issues(f, alone) for key, f in self._networks.items()}
        self._layout()

    # ---------- Mise en page ----------

    def _is_expanded(self, key: int) -> bool:
        return self._all_fits if self._expanded is None else key in self._expanded

    def _block_height(self, key: int, expanded: bool) -> int:
        count = len(self._networks[key].network.cities)
        return _BLOCK_H + expanded * (count * _CITY_H + 4)

    def _layout(self) -> None:
        """Calcule la taille du panneau et ses zones sensibles, relatives à son coin."""
        self._drawn_key = None
        left, top, right, bottom = self._bounds
        width = min(_MAX_SIZE[0], right - left - 2 * _MARGIN)
        highest = min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN)
        fixed = _HEAD_H + _ALERTS_H + _TOTAL_H + 2 * _GAP + _FOOT_H + _PAD
        unfolded = sum(self._block_height(key, True) + _GAP for key in self._networks) - _GAP
        self._all_fits = fixed + unfolded <= highest or len(self._networks) == 1
        self._tops, content = {}, 0
        for key in self._networks:
            self._tops[key] = content
            content += self._block_height(key, self._is_expanded(key)) + _GAP
        content -= _GAP
        # Centré une fois tout déplié : replier un bloc ne fait que remonter le bas du panneau,
        # et rien ne bouge sous la souris
        tallest = max(_MIN_H, min(highest, fixed + unfolded))
        height = max(_MIN_H, min(highest, fixed + content))
        self.rect = pygame.Rect((left + right - width) // 2, (top + bottom - tallest) // 2,
                                width, height)

        self._close_rect = pygame.Rect(width - _SMALL - _PAD, 11, _SMALL, _SMALL)
        self._zones = {("close",): self._close_rect}
        if not self._networks:
            return
        inner = width - 2 * _PAD - _SCROLL_W - 4
        self._total = pygame.Rect(_PAD, _HEAD_H + _ALERTS_H, inner, _TOTAL_H)
        view_top = self._total.bottom + _GAP
        foot_top = height - _PAD - _FOOT_H
        self._view = pygame.Rect(_PAD, view_top, inner, foot_top - _GAP - view_top)
        self._track = pygame.Rect(self._view.right + 4, view_top, _SCROLL_W, self._view.height)
        self._name_w = max(146, min(270, inner - 4 * 190))
        self._cell_w = (inner - self._name_w) // len(MATERIALS)

        self._max_offset = max(0, content - self._view.height)
        self._offset = max(0, min(self._offset, self._max_offset))
        self._place_zones()

    def _place_zones(self) -> None:
        """Zones de la ligne du royaume, du pied, puis de ce qui défile."""
        zones = self._zones = {("close",): self._close_rect}
        x = _PAD
        for issue in ISSUES:
            count = self._issue_count(issue)
            if count:
                zones["jump", issue] = pygame.Rect(
                    x, _HEAD_H, text_width(self._issue_label(issue, count)) + 30, _ALERTS_H - 6)
                x = zones["jump", issue].right + 6
        zones["fold",] = pygame.Rect(self._total.right - 94, _HEAD_H, 94, _ALERTS_H - 6)
        if self._max_offset:
            zones["scroll",] = self._track
        for i, resource in enumerate(MATERIALS):
            cell = self._cell(self._total, i)
            widths = [text_width(label) for _, label in KEEP_CHOICES]
            spare = min(34, (cell.width - 8 - sum(widths)) // len(widths))
            x = cell.x
            for (share, _), button_w in zip(KEEP_CHOICES, widths):
                box = pygame.Rect(x, cell.bottom - 29, button_w + spare, 24)
                zones["keep", resource, share] = box
                x = box.right
        zones["upgrade_all",] = pygame.Rect(
            _PAD, self.rect.height - _PAD - _FOOT_H, self.rect.width - 2 * _PAD, _FOOT_H)

        for key, top in self._tops.items():
            y = self._view.y + top - self._offset
            block = pygame.Rect(self._view.x, y, self._view.width, _BLOCK_H)
            if y >= self._view.bottom:
                break
            if block.bottom > self._view.y:
                zones["unfold", key] = pygame.Rect(block.x, block.y, self._name_w - 6, _BLOCK_H)
                for i, resource in enumerate(MATERIALS):
                    cell = self._cell(block, i)
                    zones["step", key, resource, -1] = pygame.Rect(
                        cell.x, cell.bottom - 28, _STEP, _STEP)
                    zones["step", key, resource, 1] = pygame.Rect(
                        cell.right - _STEP - 8, cell.bottom - 28, _STEP, _STEP)
                    zones["stock", key, resource] = pygame.Rect(
                        cell.x, cell.y, cell.width - 8, _BLOCK_H - 30)
            if self._is_expanded(key):
                self._place_cities(key, block.bottom)

    def _place_cities(self, key: int, y: int) -> None:
        zones, right = self._zones, self._view.right - 8
        for city in self._networks[key].network.cities:
            if self._view.y - _CITY_H < y < self._view.bottom:
                box = pygame.Rect(right - _SMALL, y + 3, _SMALL, _SMALL)
                zones["manage", city.id] = box
                zones["center", city.id] = box.move(-_SMALL - 4, 0)
                width = min(440, self._view.width - 348)
                zones["upgrade", city.id] = pygame.Rect(
                    right - 2 * _SMALL - 12 - width, y + 3, width, _SMALL)
            y += _CITY_H

    def _cell(self, row, index: int) -> pygame.Rect:
        """Colonne d'une ressource dans une ligne."""
        return pygame.Rect(row.x + self._name_w + index * self._cell_w, row.y,
                           self._cell_w, row.height)

    # ---------- Souris ----------

    def contains(self, pos) -> bool:
        """Le panneau est ouvert et recouvre ce point."""
        return self.visible and self.rect.collidepoint(pos)

    def zone_at(self, pos):
        """Clé de la zone sensible sous ce point de l'écran, ou None."""
        if not self.contains(pos):
            return None
        local = pos[0] - self.rect.x, pos[1] - self.rect.y
        for key, zone in self._zones.items():
            if zone.collidepoint(local):
                scrolls = key[0] in ("unfold", "step", "stock", "manage", "center", "upgrade")
                if not scrolls or self._view.collidepoint(local):
                    return key
        return None

    def warehouse_rect(self) -> pygame.Rect:
        """Bouton d'entrepôt le plus proche du haut, à défaut celui qui les améliore tous."""
        for key in self._zones:
            if key[0] == "upgrade" and self._view.contains(self._zones[key]):
                return self.zone_rect(key)
        return self.zone_rect(("upgrade_all",))

    def zone_rect(self, key) -> pygame.Rect:
        """Emprise d'une zone sensible à l'écran."""
        return self._zones[key].move(self.rect.topleft)

    def click(self, pos):
        """Applique ce qui ne concerne que l'affichage, et rend ce qui revient à l'appelant.

        Returns:
            ("reserve", ville, ressource, quantité), ("keep", ressource, part),
            ("upgrade" | "center" | "manage", ville), ("upgrade_all",), ("close",) ou None.
        """
        key = self.zone_at(pos)
        if key is None:
            return None
        if key == ("scroll",):
            self.drag(pos)
        elif key == ("fold",):
            unfold = not any(map(self._is_expanded, self._networks))
            self._expanded = set(self._networks) if unfold else set()
            self._layout()
        elif key[0] == "unfold":
            opened = {k for k in self._networks if self._is_expanded(k)}
            self._expanded = opened ^ {key[1]}
            self._layout()
        elif key[0] == "jump":
            self._jump(key[1])
        elif key[0] == "step":
            network = self._networks[key[1]].network
            return ("reserve", network.cities[0], key[2], next_reserve(network, key[2], key[3]))
        elif key[0] in ("upgrade", "center", "manage"):
            return (key[0], self._cities[key[1]])
        elif key[0] in ("keep", "upgrade_all", "close"):
            return key
        return None

    def scroll(self, notches: float) -> None:
        """Fait défiler les réseaux, vers le haut si `notches` est positif."""
        self._scroll_to(self._offset - notches * _WHEEL_STEP)

    def drag(self, pos) -> None:
        """Amène l'ascenseur sous la souris."""
        if self._networks and self._max_offset:
            thumb = self._thumb().height
            y = pos[1] - self.rect.y - self._track.y - thumb / 2
            self._scroll_to(self._max_offset * y / max(1, self._track.height - thumb))

    def _scroll_to(self, offset: float) -> None:
        if self._networks:
            offset = max(0, min(int(offset), self._max_offset))
            if offset != self._offset:
                self._offset = offset
                self._place_zones()

    def _jump(self, issue: str) -> None:
        """Montre le prochain réseau qui a ce problème, en revenant au premier à la fin."""
        tops = [self._tops[key] for key, issues in self._issues.items() if issue in issues]
        below = [top for top in tops if top > self._offset]
        if self._offset < self._max_offset and below:
            self._scroll_to(below[0])
        else:
            self._scroll_to(tops[0])

    def _thumb(self) -> pygame.Rect:
        content = self._max_offset + self._view.height
        height = max(24, self._track.height * self._view.height // content)
        y = (self._track.height - height) * self._offset // self._max_offset
        return pygame.Rect(self._track.x, self._track.y + y, self._track.width, height)

    # ---------- Infobulles ----------

    def tooltip(self, pos) -> list:
        """Détail de ce qui est survolé, ou une liste vide."""
        key = self.zone_at(pos)
        if key is None or key[0] in ("close", "scroll", "fold"):
            return []
        kind = key[0]
        if kind == "upgrade_all":
            return [self._plan_section()]
        if kind == "unfold":
            return [self._network_section(key[1])]
        if kind == "stock":
            return [self._stock_section(self._networks[key[1]], key[2])]
        if kind == "step":
            verb = "Garder plus" if key[3] > 0 else "Garder moins"
            text = "Au-delà de ce minimum, le surplus est converti en or"
            return [TooltipSection(verb, ((text, C_TEXT),), C_GOLD)]
        if kind == "keep":
            label = next(label for share, label in KEEP_CHOICES if share == key[2])
            lines = ((f"Règle le minimum de tous vos inventaires : {label.lower()}", C_TEXT),
                     ("Le reste est converti en or, au rythme des habitants", C_TEXT_DIM))
            return [TooltipSection(f"{resource_label(key[1])} : {label.lower()}", lines, C_GOLD)]
        if kind == "jump":
            return [TooltipSection(ISSUES[key[1]][2], (("Cliquer pour voir le suivant", C_TEXT),))]
        city = self._cities[key[1]]
        if kind == "center":
            return [TooltipSection(city.name, (("Voir sur la carte", C_TEXT),))]
        if kind == "manage":
            return [TooltipSection(city.name, (("Ouvrir le panneau de la ville", C_TEXT),))]
        if city.warehouse_cost is None:
            return [TooltipSection(city.name, ((warehouse_label(city), C_TEXT),))]
        network = self._payers[city.id]
        extra = ((warehouse_label(city), C_TEXT),
                 (payer_label(network, city.warehouse_cost), C_TEXT_DIM))
        return [cost_section(city.name, city.warehouse_cost, network, extra)]

    def _network_section(self, key: int) -> TooltipSection:
        forecast = self._networks[key]
        network = forecast.network
        names = [city.name for city in network.cities]
        lines = [(f"Villes : {', '.join(names)}", C_TEXT)] if len(names) > 1 else []
        lines += [(text, ISSUES[issue][1]) for issue, text in self._issues[key].items()]
        if "isolated" in self._issues[key]:
            lines.append(("Ses matériaux ne servent qu'à elle", C_TEXT_DIM))
        lines.append((f"Convertit {network.conversion_limit} unités par tour au plus, "
                      f"{gc.CITY_CONVERSION_RATE} pour 1 or", C_TEXT))
        title = names[0] if len(names) == 1 else f"{len(names)} villes reliées"
        return TooltipSection(title, tuple(lines), C_GOLD)

    def _stock_section(self, forecast, resource: str) -> TooltipSection:
        network, change = forecast.network, forecast.change[resource]
        lines = [(f"En stock : {network[resource]:g} sur {network.capacity(resource)}", C_TEXT)]
        if resource == "food":
            eaten = sum(city.food_consumption for city in network.cities)
            lines.append((f"Récolte : {change + eaten:+g}   Habitants : -{eaten}", C_TEXT))
        lines.append((f"Par tour : {change:+g}", change_color(change)))
        if forecast.converted[resource]:
            lines.append((f"Convertis en or au prochain tour : {forecast.converted[resource]}", C_GOLD))
        if resource in forecast.lost:
            lines.append((f"Perdus faute de place : {forecast.lost[resource]:g}", C_RED))
            lines.append(("Agrandissez un entrepôt, ou gardez-en moins", C_TEXT_DIM))
        if resource == "food" and forecast.famine_in is not None:
            lines.append((self._issues[network.cities[0].id]["famine"], C_RED))
        return TooltipSection(resource_label(resource), tuple(lines), C_GOLD)

    def _plan_section(self) -> TooltipSection:
        cities, cost = self._plan
        if not cities:
            return TooltipSection("Améliorer partout", ((self._plan_label(), C_TEXT),), C_GOLD)
        lines = [(names_label([f"{c.name} (niveau {c.warehouse + 1})" for c in cities], 150), C_TEXT)]
        lines.append(("Un niveau par ville, les plus petits entrepôts d'abord", C_TEXT_DIM))
        lines.append(("Chaque inventaire paie les siens, le trésor paie l'or", C_TEXT_DIM))
        return TooltipSection("Améliorer partout", tuple(lines), C_GOLD)

    def _plan_label(self) -> str:
        cities, _ = self._plan
        if not cities:
            if all(city.warehouse_cost is None for city in self._cities.values()):
                return "Tous les entrepôts sont au niveau maximal"
            return "Aucun entrepôt à améliorer : il manque des matériaux partout"
        gains = [warehouse_gain(city) for city in cities]
        storage, gold = (sum(column) for column in zip(*gains))
        return (f"Améliorer {_plural(len(cities), 'entrepôt')} : "
                f"+{storage} de chaque ressource, +{gold} or")

    # ---------- Dessin ----------

    def draw(self, screen, state, mouse_pos, draw_cost) -> None:
        """Dessine le panneau pour le joueur courant, s'il est ouvert.

        Args:
            draw_cost: voir CityPanel.draw.
        """
        if not self.visible:
            return
        self._refresh(state)
        hovered = self.zone_at(mouse_pos)
        pressed = hovered is not None and bool(pygame.mouse.get_pressed()[0])
        if pressed and hovered == ("scroll",):
            self.drag(mouse_pos)
        key = (hovered, pressed, self._offset)
        if key != self._drawn_key:
            self._surface = self._build(hovered, pressed, draw_cost)
            self._drawn_key = key
        screen.blit(self._surface, self.rect)

    def _build(self, hovered, pressed, draw_cost):
        surface = panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        self._hovered, self._pressed = hovered, pressed
        self._draw_header(surface)
        if not self._networks:
            self._draw_empty(surface)
            return surface
        self._draw_alerts(surface)
        self._draw_total(surface)
        surface.set_clip(self._view)
        for key, top in self._tops.items():
            y = self._view.y + top - self._offset
            height = self._block_height(key, self._is_expanded(key))
            if y < self._view.bottom and y + height > self._view.y:
                self._draw_block(surface, key, pygame.Rect(self._view.x, y, self._view.width, height),
                                 draw_cost)
        surface.set_clip(None)
        if self._max_offset:
            pygame.draw.rect(surface, SHADOW, self._track)
            color = C_GOLD if hovered == ("scroll",) else C_BORDER_LIT
            pygame.draw.rect(surface, color, self._thumb().inflate(-2, -2))
        self._draw_footer(surface, draw_cost)
        return surface

    def _button(self, surface, key, active=False, muted=False):
        """Dessine le fond d'un bouton. Rend (zone du contenu, couleur de texte)."""
        hover = key == self._hovered
        return button_face(surface, self._zones[key], float(hover and not muted),
                           hover and self._pressed, active, muted=muted)

    def _draw_header(self, surface) -> None:
        middle = _HEAD_H // 2 + 2
        title = draw_text(surface, "Inventaires", C_TEXT_BRIGHT, HEADING,
                          midleft=(_PAD + 2, middle - 1))
        small_button(surface, self._close_rect, "cross", self._hovered == ("close",))
        if not self._networks:
            return
        kingdom = self._forecast
        icon = pygame.transform.scale_by(load_image("resources/gold1", "gold"), 2)
        x = surface.blit(icon, icon.get_rect(midleft=(title.right + 18, middle))).right + 6
        color = C_GOLD if kingdom.gold >= kingdom.gold_capacity else C_TEXT_BRIGHT
        x = draw_text(surface, f"{kingdom.gold:g}/{kingdom.gold_capacity}", color,
                      midleft=(x, middle)).right + 14
        x = draw_text(surface, f"{kingdom.gold_change:+g} par tour",
                      change_color(kingdom.gold_change), midleft=(x, middle)).right + 14
        if kingdom.gold_converted:
            x = draw_text(surface, f"+{kingdom.gold_converted} de surplus converti", C_GOLD,
                          midleft=(x, middle)).right + 14
        warning = None
        if kingdom.gold_unpaid:
            warning = f"Entretien impayé : il manque {kingdom.gold_unpaid:g} or"
        elif kingdom.gold_lost:
            warning = f"Trésor plein : {kingdom.gold_lost:g} or perdus"
        if warning:
            x = draw_glyph(surface, "danger", C_RED, midleft=(x, middle)).right + 5
            draw_text(surface, warning, C_RED, max_width=self._close_rect.x - 8 - x,
                      midleft=(x, middle))

    def _draw_empty(self, surface) -> None:
        middle = self.rect.width // 2, self.rect.height // 2
        draw_text(surface, "Vous n'avez pas encore de ville", C_TEXT_BRIGHT, HEADING,
                  center=(middle[0], middle[1] - 30))
        draw_text(surface, "Fondez-en une avec un colon : elle ouvrira votre premier inventaire.",
                  C_TEXT, center=(middle[0], middle[1]))
        purse = self._state.player_resources.get(self._state.current_player, {})
        parts = [f"{purse[name]:g} {resource_label(name).lower()}"
                 for name in RESOURCES if purse.get(name)]
        if parts:
            draw_text(surface, f"Elle recevra vos réserves : {', '.join(parts)}.", C_TEXT_DIM,
                      center=(middle[0], middle[1] + 24))

    def _issue_count(self, issue: str) -> int:
        return sum(issue in issues for issues in self._issues.values())

    @staticmethod
    def _issue_label(issue: str, count: int) -> str:
        return f"{ISSUES[issue][2]} : {count}"

    def _draw_alerts(self, surface) -> None:
        """Décompte des problèmes ; un clic mène au réseau concerné."""
        middle = _HEAD_H + (_ALERTS_H - 6) // 2
        for issue, (symbol, color, _) in ISSUES.items():
            zone = self._zones.get(("jump", issue))
            if zone is None:
                continue
            face, _ = self._button(surface, ("jump", issue))
            icon = draw_glyph(surface, symbol, color, midleft=(face.x + 6, face.centery))
            draw_text(surface, self._issue_label(issue, self._issue_count(issue)), color,
                      midleft=(icon.right + 6, face.centery))
        if not any(self._issues.values()):
            icon = draw_glyph(surface, "check", C_GREEN, midleft=(_PAD + 2, middle))
            draw_text(surface, "Ni pénurie, ni surplus perdu", C_GREEN,
                      midleft=(icon.right + 6, middle))
        face, color = self._button(surface, ("fold",))
        unfolded = any(map(self._is_expanded, self._networks))
        draw_text(surface, "Tout replier" if unfolded else "Tout déplier", color,
                  center=face.center)

    def _draw_total(self, surface) -> None:
        """Ligne du royaume : intitulés des colonnes, totaux et réglages communs."""
        row = self._total
        pygame.draw.rect(surface, SHADOW, row)
        pygame.draw.rect(surface, mix(C_PANEL_BG2, C_BORDER, 0.55), row.inflate(-2, -2))
        width = self._name_w - 14
        draw_text(surface, "Tout le royaume", C_GOLD, midleft=(row.x + 8, row.y + 12))
        counts = f"{_plural(len(self._cities), 'ville')}, {_plural(len(self._networks), 'inventaire')}"
        if text_width(counts) > width:
            counts = _plural(len(self._networks), "inventaire")
        draw_text(surface, counts, C_TEXT, midleft=(row.x + 8, row.y + 34))
        draw_text(surface, "Garder partout", C_TEXT, max_width=width,
                  midleft=(row.x + 8, row.bottom - 18))
        networks = [f.network for f in self._networks.values()]
        for i, resource in enumerate(MATERIALS):
            cell = self._cell(row, i)
            draw_text(surface, resource_label(resource), C_GOLD, midleft=(cell.x, row.y + 12))
            self._draw_stock(
                surface, cell.move(0, 20), resource,
                sum(network[resource] for network in networks),
                sum(network.capacity(resource) for network in networks),
                sum(f.change[resource] for f in self._networks.values()),
                sum(f.lost.get(resource, 0) for f in self._networks.values()),
            )
            for share, label in KEEP_CHOICES:
                active = all(
                    n.reserve(resource) == int(n.capacity(resource) * share) for n in networks)
                face, color = self._button(surface, ("keep", resource, share), active)
                draw_text(surface, label, color, center=face.center)

    def _draw_stock(self, surface, cell, resource, stock, capacity, change, lost) -> None:
        """Quantité sur capacité, variation par tour et jauge, en haut d'une cellule."""
        middle, right = cell.y + 14, cell.right - 8
        icon = load_image(f"resources/{resource}1", resource)
        x = surface.blit(icon, icon.get_rect(midleft=(cell.x, middle))).right + 5
        full = stock >= capacity
        x = draw_text(surface, f"{stock:g}/{capacity}", C_GOLD if full else C_TEXT_BRIGHT,
                      midleft=(x, middle)).right
        if lost:
            draw_glyph(surface, "overflow", C_GOLD, midleft=(x + 4, middle))
        draw_text(surface, f"{change:+g}", change_color(change), midright=(right, middle))
        gauge(surface, pygame.Rect(cell.x, middle + 11, right - cell.x, 8), stock / capacity,
              RESOURCE_COLORS[resource])

    def _draw_block(self, surface, key: int, box, draw_cost) -> None:
        """Un réseau : ses villes, ses quatre stocks, puis ses entrepôts s'il est déplié."""
        forecast, issues = self._networks[key], self._issues[key]
        network = forecast.network
        pygame.draw.rect(surface, C_PANEL_BG, box)
        main_issue = next(iter(issues), None)
        edge = ISSUES[main_issue][1] if main_issue in ("famine", "lost") else C_BORDER
        pygame.draw.rect(surface, edge, (box.x, box.y, 3, box.height))
        hovered = self._hovered == ("unfold", key)
        x, width = box.x + 10, self._name_w - 20
        names = [city.name for city in network.cities]
        title = names[0] if len(names) == 1 else names_label(names, width // 7)
        draw_text(surface, title, C_GOLD if hovered else C_TEXT_BRIGHT, max_width=width,
                  midleft=(x, box.y + 14))
        if main_issue:
            symbol, color, _ = ISSUES[main_issue]
            icon = draw_glyph(surface, symbol, color, midleft=(x, box.y + 35))
            draw_text(surface, issues[main_issue], color, max_width=width - icon.width - 5,
                      midleft=(icon.right + 5, box.y + 35))
        else:
            text = f"{len(names)} villes reliées" if len(names) > 1 else "Ville unique"
            draw_text(surface, text, C_TEXT_DIM, midleft=(x, box.y + 35))
        icon = draw_glyph(surface, "down" if self._is_expanded(key) else "right",
                          C_GOLD if hovered else C_BORDER_LIT, midleft=(x, box.y + _BLOCK_H - 17))
        draw_text(surface, "Entrepôts", C_GOLD if hovered else C_TEXT,
                  midleft=(icon.right + 6, box.y + _BLOCK_H - 17))

        row = pygame.Rect(box.x, box.y, box.width, _BLOCK_H)
        for i, resource in enumerate(MATERIALS):
            if ("step", key, resource, 1) not in self._zones:
                continue  # hors de la zone visible
            cell = self._cell(row, i)
            self._draw_stock(surface, cell, resource, network[resource], network.capacity(resource),
                             forecast.change[resource], forecast.lost.get(resource, 0))
            less, more = (self._zones["step", key, resource, d] for d in (-1, 1))
            for direction, step in ((-1, less), (1, more)):
                draw_step(surface, network, step, direction, resource,
                          self._hovered == ("step", key, resource, direction))
            kept = reserve_label(network, resource)
            if text_width(f"garde {kept}") <= more.x - less.right - 6:
                kept = f"garde {kept}"
            draw_text(surface, kept, C_TEXT, center=((less.right + more.x) // 2, less.centery))
        if self._is_expanded(key):
            pygame.draw.line(surface, C_BORDER, (box.x + 10, row.bottom), (box.right - 8, row.bottom))
            for city in network.cities:
                self._draw_city(surface, city, network, box.x + 10, draw_cost)

    def _draw_city(self, surface, city, network, x: int, draw_cost) -> None:
        """Une ville : population, niveau d'entrepôt, amélioration et accès."""
        button = self._zones.get(("upgrade", city.id))
        if button is None:
            return
        middle = button.centery
        levels = len(gc.WAREHOUSE_COSTS)
        level_x = button.x - 108
        people_x = level_x - 62
        draw_text(surface, city.name, C_TEXT, max_width=people_x - x - 8, midleft=(x, middle))
        draw_text(surface, f"{city.population} hab.", C_TEXT_DIM, midleft=(people_x, middle))
        text = draw_text(surface, f"Niveau {city.warehouse}/{levels}", C_TEXT, midleft=(level_x, middle))
        for i in range(levels):
            pip = pygame.Rect(text.right + 6 + 8 * i, middle - 5, 7, 10)
            pygame.draw.rect(surface, SHADOW, pip)
            pygame.draw.rect(surface, C_GOLD if i < city.warehouse else C_BORDER, pip.inflate(-2, -2))
        cost = city.warehouse_cost
        payable = cost is not None and network.can_pay(cost)
        face, color = self._button(surface, ("upgrade", city.id), muted=not payable)
        if cost is None:
            draw_text(surface, "Niveau maximal", color, center=face.center)
        else:
            text = draw_text(surface, "Améliorer" if city.warehouse else "Bâtir", color,
                             midleft=(face.x + 8, face.centery))
            area = pygame.Rect(0, 0, face.right - text.right - 14, 22)
            area.midleft = (face.x + 78, face.centery)
            draw_cost(surface, area, cost, network, centered=False)
            storage, gold = warehouse_gain(city)
            gain = f"+{storage} par ressource, +{gold} or"
            if face.width >= _COST_W + text_width(gain):
                draw_text(surface, gain, color, midright=(face.right - 8, face.centery))
        for name, symbol in (("center", "target"), ("manage", "list")):
            small_button(surface, self._zones[name, city.id], symbol,
                         self._hovered == (name, city.id))

    def _draw_footer(self, surface, draw_cost) -> None:
        cities, cost = self._plan
        face, color = self._button(surface, ("upgrade_all",), muted=not cities)
        if not cities:
            draw_text(surface, self._plan_label(), color, center=face.center)
            return
        draw_text(surface, self._plan_label(), color, center=(face.centerx, face.y + 12))
        # Le plan ne retient que ce qui peut être payé : rien n'y manque
        draw_cost(surface, face, cost, cost)
