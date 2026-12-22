"""
Panneau d'une ville : l'inventaire de son réseau, ce qu'il garde sans le convertir en or, et
l'entrepôt de la ville.

Les quantités, minimums et changements par tour sont ceux de toutes les villes reliées par la
route (voir core/systems/networks.py) ; l'or est celui du royaume entier. Le panneau ne modifie rien lui-même : action_at() dit ce que demande un clic, et UIManager
le transmet au moteur.
"""

import pygame

from config import GameConfig as gc
from core.systems.economy import Economy
from core.systems.networks import network_of
from core.treasury import MATERIALS
from ui.frames import panel
from ui.labels import names_label, resource_label
from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG, C_PANEL_BG2, C_RED,
    C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM,
)
from ui.sprites import load_image

RESERVE_STEP = 5  # par ville du réseau

_SIZE = (500, 370)
_PAD = 14
_HEAD_Y = 82
_ROW_TOP, _ROW_H = 96, 32
# Bords droits des colonnes chiffrées, puis centre de celle des réglages
_STOCK_X, _CHANGE_X, _RESERVE_X = 244, 318, 408
_STEP_SIZE = 22
_NAMES_CHARS = 42  # longueur de l'énumération des villes reliées


def next_reserve(network, resource: str, direction: int) -> int:
    """Minimum à garder après un clic sur − ou +, par pas de RESERVE_STEP par ville."""
    amount, step = network.reserve(resource), RESERVE_STEP * len(network.cities)
    if direction > 0:
        return min(network.capacity(resource), (amount // step + 1) * step)
    return max(0, -(-amount // step) * step - step)


def warehouse_label(city) -> str:
    """Ce qu'apporte le prochain niveau de l'entrepôt."""
    if city.warehouse_cost is None:
        return "Entrepôt au niveau maximal"
    level = city.warehouse + 1
    storage = gc.WAREHOUSE_STORAGE[level] - gc.WAREHOUSE_STORAGE[level - 1]
    gold = gc.WAREHOUSE_GOLD_STORAGE[level] - gc.WAREHOUSE_GOLD_STORAGE[level - 1]
    verb = "Bâtir l'entrepôt" if level == 1 else f"Entrepôt niveau {level}"
    return f"{verb} : +{storage} par ressource, +{gold} or"


class CityPanel:
    """Fenêtre centrée sur la carte, ouverte depuis le menu contextuel d'une ville."""

    def __init__(self):
        self.city = None
        self.rect = pygame.Rect((0, 0), _SIZE)
        self._title = pygame.font.SysFont("consolas,monospace", 17, bold=True)
        self._text = pygame.font.SysFont("consolas,monospace", 14)
        self._small = pygame.font.SysFont("consolas,monospace", 12)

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
        self.rect.center = ((left + right) // 2, (top + bottom) // 2)

    def contains(self, pos) -> bool:
        return self.visible and self.rect.collidepoint(pos)

    # Zones sensibles, en coordonnées de l'écran

    def _close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - 28, self.rect.y + 10, 18, 18)

    def warehouse_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.x + _PAD, self.rect.bottom - 58, _SIZE[0] - 2 * _PAD, 44)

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
        """Ce que demande un clic : ("reserve", ressource, quantité), "warehouse", "close" ou None."""
        if self._close_rect().collidepoint(pos):
            return "close"
        if self.warehouse_rect().collidepoint(pos):
            return "warehouse"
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
            text = "Aucune ville reliée par la route : matériaux non partagés"
        self._write(screen, self._small, text, C_TEXT_DIM, (x + _PAD, y + 57), "midleft")
        self._draw_close(screen, self._close_rect().collidepoint(mouse_pos))

        for text, right in (("Stock", _STOCK_X), ("Par tour", _CHANGE_X)):
            self._write(screen, self._small, text, C_GOLD, (x + right, y + _HEAD_Y), "midright")
        self._write(screen, self._small, "Garder au moins", C_GOLD, (x + _RESERVE_X, y + _HEAD_Y))

        steps = self.step_rects()
        for i, resource in enumerate((*MATERIALS, "gold")):
            self._draw_row(screen, network, resource, y + _ROW_TOP + i * _ROW_H)
        for (resource, direction), box in steps.items():
            self._draw_step(screen, network, box, direction, resource, box.collidepoint(mouse_pos))

        rate = f"{gc.CITY_CONVERSION_RATE} unités = 1 or"
        text = f"Surplus converti : {network.conversion_limit} unités par tour au plus ({rate})"
        self._write(
            screen, self._small, text, C_TEXT_DIM,
            (self.rect.centerx, y + _ROW_TOP + 5 * _ROW_H + 16),
        )
        self._draw_warehouse(screen, network, mouse_pos, draw_cost)

    @staticmethod
    def _write(screen, font, text, color, pos, anchor="center") -> None:
        image = font.render(text, True, color)
        screen.blit(image, image.get_rect(**{anchor: pos}))

    def _change(self, network, resource: str) -> float:
        """Variation attendue par tour ; pour l'or, tout le royaume, entretien déduit."""
        state = self.city.state
        if resource == "gold":
            cities = state.get_cities_by_owner(self.city.owner)
            spent = Economy.upkeep_by_kingdom(state).get(self.city.owner, 0)
        else:
            cities = network.cities
            spent = sum(c.food_consumption for c in cities) if resource == "food" else 0
        return sum(c.production.get(resource, 0) for c in cities) - spent

    def _draw_row(self, screen, network, resource: str, y: int) -> None:
        x = self.rect.x
        row = pygame.Rect(x + _PAD, y + 1, _SIZE[0] - 2 * _PAD, _ROW_H - 3)
        pygame.draw.rect(screen, C_PANEL_BG, row)
        middle = row.centery
        icon = load_image(f"resources/{resource}1", resource)
        screen.blit(icon, icon.get_rect(center=(x + _PAD + 14, middle)))
        label = "Or du royaume" if resource == "gold" else resource_label(resource)
        self._write(screen, self._text, label, C_TEXT, (x + _PAD + 28, middle), "midleft")
        stock, capacity = network[resource], network.capacity(resource)
        color = C_GOLD if stock >= capacity else C_TEXT_BRIGHT
        self._write(
            screen, self._text, f"{stock:g}/{capacity}", color, (x + _STOCK_X, middle), "midright"
        )
        change = self._change(network, resource)
        color = C_RED if change < 0 else C_GREEN if change else C_TEXT_DIM
        self._write(screen, self._text, f"{change:+g}", color, (x + _CHANGE_X, middle), "midright")
        if resource == "gold":
            return
        reserve = network.reserve(resource)
        text = "tout" if reserve >= capacity else f"{reserve}"
        self._write(screen, self._text, text, C_TEXT_BRIGHT, (x + _RESERVE_X, middle))

    def _draw_step(self, screen, network, box, direction: int, resource: str, hovered: bool) -> None:
        reserve = network.reserve(resource)
        usable = reserve > 0 if direction < 0 else reserve < network.capacity(resource)
        color = C_BORDER if not usable else C_GOLD if hovered else C_TEXT
        pygame.draw.rect(screen, color, box, 1)
        cx, cy = box.center
        pygame.draw.line(screen, color, (cx - 4, cy), (cx + 4, cy), 2)
        if direction > 0:
            pygame.draw.line(screen, color, (cx, cy - 4), (cx, cy + 4), 2)

    def _draw_close(self, screen, hovered: bool) -> None:
        box = self._close_rect()
        color = C_TEXT_BRIGHT if hovered else C_TEXT_DIM
        pygame.draw.rect(screen, color, box, 1)
        cross = box.inflate(-10, -10)
        pygame.draw.line(screen, color, cross.topleft, cross.bottomright, 2)
        pygame.draw.line(screen, color, cross.topright, cross.bottomleft, 2)

    def _draw_warehouse(self, screen, network, mouse_pos, draw_cost) -> None:
        box, cost = self.warehouse_rect(), self.city.warehouse_cost
        payable = cost is not None and network.can_pay(cost)
        border = C_GOLD if payable and box.collidepoint(mouse_pos) else C_BORDER_LIT
        pygame.draw.rect(screen, C_PANEL_BG, box)
        pygame.draw.rect(screen, border if payable else C_BORDER, box, 1)
        y = box.centery if cost is None else box.y + 14
        color = C_TEXT_BRIGHT if payable else C_TEXT_DIM
        self._write(screen, self._text, warehouse_label(self.city), color, (box.centerx, y))
        if cost is not None:
            draw_cost(screen, box, cost, network)
