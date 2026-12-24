"""
Écran des personnages : mes personnages à gauche, celui qui est choisi (ou les candidats) à droite.

Les rangées viennent de ui/character_content.py. Comme les autres panneaux, il ne modifie pas la
partie : click() rend l'action demandée, que ui/character_desk.py transmet au moteur. La page
n'est refaite que si invalidate() est appelé ou si le tour change.
"""

import pygame

from core.characters.service import EMERGENCIES
from ui.character_content import (
    Buttons, Card, Heading, Link, Stepper, Text, detail_rows, post_line, recruit_rows,
)
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel_image
from ui.notifications import wrap_text
from ui.palette import (
    C_BORDER_LIT, C_GOLD, C_PANEL_BG, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW,
)
from ui.portraits import face_badge, portrait
from ui.widgets import button_face, heading, small_button

_MARGIN = 6
_MAX_SIZE = (940, 640)
_PAD = 12
_HEAD_H = 78  # titre, puis consignes d'urgence
_ROW_H = 50  # une ligne de la liste
_LINE_H = 18
_BUTTON_H = 26
_SMALL = 24
_SCROLL_W = 10
_WHEEL_STEP = 48
RECRUIT = None  # sélection qui montre les candidats


class CharacterPanel:
    """Grand panneau posé sur la carte, dont les deux colonnes défilent séparément."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._bounds = None
        self.reset()

    def reset(self) -> None:
        """Ferme le panneau et oublie tout de la partie ou du joueur précédent."""
        self.visible = False
        self.selected = RECRUIT  # identifiant du personnage montré
        self.context = None  # ("city", id) ou ("group", ids) : qui il s'agit de diriger
        self.expanded = False
        self._offset = {"list": 0, "detail": 0}
        self._signature = self._surface = self._drawn_key = None
        self._mouse = (0, 0)

    def open(self, engine, context=None, selected=None) -> None:
        self.visible, self.context = True, context
        mine = engine.characters.of(engine.state.current_player)
        if selected is not None:
            self.select(selected)
        elif not any(c.id == self.selected for c in mine):
            self.select(mine[0].id if mine else RECRUIT)
        self.invalidate()
        self._refresh(engine)

    def close(self) -> None:
        self.visible, self.context = False, None

    def select(self, character_id) -> None:
        if character_id != self.selected:
            self.selected = character_id
            self._offset["detail"] = 0
        self.invalidate()

    def invalidate(self) -> None:
        self._signature = None

    def set_bounds(self, bounds) -> None:
        if bounds != self._bounds:
            self._bounds = bounds
            self.invalidate()

    # ---------- Mise en page ----------

    def _refresh(self, engine) -> None:
        state = engine.state
        signature = (id(state), state.turn, state.current_player)
        if signature == self._signature:
            return
        self._signature, self._engine, self._drawn_key = signature, engine, None
        self._player = player = state.current_player
        self._mine = sorted(engine.characters.of(player), key=lambda c: c.id)
        chosen = next((c for c in self._mine if c.id == self.selected), None)
        if chosen is None:
            self.selected = RECRUIT

        left, top, right, bottom = self._bounds
        width = min(_MAX_SIZE[0], right - left - 2 * _MARGIN)
        height = min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN)
        self.rect = pygame.Rect((left + right - width) // 2, (top + bottom - height) // 2,
                                width, height)
        list_w = max(190, min(250, width * 28 // 100))
        view_h = height - _HEAD_H - _PAD
        self._views = {
            "list": pygame.Rect(_PAD, _HEAD_H, list_w - _SCROLL_W - 4, view_h),
            "detail": pygame.Rect(_PAD + list_w + 8, _HEAD_H,
                                  width - 2 * _PAD - list_w - 8 - _SCROLL_W - 4, view_h),
        }
        if chosen is None:
            rows = recruit_rows(engine, player, self.context)
        else:
            rows = detail_rows(engine, chosen, self.context, self.expanded)
        if self.context is not None:
            rows = [Text(self._context_title(state), C_GOLD),
                    Buttons([("Annuler la nomination", ("no_context",), False, False)])] + rows
        self._items, content = self._place(rows, self._views["detail"].width)
        heights = {"list": (len(self._mine) + 1) * _ROW_H, "detail": content}
        self._max_offset = {name: max(0, heights[name] - view_h) for name in heights}
        for name, limit in self._max_offset.items():
            self._offset[name] = min(self._offset[name], limit)
        self._place_zones()

    def _context_title(self, state) -> str:
        kind, value = self.context
        if kind == "city":
            city = state.get_city_by_id(value)
            return f"Qui doit gouverner {city.name if city else 'cette ville'} ?"
        count = len(value)
        return f"Qui doit mener {'cette unité' if count == 1 else f'ces {count} unités'} ?"

    @staticmethod
    def _place(rows, width: int):
        """Empile les rangées : [(genre, rect relatif, contenu, action, actif, grisé)]."""
        items, y = [], 0

        def add(kind, x, w, h, data=None, action=None, active=False, muted=False):
            items.append((kind, pygame.Rect(x, y, w, h), data, action, active, muted))

        for row in rows:
            if isinstance(row, Text):
                for line in wrap_text(row.text, width, text_width):
                    add("text", 0, width, _LINE_H, (line, row.color))
                    y += _LINE_H
                y += 2
            elif isinstance(row, Heading):
                y += 8
                add("heading", 0, width, 20, row.text)
                y += 22
            elif isinstance(row, Buttons):
                x = 0
                for label, action, active, muted in row.buttons:
                    w = min(width, text_width(label) + 22)
                    if x and x + w > width:
                        x, y = 0, y + _BUTTON_H + 4
                    add("button", x, w, _BUTTON_H, label, action, active, muted)
                    x += w + 6
                y += _BUTTON_H + 6
            elif isinstance(row, Stepper):
                right = width - 2 * _BUTTON_H - 84
                add("text", 0, right, _BUTTON_H, (row.label, C_TEXT))
                add("button", right, _BUTTON_H, _BUTTON_H, "-", row.minus, False, not row.minus)
                add("value", right + _BUTTON_H, 84, _BUTTON_H, row.value)
                add("button", width - _BUTTON_H, _BUTTON_H, _BUTTON_H, "+", row.plus, False,
                    not row.plus)
                y += _BUTTON_H + 4
            elif isinstance(row, Card):
                side = 32 * row.factor
                if width - side - 10 < 230:  # étroit : un portrait plus petit
                    side = 32 * (row.factor - 1)
                lines = [(line, color) for text, color in row.lines
                         for line in wrap_text(text, width - side - 10, text_width)]
                h = max(side, len(lines) * _LINE_H)
                y += 6
                add("portrait", 0, side, side, row.character)
                for i, line in enumerate(lines):
                    items.append(("text", pygame.Rect(side + 10, y + i * _LINE_H,
                                                      width - side - 10, _LINE_H),
                                  line, None, False, False))
                y += h + 6
            elif isinstance(row, Link):
                for line in wrap_text(row.text, width - 8, text_width):
                    add("link", 0, width, _LINE_H, (line, row.color), row.action)
                    y += _LINE_H
                y += 2
        return items, y

    def _on_view(self, name: str, rect) -> pygame.Rect:
        view = self._views[name]
        return rect.move(view.x, view.y - self._offset[name])

    def _place_zones(self) -> None:
        """Zones sensibles, en coordonnées du panneau : [(clé, rect, colonne)]."""
        width = self.rect.width
        zones = self._zones = [(("close",), pygame.Rect(width - _SMALL - _PAD, 10,
                                                        _SMALL, _SMALL), None)]
        orders = self._engine.state.roster.orders.get(self._player, ())
        x = _PAD
        self._orders = []
        for key, label in (*EMERGENCIES.items(), (None, "Retour à la normale")):
            box = pygame.Rect(x, 44, text_width(label) + 22, _BUTTON_H)
            active, muted = key in orders, key is None and not orders
            self._orders.append((label, box, active, muted))
            if not muted:
                zones.append((("emergency", key), box, None))
            x = box.right + 6
        for name, view in self._views.items():
            if self._max_offset[name]:
                zones.append((("scroll", name),
                              pygame.Rect(view.right + 4, view.y, _SCROLL_W, view.height), None))
        for i, key in enumerate([RECRUIT, *(c.id for c in self._mine)]):
            row = pygame.Rect(0, i * _ROW_H, self._views["list"].width, _ROW_H - 4)
            zones.append((("select", key), self._on_view("list", row), "list"))
        for kind, rect, _, action, _, muted in self._items:
            if action is not None and not muted and kind in ("button", "link"):
                zones.append((action, self._on_view("detail", rect), "detail"))

    # ---------- Souris ----------

    def contains(self, pos) -> bool:
        return self.visible and self.rect.collidepoint(pos)

    def zone_at(self, pos):
        """Action de la zone sensible sous ce point de l'écran, ou None."""
        if not self.contains(pos):
            return None
        local = pos[0] - self.rect.x, pos[1] - self.rect.y
        return next((key for key, zone, view in self._zones if zone.collidepoint(local)
                     and (view is None or self._views[view].collidepoint(local))), None)

    def zone_rect(self, wanted) -> pygame.Rect:
        """Emprise à l'écran de la première zone dont l'action commence comme `wanted`."""
        for key, zone, view in self._zones:
            if key[:len(wanted)] == wanted:
                box = zone.clip(self._views[view]) if view else zone
                return box.move(self.rect.topleft)
        return pygame.Rect(0, 0, 0, 0)

    def reveal(self, wanted) -> pygame.Rect:
        """Fait défiler la page jusqu'à cette action, et rend son emprise."""
        for key, zone, view in self._zones:
            if view == "detail" and key[:len(wanted)] == wanted:
                top = zone.y - self._views[view].y + self._offset[view]
                self._scroll_to("detail", top - 40)
                break
        return self.zone_rect(wanted)

    def click(self, pos):
        """Rend l'action demandée par ce clic, ou None ; choisit et fait défiler sur place."""
        key = self.zone_at(pos)
        if key is None:
            return None
        if key[0] == "scroll":
            self.drag(key[1], pos)
            return None
        if key[0] == "select":
            self.select(key[1])
            self._refresh(self._engine)
            return None
        return key

    def scroll(self, notches: float) -> None:
        if self._signature is None:
            return
        over_list = self._mouse[0] - self.rect.x < self._views["detail"].x
        name = "list" if over_list else "detail"
        self._scroll_to(name, self._offset[name] - notches * _WHEEL_STEP)

    def drag(self, name: str, pos) -> None:
        view, thumb = self._views[name], self._thumb(name).height
        y = pos[1] - self.rect.y - view.y - thumb / 2
        self._scroll_to(name, self._max_offset[name] * y / max(1, view.height - thumb))

    def _scroll_to(self, name: str, offset: float) -> None:
        self._offset[name] = max(0, min(int(offset), self._max_offset[name]))
        self._drawn_key = None
        self._place_zones()

    def _thumb(self, name: str) -> pygame.Rect:
        view, hidden = self._views[name], self._max_offset[name]
        height = max(24, view.height * view.height // (hidden + view.height))
        y = (view.height - height) * self._offset[name] // hidden
        return pygame.Rect(view.right + 4, view.y + y, _SCROLL_W, height)

    # ---------- Dessin ----------

    def draw(self, screen, engine, mouse_pos) -> None:
        if not self.visible:
            return
        self._mouse = mouse_pos
        self._refresh(engine)
        hovered = self.zone_at(mouse_pos)
        pressed = hovered is not None and bool(pygame.mouse.get_pressed()[0])
        if pressed and hovered[0] == "scroll":
            self.drag(hovered[1], mouse_pos)
        local = (mouse_pos[0] - self.rect.x, mouse_pos[1] - self.rect.y)
        spot = next((tuple(z) for _, z, _ in self._zones if z.collidepoint(local)), None)
        key = (spot, pressed, *self._offset.values())
        if key != self._drawn_key:
            self._surface, self._drawn_key = self._build(local, pressed), key
        screen.blit(self._surface, self.rect)

    def _button(self, surface, box, label, mouse, pressed, active=False, muted=False) -> None:
        hovered = not muted and box.collidepoint(mouse)
        face, color = button_face(surface, box, float(hovered), hovered and pressed,
                                  active=active, muted=muted)
        draw_text(surface, label, color, max_width=face.width - 4, center=face.center)

    def _build(self, mouse, pressed) -> pygame.Surface:
        size = self.rect.size
        surface = panel_image(size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        draw_text(surface, "Personnages", C_TEXT_BRIGHT, HEADING, midleft=(_PAD, 24))
        close = self._zones[0][1]
        small_button(surface, close, "cross", close.collidepoint(mouse))
        for label, box, active, muted in self._orders:
            self._button(surface, box, label, mouse, pressed, active, muted)
        for name, view in self._views.items():
            pygame.draw.rect(surface, C_PANEL_BG, view.inflate(8, 4))
            surface.set_clip(view)
            if name == "list":
                self._draw_list(surface, mouse)
            else:
                self._draw_detail(surface, mouse, pressed)
            surface.set_clip(None)
            if self._max_offset[name]:
                pygame.draw.rect(surface, SHADOW, (view.right + 4, view.y, _SCROLL_W, view.height))
                pygame.draw.rect(surface, C_BORDER_LIT, self._thumb(name).inflate(-2, 0))
        return surface

    def _draw_list(self, surface, mouse) -> None:
        state, width = self._engine.state, self._views["list"].width
        for i, c in enumerate([RECRUIT, *self._mine]):
            box = self._on_view("list", pygame.Rect(0, i * _ROW_H, width, _ROW_H - 4))
            chosen = self.selected == (c.id if c else RECRUIT)
            face, color = button_face(surface, box, float(box.collidepoint(mouse)), active=chosen)
            if c is None:
                draw_text(surface, "+ Recruter", C_TEXT_BRIGHT, center=face.center)
                continue
            badge = face_badge(c, 2)
            surface.blit(badge, badge.get_rect(midleft=(box.x + 3, box.centery - 1)))
            x = box.x + badge.get_width() + 8
            room = box.right - x - 6
            alert = f" ({len(c.proposals)})" if c.proposals else ""
            draw_text(surface, c.name + alert, C_TEXT_BRIGHT, max_width=room,
                      midleft=(x, box.centery - 10))
            draw_text(surface, post_line(state, c), color if not chosen else C_TEXT,
                      max_width=room, midleft=(x, box.centery + 8))

    def _draw_detail(self, surface, mouse, pressed) -> None:
        view = self._views["detail"]
        for kind, rect, data, action, active, muted in self._items:
            box = self._on_view("detail", rect)
            if not box.colliderect(view):
                continue
            if kind == "text":
                draw_text(surface, data[0], data[1], max_width=box.width,
                          midleft=(box.x, box.centery))
            elif kind == "heading":
                heading(surface, data, box.x, box.centery, box.right)
            elif kind == "button":
                self._button(surface, box, data, mouse, pressed, active, muted)
            elif kind == "value":
                draw_text(surface, data, C_TEXT_BRIGHT, center=box.center)
            elif kind == "portrait":
                image = portrait(data, box.width // 32)
                surface.blit(image, box)
            elif kind == "link":
                over = action is not None and box.collidepoint(mouse) and view.collidepoint(mouse)
                draw_text(surface, data[0], C_GOLD if over else data[1], max_width=box.width - 8,
                          midleft=(box.x, box.centery))
                if over:
                    pygame.draw.line(surface, C_TEXT_DIM, (box.x, box.bottom - 2),
                                     (box.x + text_width(data[0]), box.bottom - 2))
