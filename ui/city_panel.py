"""
Panneau d'une ville : l'inventaire de son réseau, ce qu'il garde sans le convertir en or, et
l'entrepôt de la ville.

Les quantités, minimums et changements par tour sont ceux de toutes les villes reliées par la
route ou la mer (voir core/systems/networks.py) ; l'or est celui du royaume entier. Le panneau
ne modifie rien lui-même : action_at() dit ce que demande un clic, et UIManager le transmet au
moteur.
"""

import pygame

from config import GameConfig as gc
from core.systems.forecast import gold_change, material_change
from core.systems.networks import network_of
from core.systems.unrest import appease_cost
from core.treasury import MATERIALS
from ui.fonts import HEADING, TEXT, draw_text
from ui.frames import panel
from ui.glyphs import draw_glyph
from ui.labels import names_label, resource_label
from ui.palette import (
    C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
)
from ui.sprites import load_image
from ui.stock_widgets import (
    change_color, draw_step, next_reserve, reserve_label, warehouse_label,
)
from ui.unrest_content import loss_text, unrest_title
from ui.widgets import button_face, gauge, small_button

_SIZE = (500, 370)
_PAD = 14
_HEAD_Y = 82
_ROW_TOP, _ROW_H = 96, 32
# Bords droits des colonnes chiffrées, puis centre de celle des réglages
_STOCK_X, _CHANGE_X, _RESERVE_X = 244, 318, 408
_STEP_SIZE = 22
_UNREST_Y, _UNREST_H = 290, 54  # bandeau d'une ville troublée, qui allonge le panneau
_NAMES_CHARS = 42  # longueur de l'énumération des villes reliées


class CityPanel:
    """Fenêtre centrée sur la carte, ouverte depuis le menu contextuel d'une ville."""

    def __init__(self):
        self.city = None
        self.governor = None  # nom de son gouverneur
        self.rect = pygame.Rect((0, 0), _SIZE)
        self._title, self._text, self._small = HEADING, TEXT, TEXT  # voir ui/fonts.py

    @property
    def visible(self) -> bool:
        return self.city is not None

    def open(self, city) -> None:
        self.city = city

    def close(self) -> None:
        self.city = None

    def set_bounds(self, bounds) -> None:
        """Centre le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        left, top, right, bottom = bounds
        self.rect.height = _SIZE[1] + (_UNREST_H + 6 if self.appease_rect() else 0)
        self.rect.center = ((left + right) // 2, (top + bottom) // 2)

    def contains(self, pos) -> bool:
        return self.visible and self.rect.collidepoint(pos)

    # Zones sensibles, en coordonnées de l'écran

    def _close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - 36, self.rect.y + 12, 24, 24)

    def governor_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - 246, self.rect.y + 12, 204, 24)

    def warehouse_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.x + _PAD, self.rect.bottom - 58, _SIZE[0] - 2 * _PAD, 44)

    def _unrest_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.x + _PAD, self.rect.y + _UNREST_Y, _SIZE[0] - 2 * _PAD, _UNREST_H)

    def appease_rect(self) -> pygame.Rect | None:
        """Bouton pour apaiser la ville, None si elle est calme."""
        if self.city is None or appease_cost(self.city.state, self.city) is None:
            return None
        band = self._unrest_rect()
        return pygame.Rect(band.right - 118, band.y + 6, 112, _UNREST_H - 12)

    def step_rects(self) -> dict:
        """Boutons − et + : {(ressource, -1 ou 1): Rect}."""
        rects = {}
        for i, resource in enumerate(MATERIALS):
            y = self.rect.y + _ROW_TOP + i * _ROW_H + _ROW_H // 2
            for direction in (-1, 1):
                box = pygame.Rect(0, 0, _STEP_SIZE, _STEP_SIZE)
                box.center = (self.rect.x + _RESERVE_X + direction * 50, y)
                rects[resource, direction] = box
        return rects

    @property
    def network(self):
        """Inventaire commun montré par le panneau."""
        return network_of(self.city.state, self.city)

    def action_at(self, pos):
        """Ce que demande un clic : ("reserve", ressource, quantité), "warehouse", "appease", "governor",
        "close" ou None."""
        if self._close_rect().collidepoint(pos):
            return "close"
        if self.governor_rect().collidepoint(pos):
            return "governor"
        if self.warehouse_rect().collidepoint(pos):
            return "warehouse"
        appease = self.appease_rect()
        if appease is not None and appease.collidepoint(pos):
            return "appease"
        for (resource, direction), box in self.step_rects().items():
            if box.collidepoint(pos):
                return "reserve", resource, next_reserve(self.network, resource, direction)
        return None

    # Dessin

    def draw(self, screen, mouse_pos, draw_cost) -> None:
        """Dessine le panneau s'il est ouvert.

        Args:
            draw_cost: draw_cost(surface, rect, coût, stock) écrit un prix au bas d'un bouton.
        """
        if not self.visible:
            return
        city, network, (x, y) = self.city, self.network, self.rect.topleft
        panel(screen, self.rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)
        self._write(screen, self._title, city.name, C_TEXT_BRIGHT, (x + _PAD, y + 20), "midleft")
        level = f"entrepôt niveau {city.warehouse}" if city.warehouse else "sans entrepôt"
        self._write(
            screen, self._small, f"Population {city.population}, {level}", C_TEXT_DIM,
            (x + _PAD, y + 40), "midleft",
        )
        partners = [other.name for other in network.cities if other is not city]
        text = f"Matériaux partagés avec {names_label(partners, _NAMES_CHARS)}"
        if not partners:
            text = "Aucune ville reliée : matériaux non partagés"
        self._write(screen, self._small, text, C_TEXT_DIM, (x + _PAD, y + 57), "midleft")
        self._draw_close(screen, self._close_rect().collidepoint(mouse_pos))
        box = self.governor_rect()
        hovered = box.collidepoint(mouse_pos)
        face, color = button_face(screen, box, float(hovered),
                                  hovered and pygame.mouse.get_pressed()[0])
        text = self.governor or "Nommer un gouverneur"
        draw_text(screen, text, color, max_width=face.width - 8, center=face.center)

        for text, right in (("Stock", _STOCK_X), ("Par tour", _CHANGE_X)):
            self._write(screen, self._small, text, C_GOLD, (x + right, y + _HEAD_Y), "midright")
        self._write(screen, self._small, "Garder au moins", C_GOLD, (x + _RESERVE_X, y + _HEAD_Y))

        steps = self.step_rects()
        for i, resource in enumerate((*MATERIALS, "gold")):
            self._draw_row(screen, network, resource, y + _ROW_TOP + i * _ROW_H)
        for (resource, direction), box in steps.items():
            draw_step(screen, network, box, direction, resource, box.collidepoint(mouse_pos))

        rate = f"{gc.CITY_CONVERSION_RATE} unités = 1 or"
        text = f"Surplus converti : {network.conversion_limit} unités par tour au plus ({rate})"
        self._write(
            screen, self._small, text, C_TEXT_DIM,
            (self.rect.centerx, y + _ROW_TOP + 5 * _ROW_H + 16),
        )
        if self.appease_rect() is not None:
            self._draw_unrest(screen, network, mouse_pos, draw_cost)
        self._draw_warehouse(screen, network, mouse_pos, draw_cost)

    def _draw_unrest(self, screen, network, mouse_pos, draw_cost) -> None:
        """Bandeau d'une ville troublée : situation, perte prévue et bouton pour l'apaiser."""
        state, city, band = self.city.state, self.city, self._unrest_rect()
        pygame.draw.rect(screen, C_PANEL_BG, band)
        pygame.draw.rect(screen, C_RED, band, 1)
        icon = draw_glyph(screen, "danger", C_RED, 2, midleft=(band.x + 6, band.centery))
        box, cost = self.appease_rect(), appease_cost(state, city)
        left, width = icon.right + 6, box.x - icon.right - 12
        draw_text(screen, unrest_title(state, city), C_RED, max_width=width,
                  midleft=(left, band.y + 17))
        draw_text(screen, loss_text(state, city), C_TEXT, max_width=width,
                  midleft=(left, band.y + 36))
        payable = network.can_pay(cost)
        hovered = payable and box.collidepoint(mouse_pos)
        pressed = hovered and pygame.mouse.get_pressed()[0]
        face, color = button_face(screen, box, float(hovered), pressed, muted=not payable)
        draw_text(screen, "Apaiser", color, center=(face.centerx, face.y + 11))
        draw_cost(screen, face, cost, network)

    @staticmethod
    def _write(screen, role, text, color, pos, anchor="center") -> None:
        draw_text(screen, text, color, role, **{anchor: pos})

    def _change(self, network, resource: str) -> float:
        """Variation attendue par tour ; pour l'or, tout le royaume, entretien déduit."""
        if resource == "gold":
            return gold_change(self.city.state, self.city.owner)
        return material_change(network, resource)

    def _draw_row(self, screen, network, resource: str, y: int) -> None:
        x = self.rect.x
        row = pygame.Rect(x + _PAD, y + 1, _SIZE[0] - 2 * _PAD, _ROW_H - 3)
        pygame.draw.rect(screen, C_PANEL_BG, row)
        middle = row.centery
        icon = load_image(f"resources/{resource}1", resource)
        icon = pygame.transform.scale_by(icon, 2)
        screen.blit(icon, icon.get_rect(center=(x + _PAD + 14, middle)))
        label = "Or du royaume" if resource == "gold" else resource_label(resource)
        self._write(screen, self._text, label, C_TEXT, (x + _PAD + 28, middle), "midleft")
        stock, capacity = network[resource], network.capacity(resource)
        color = C_GOLD if stock >= capacity else C_TEXT_BRIGHT
        gauge(screen, pygame.Rect(x + _STOCK_X - 76, row.bottom - 8, 76, 6),
              stock / capacity, C_GOLD if stock >= capacity else C_BORDER_LIT)
        self._write(
            screen, self._text, f"{stock:g}/{capacity}", color, (x + _STOCK_X, middle - 4), "midright"
        )
        change = self._change(network, resource)
        self._write(
            screen, self._text, f"{change:+g}", change_color(change), (x + _CHANGE_X, middle),
            "midright",
        )
        if resource == "gold":
            return
        text = reserve_label(network, resource)
        self._write(screen, self._text, text, C_TEXT_BRIGHT, (x + _RESERVE_X, middle))

    def _draw_close(self, screen, hovered: bool) -> None:
        small_button(screen, self._close_rect(), "cross", hovered)

    def _draw_warehouse(self, screen, network, mouse_pos, draw_cost) -> None:
        box, cost = self.warehouse_rect(), self.city.warehouse_cost
        payable = cost is not None and network.can_pay(cost)
        hovered = payable and box.collidepoint(mouse_pos)
        pressed = hovered and pygame.mouse.get_pressed()[0]
        face, color = button_face(screen, box, float(hovered), pressed, muted=not payable)
        y = face.centery if cost is None else face.y + 13
        self._write(screen, self._text, warehouse_label(self.city), color, (face.centerx, y))
        if cost is not None:
            draw_cost(screen, face, cost, network)
