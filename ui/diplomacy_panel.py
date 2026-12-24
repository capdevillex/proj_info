"""
Écran de diplomatie : les royaumes rencontrés à gauche, celui qui est choisi à droite.

La partie droite montre d'abord les offres qui attendent une réponse, puis la relation, et enfin
ce que le joueur peut faire ; une action impossible reste affichée avec sa raison.

Comme les autres panneaux, il ne modifie pas la partie : click() dit ce que demande un clic, et
UIManager le transmet au moteur. Rien n'est recalculé tant que invalidate() n'est pas appelé et
que ni le tour, ni le joueur, ni le survol ne changent.
"""

import pygame

from config import GameConfig as gc
from core.systems import diplomacy as rules
from core.treasury import MATERIALS
from ui.diplomacy_content import (
    BUY, SELL, STATUS_LOOK, actions, exchanges, intel_offers, offer_text, relation_label,
    status_lines,
)
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel_image
from ui.glyphs import draw_glyph
from ui.labels import resource_label
from ui.notifications import wrap_text
from ui.palette import (
    C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT,
    C_TEXT_DIM, SHADOW,
)
from ui.sprites import load_image
from ui.tooltip_content import TooltipSection
from ui.widgets import button_face, heading, pennant, small_button

_MARGIN = 6  # écart avec les bords de la zone de carte
_MAX_SIZE = (940, 640)
_PAD = 12
_HEAD_H = 42
_FOOT_H = 26  # dernière réponse reçue
_ROW_H = 46
_LINE_H = 18
_BUTTON_H = 30
_SMALL = 24
_SCROLL_W = 10
_WHEEL_STEP = 48
_GAP = 8


class DiplomacyPanel:
    """Grand panneau posé sur la carte, dont les deux colonnes défilent séparément."""

    def __init__(self):
        self.visible = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._bounds = None
        self.reset()

    def reset(self) -> None:
        """Ferme le panneau et oublie tout de la partie ou du joueur précédent."""
        self.visible = False
        self.selected = None  # royaume affiché à droite
        self.reply = None  # dernière réponse : (texte, accepté)
        self._offset = {"list": 0, "detail": 0}
        self._signature = self._drawn_key = self._surface = None
        self._mouse = (0, 0)
        self._zones = {}
        self._kingdoms, self._offers = [], []

    def toggle(self, state) -> None:
        """Ouvre le panneau pour le joueur courant, ou le ferme."""
        if self.visible:
            self.close()
        else:
            self.open(state)

    def open(self, state, kingdom_id=None) -> None:
        """Ouvre le panneau, sur un royaume donné ou sur celui dont une offre attend."""
        self.visible, self.reply = True, None
        self.invalidate()
        if kingdom_id is not None:
            self._select(kingdom_id)
        self._refresh(state)
        if kingdom_id is None and self._offers:
            self._select(self._offers[0].sender)
            self._refresh(state)

    def close(self) -> None:
        self.visible = False

    def invalidate(self) -> None:
        """À appeler quand la diplomatie ou les stocks ont pu changer."""
        self._signature = None

    def set_bounds(self, bounds) -> None:
        """Place le panneau dans la zone de carte (gauche, haut, droite, bas)."""
        if bounds != self._bounds:
            self._bounds = bounds
            self.invalidate()

    def _select(self, kingdom_id: int) -> None:
        if kingdom_id != self.selected:
            self.selected, self.reply = kingdom_id, None
            self._offset["detail"] = 0
        self.invalidate()

    # ---------- Données et mise en page ----------

    def _refresh(self, state) -> None:
        signature = (id(state), state.turn, state.current_player)
        if signature == self._signature:
            return
        self._signature, self._state, self._drawn_key = signature, state, None
        self._player = player = state.current_player
        known = rules.known_kingdoms(state, player)
        self._kingdoms = sorted(known, key=lambda k: rules.is_city_state(state, k))
        self._offers = [p for p in state.diplomacy.proposals
                        if p.receiver == player and p.sender in self._kingdoms]
        if self.selected not in self._kingdoms:
            self.selected = self._kingdoms[0] if self._kingdoms else None
        self._layout()

    def _layout(self) -> None:
        """Calcule la taille du panneau, le contenu de ses colonnes et ses zones sensibles."""
        left, top, right, bottom = self._bounds
        width = min(_MAX_SIZE[0], right - left - 2 * _MARGIN)
        highest = min(_MAX_SIZE[1], bottom - top - 2 * _MARGIN)
        list_w = min(260, width * 29 // 100)
        self._views = {
            "list": pygame.Rect(_PAD, _HEAD_H, list_w - _SCROLL_W - 4, 0),
            "detail": pygame.Rect(_PAD + list_w + _GAP, _HEAD_H, 0, 0),
        }
        self._views["detail"].width = width - _PAD - _SCROLL_W - 4 - self._views["detail"].x
        self._items, content = [], {"list": len(self._kingdoms) * _ROW_H, "detail": 0}
        if self.selected is not None:
            content["detail"] = self._place_detail(self._views["detail"].width)
        height = _HEAD_H + max(180, *content.values()) + _FOOT_H + _PAD
        height = min(height, highest)
        self.rect = pygame.Rect((left + right - width) // 2, (top + bottom - height) // 2,
                                width, height)
        self._close_rect = pygame.Rect(width - _SMALL - _PAD, 10, _SMALL, _SMALL)
        self._max_offset = {}
        for name, view in self._views.items():
            view.height = height - _HEAD_H - _FOOT_H - _PAD
            self._max_offset[name] = max(0, content[name] - view.height)
            self._offset[name] = min(self._offset[name], self._max_offset[name])
        self._place_zones()

    def _place_detail(self, width: int) -> int:
        """Empile les éléments de droite : [(genre, rect relatif, contenu)]. Rend leur hauteur."""
        state, player, other = self._state, self._player, self.selected
        y = 0

        def add(kind, height, data=None, x=0, w=width, advance=True):
            nonlocal y
            self._items.append((kind, pygame.Rect(x, y, w, height), data))
            y += height if advance else 0

        add("title", 30)
        for i, proposal in enumerate(self._offers):
            if proposal.sender != other:
                continue
            lines = wrap_text(offer_text(state, proposal), width - 40, text_width)
            y += 2
            add("offer", len(lines) * _LINE_H + _BUTTON_H + 16, (i, lines))
            y += _GAP
        for text, color in status_lines(state, player, other):
            for line in wrap_text(text, width, text_width):
                add("line", _LINE_H, (line, color))
        y += 6
        add("heading", 22, "Actions")
        self._actions, self._intel = actions(state, player, other), []
        button_w = 176
        def add_actions(first, chosen):
            for i, action in enumerate(chosen, first):
                text = wrap_text(action.error or action.effect, width - button_w - 32, text_width)
                add("action", max(_BUTTON_H, len(text) * _LINE_H) + 6, (i, text), w=button_w)

        add_actions(0, self._actions)
        self._exchanges = exchanges(state, player, other)
        if self._exchanges:
            y += 4
            add("heading", 22, f"Commerce : lots de {gc.EXCHANGE_LOT}, au prix selon leurs stocks")
            columns = len(MATERIALS)
            side = max(text_width(SELL), text_width(BUY)) + 6
            cell = (width - side) // columns
            for i, resource in enumerate(MATERIALS):
                add("material", 20, resource, side + i * cell, cell - 3, advance=i == columns - 1)
            for i in range(len(self._exchanges)):
                if i % columns == 0:
                    add("verb", _BUTTON_H, BUY if i else SELL, w=side, advance=False)
                add("exchange", _BUTTON_H + 2, i, side + i % columns * cell, cell - 3,
                    advance=i % columns == columns - 1)
            y += 4
            intelligence = intel_offers(state, player, other)
            add_actions(len(self._actions), intelligence)
            self._intel = intelligence
        return y

    def _on_view(self, name: str, rect) -> pygame.Rect:
        """Emprise dans le panneau d'un élément d'une colonne."""
        view = self._views[name]
        return rect.move(view.x, view.y - self._offset[name])

    def _place_zones(self) -> None:
        zones = self._zones = {("close",): self._close_rect}
        for name, view in self._views.items():
            if self._max_offset[name]:
                zones["scroll", name] = pygame.Rect(view.right + 4, view.y, _SCROLL_W, view.height)
        for i, kingdom_id in enumerate(self._kingdoms):
            row = pygame.Rect(0, i * _ROW_H, self._views["list"].width, _ROW_H - 4)
            zones["select", kingdom_id] = self._on_view("list", row)
        for kind, rect, data in self._items:
            box = self._on_view("detail", rect)
            if kind == "action":
                zones["action", data[0]] = pygame.Rect(box.x, box.y, box.width, _BUTTON_H)
            elif kind == "exchange":
                zones["exchange", data] = pygame.Rect(box.x, box.y, box.width, _BUTTON_H)
            elif kind == "offer":
                y, half = box.bottom - _BUTTON_H - 6, min(150, (box.width - 24) // 2)
                zones["accept", data[0]] = pygame.Rect(box.x + 8, y, half, _BUTTON_H)
                zones["refuse", data[0]] = pygame.Rect(box.x + 16 + half, y, half, _BUTTON_H)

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
                if key[0] in ("close", "scroll"):
                    return key
                if self._views["list" if key[0] == "select" else "detail"].collidepoint(local):
                    return key
        return None

    def zone_rect(self, key) -> pygame.Rect:
        """Emprise d'une zone sensible à l'écran."""
        return self._zones[key].move(self.rect.topleft)

    def action_rect(self, kingdom_id: int, key: str) -> pygame.Rect:
        """Où cliquer pour une action envers un royaume : d'abord sa ligne, puis le bouton."""
        if kingdom_id == self.selected:
            for i, action in enumerate(self._actions):
                if action.key == key:
                    return self.zone_rect(("action", i)).clip(
                        self._views["detail"].move(self.rect.topleft))
        zone = ("select", kingdom_id)
        return self.zone_rect(zone) if zone in self._zones else pygame.Rect(0, 0, 0, 0)

    def offer_rect(self, kingdom_id: int, kind: str, scroll: bool = False) -> pygame.Rect:
        """Où cliquer pour une offre de ce genre envers un royaume : d'abord sa ligne, puis le
        premier bouton possible, `kind` étant le genre de l'offre ou "war".

        Args:
            scroll: fait défiler la page jusqu'à ce bouton.
        """
        if kingdom_id != self.selected:
            zone = ("select", kingdom_id)
            return self.zone_rect(zone) if zone in self._zones else pygame.Rect(0, 0, 0, 0)
        for group, offers in (("action", self._actions + self._intel), ("exchange", self._exchanges)):
            for i, action in enumerate(offers):
                wanted = action.proposal.kind if action.proposal else action.key
                if wanted == kind and action.error is None and (group, i) in self._zones:
                    view = self._views["detail"]
                    zone = self._zones[group, i]
                    if scroll and not view.contains(zone):
                        self._scroll_to("detail", self._offset["detail"] + zone.y - view.y - 40)
                        zone = self._zones[group, i]
                    return zone.move(self.rect.topleft).clip(view.move(self.rect.topleft))
        return pygame.Rect(0, 0, 0, 0)

    def _action(self, key):
        return (self._actions + self._intel if key[0] == "action" else self._exchanges)[key[1]]

    def click(self, pos):
        """Applique ce qui ne concerne que l'affichage, et rend ce qui revient à l'appelant.

        Returns:
            ("close",), ("answer", offre, accepter), ("act", Action, royaume) ou None. Une action
            impossible ne rend rien : sa raison est déjà affichée.
        """
        key = self.zone_at(pos)
        if key is None:
            return None
        if key[0] == "close":
            return key
        if key[0] == "scroll":
            self.drag(key[1], pos)
        elif key[0] == "select":
            self._select(key[1])
            self._refresh(self._state)
        elif key[0] in ("accept", "refuse"):
            return "answer", self._offers[key[1]], key[0] == "accept"
        elif self._action(key).error is None:
            return "act", self._action(key), self.selected
        return None

    def scroll(self, notches: float) -> None:
        """Fait défiler la colonne survolée, vers le haut si `notches` est positif."""
        if self._signature is None or not self._kingdoms:
            return
        over_list = self._mouse[0] - self.rect.x < self._views["detail"].x
        name = "list" if over_list else "detail"
        self._scroll_to(name, self._offset[name] - notches * _WHEEL_STEP)

    def drag(self, name: str, pos) -> None:
        """Amène l'ascenseur d'une colonne sous la souris."""
        view, thumb = self._views[name], self._thumb(name).height
        y = pos[1] - self.rect.y - view.y - thumb / 2
        self._scroll_to(name, self._max_offset[name] * y / max(1, view.height - thumb))

    def _scroll_to(self, name: str, offset: float) -> None:
        self._offset[name] = max(0, min(int(offset), self._max_offset[name]))
        self._place_zones()

    def _thumb(self, name: str) -> pygame.Rect:
        track, hidden = self._zones["scroll", name], self._max_offset[name]
        height = max(24, track.height * track.height // (hidden + track.height))
        y = (track.height - height) * self._offset[name] // hidden
        return pygame.Rect(track.x, track.y + y, track.width, height)

    def tooltip(self, pos) -> list:
        """Détail d'un échange, dont le bouton ne montre que le prix ; sinon une liste vide."""
        key = self.zone_at(pos)
        if key is None or key[0] != "exchange":
            return []
        action = self._action(key)
        lines = [(action.effect, C_TEXT)]
        if action.error:
            lines.append((action.error, C_RED))
        return [TooltipSection(resource_label(action.proposal.resource), tuple(lines), C_GOLD)]

    # ---------- Dessin ----------

    def draw(self, screen, state, mouse_pos) -> None:
        """Dessine le panneau pour le joueur courant, s'il est ouvert."""
        if not self.visible:
            return
        self._mouse = mouse_pos
        self._refresh(state)
        hovered = self.zone_at(mouse_pos)
        pressed = hovered is not None and bool(pygame.mouse.get_pressed()[0])
        if pressed and hovered[0] == "scroll":
            self.drag(hovered[1], mouse_pos)
        key = (hovered, pressed, *self._offset.values(), self.reply)
        if key != self._drawn_key:
            self._surface = self._build(hovered, pressed)
            self._drawn_key = key
        screen.blit(self._surface, self.rect)

    def _build(self, hovered, pressed):
        surface = panel_image(self.rect.size, C_PANEL_BG2, C_BORDER_LIT, C_GOLD).copy()
        self._hovered, self._pressed = hovered, pressed
        draw_text(surface, "Diplomatie", C_TEXT_BRIGHT, HEADING, midleft=(_PAD + 2, _HEAD_H // 2 + 1))
        small_button(surface, self._close_rect, "cross", hovered == ("close",))
        if not self._kingdoms:
            middle = self.rect.width // 2, self.rect.height // 2
            draw_text(surface, "Vous n'avez rencontré personne", C_TEXT_BRIGHT, HEADING,
                      center=(middle[0], middle[1] - 14))
            draw_text(surface, "Explorez la carte : un royaume aperçu apparaîtra ici.", C_TEXT,
                      max_width=self.rect.width - 2 * _PAD, center=(middle[0], middle[1] + 16))
            return surface
        surface.set_clip(self._views["list"])
        for kingdom_id in self._kingdoms:
            self._draw_row(surface, kingdom_id)
        surface.set_clip(self._views["detail"])
        for kind, rect, data in self._items:
            getattr(self, f"_draw_{kind}")(surface, self._on_view("detail", rect), data)
        surface.set_clip(None)
        x = self._views["detail"].x - _GAP // 2 - 1
        pygame.draw.line(surface, SHADOW, (x, _HEAD_H), (x, self.rect.height - _PAD - _FOOT_H))
        for name in self._views:
            if self._max_offset[name]:
                pygame.draw.rect(surface, SHADOW, self._zones["scroll", name])
                color = C_GOLD if hovered == ("scroll", name) else C_BORDER_LIT
                pygame.draw.rect(surface, color, self._thumb(name).inflate(-2, -2))
        self._draw_reply(surface)
        return surface

    def _button(self, surface, key, active=False, muted=False, primary=False):
        hover = key == self._hovered
        return button_face(surface, self._zones[key], float(hover and not muted),
                           hover and self._pressed and not muted, active, primary, muted)

    def _draw_row(self, surface, kingdom_id: int) -> None:
        state = self._state
        kingdom = state.get_kingdom(kingdom_id)
        face, color = self._button(surface, ("select", kingdom_id), active=kingdom_id == self.selected)
        pennant(surface, pygame.Rect(face.x + 5, face.y + 5, 18, face.height - 10), kingdom.color)
        relation = state.diplomacy.relation(self._player, kingdom_id)
        x, right = face.x + 30, face.right - 6
        if any(p.sender == kingdom_id for p in self._offers):
            right = draw_glyph(surface, "letter", C_GOLD, midright=(right, face.y + 11)).left - 5
        draw_text(surface, kingdom.name, color, max_width=right - x, midleft=(x, face.y + 11))
        symbol, tint = STATUS_LOOK[relation.at(state.turn)]
        y = face.y + 28
        x = draw_glyph(surface, symbol, tint, midleft=(x, y)).right + 5
        label = relation_label(state, self._player, kingdom_id)
        if state.get_kingdom(kingdom_id).is_city_state:
            label += " · Cité-État"
        end = face.right - 6
        if relation.trade:
            end = draw_glyph(surface, "coins", C_GOLD, midright=(end, y)).left - 5
        draw_text(surface, label, tint, max_width=end - x, midleft=(x, y))

    def _draw_title(self, surface, rect, _) -> None:
        kingdom = self._state.get_kingdom(self.selected)
        cloth = pygame.Rect(rect.x, rect.y + 4, 18, 22)
        pennant(surface, cloth, kingdom.color)
        kind = "Cité-État" if kingdom.is_city_state else "IA" if kingdom.is_ai else "Joueur humain"
        label = draw_text(surface, kind, C_TEXT_DIM, midright=(rect.right, rect.centery + 1))
        draw_text(surface, kingdom.name, C_TEXT_BRIGHT, HEADING,
                  label.left - cloth.right - 18, midleft=(cloth.right + 8, rect.centery))

    def _draw_offer(self, surface, rect, data) -> None:
        index, lines = data
        pygame.draw.rect(surface, C_GOLD, rect)
        pygame.draw.rect(surface, C_PANEL_BG, rect.inflate(-2, -2))
        draw_glyph(surface, "letter", C_GOLD, midleft=(rect.x + 8, rect.y + 15))
        for i, line in enumerate(lines):
            draw_text(surface, line, C_TEXT_BRIGHT, midleft=(rect.x + 27, rect.y + 15 + i * _LINE_H))
        for key, label, primary in (("accept", "Accepter", True), ("refuse", "Refuser", False)):
            face, color = self._button(surface, (key, index), primary=primary)
            draw_text(surface, label, color, center=face.center)

    @staticmethod
    def _draw_line(surface, rect, data) -> None:
        draw_text(surface, data[0], data[1], midleft=(rect.x, rect.centery))

    @staticmethod
    def _draw_heading(surface, rect, text) -> None:
        heading(surface, text, rect.x, rect.centery, rect.right)

    def _draw_action(self, surface, rect, data) -> None:
        index, lines = data
        action = self._action(("action", index))
        face, color = self._button(surface, ("action", index), muted=action.error is not None)
        draw_text(surface, action.label, color, max_width=face.width - 8, center=face.center)
        x, y = rect.right + 8, rect.y + _BUTTON_H // 2 - (len(lines) - 1) * _LINE_H // 2
        if action.error:
            draw_glyph(surface, "lock", C_RED, midleft=(x, y))
        y = max(y, rect.y + 9)
        for i, line in enumerate(lines):
            draw_text(surface, line, C_RED if action.error else C_TEXT_DIM,
                      midleft=(x + (13 if action.error else 0), y + i * _LINE_H))

    @staticmethod
    def _draw_verb(surface, rect, text) -> None:
        draw_text(surface, text, C_TEXT_DIM, midleft=rect.midleft)

    @staticmethod
    def _draw_material(surface, rect, resource) -> None:
        icon = load_image(f"resources/{resource}1", resource)
        x = surface.blit(icon, icon.get_rect(midleft=(rect.x + 1, rect.centery))).right + 4
        draw_text(surface, resource_label(resource), C_TEXT, max_width=rect.right - x,
                  midleft=(x, rect.centery))

    def _draw_exchange(self, surface, _, index) -> None:
        action = self._exchanges[index]
        face, color = self._button(surface, ("exchange", index), muted=action.error is not None)
        width = face.width - 6
        if action.error:
            icon = draw_glyph(surface, "lock", C_TEXT_DIM, midleft=(face.x + 5, face.centery))
            draw_text(surface, action.label, color, max_width=face.right - icon.right - 8,
                      midleft=(icon.right + 5, face.centery))
        else:
            draw_text(surface, action.label, color, max_width=width, center=face.center)

    def _draw_reply(self, surface) -> None:
        """Réponse à la dernière demande, au pied du panneau."""
        if self.reply is None:
            return
        text, accepted = self.reply
        color = C_GREEN if accepted else C_RED
        y = self.rect.height - _PAD - _FOOT_H // 2 + 4
        icon = draw_glyph(surface, "check" if accepted else "cross", color, midleft=(_PAD + 2, y))
        draw_text(surface, text, color, max_width=self.rect.width - 2 * _PAD - icon.right,
                  midleft=(icon.right + 7, y))
