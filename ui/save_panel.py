"""
Liste des sauvegardes : pour en charger une (accueil, menu pause) ou en écrire une (menu pause).

Le dossier n'est relu qu'à l'ouverture et après un changement, jamais à chaque image.
"""

from datetime import datetime, timedelta
from typing import Optional

import pygame

from core.saves import MAX_NAME, Save, SaveFolder, SaveKind, clean_name
from ui.button import Button
from ui.confirm_dialog import ConfirmDialog
from ui.fonts import HEADING, TEXT, draw_text, text_width
from ui.frames import panel as draw_panel
from ui.glyphs import draw_glyph
from ui.labels import MAP_SIZE_LABELS
from ui.palette import (
    C_BLUE_ACC, C_BORDER, C_GOLD, C_PANEL_BG2, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW,
)
from ui.widgets import small_button

LOAD, SAVE = "load", "save"

_MAX_SIZE = (700, 520)
_MARGIN = 10
_PAD = 18
_LIST_Y = 52
_FIELD_H = 34
_ROW_H = 46
_FOOTER_H = 80  # message et boutons
_BUTTON_H = 36
_CLOSE = 24
_SCROLLBAR = 6
_DOUBLE_CLICK = 400  # millisecondes
_ENTER = (pygame.K_RETURN, pygame.K_KP_ENTER)
_KIND_LABELS = {SaveKind.QUICK: "Rapide", SaveKind.AUTO: "Automatique"}


def date_label(saved_at: float, now: Optional[datetime] = None) -> str:
    """Date d'une sauvegarde, à l'heure de l'ordinateur."""
    now = now or datetime.now()
    try:
        date = datetime.fromtimestamp(saved_at)
    except (OSError, OverflowError, ValueError):
        return "Date inconnue"
    days = {now.date(): "Aujourd'hui", now.date() - timedelta(days=1): "Hier"}
    return f"{days.get(date.date(), f'{date:%d/%m/%Y}')}, {date:%H:%M}"


def details(save: Save) -> str:
    """Royaume, tour, carte et joueurs, ou ce qui empêche de charger."""
    if save.error:
        return f"Illisible : {save.error}"
    humans = "1 joueur" if save.humans == 1 else f"{save.humans} joueurs"
    return (f"{save.kingdom}  ·  Tour {save.turn}  ·  {MAP_SIZE_LABELS[save.map_size]} carte"
            f"  ·  {humans}, {save.ais} IA")


class SavePanel:
    """Panneau centré, qui reçoit toutes les entrées tant qu'il est ouvert."""

    def __init__(self, folder: SaveFolder):
        self.folder = folder
        self.visible = False
        self.mode = LOAD
        self.saves = []
        self.selected = 0
        self.name = ""  # nom saisi pour une nouvelle sauvegarde
        self.message = ""  # dernier échec
        self.rect = pygame.Rect((0, 0), _MAX_SIZE)
        self.dialog = ConfirmDialog()
        self.confirm_button = Button(0, 0, 190, _BUTTON_H, "", primary=True)
        self.delete_button = Button(0, 0, 150, _BUTTON_H, "Supprimer (Suppr)")
        self.close_button = Button(0, 0, 150, _BUTTON_H, "Retour (Échap)")
        self._on_choose = None
        self._replace_name = False  # la première lettre tapée remplace le nom proposé
        self._first = 0  # première ligne visible
        self._last_click = (None, 0)  # (ligne, instant)

    def open(self, mode: str, on_choose, name: str = "") -> None:
        """Montre la liste.

        Args:
            on_choose: reçoit la sauvegarde à charger, ou le nom sous lequel sauvegarder
            name: nom proposé pour sauvegarder
        """
        self.mode, self._on_choose, self.name = mode, on_choose, name
        self.visible, self._replace_name = True, True
        self.message, self.selected, self._first = "", -1, 0
        self._last_click = None, 0
        self.confirm_button.set_text(
            "Charger (Entrée)" if mode == LOAD else "Sauvegarder (Entrée)"
        )
        self.refresh()
        if mode == LOAD:
            self._select(next((i for i, save in enumerate(self.saves) if not save.error), 0))

    def close(self) -> None:
        self.visible = False
        self.dialog.close()

    @property
    def typing(self) -> bool:
        """Les lettres vont au nom de la sauvegarde."""
        return self.visible and self.mode == SAVE

    def refresh(self, message: str = "") -> None:
        """Relit le dossier, et montre un échec éventuel."""
        self.message = message
        self.saves = [save for save in self.folder.list() if self.mode == LOAD
                      or save.kind is SaveKind.MANUAL and not save.error]
        self._select(self.selected)

    @property
    def current(self) -> Optional[Save]:
        """Sauvegarde sélectionnée."""
        return self.saves[self.selected] if 0 <= self.selected < len(self.saves) else None

    # ---------- Mise en page ----------

    def layout(self, size) -> None:
        """Centre le panneau dans une fenêtre de cette taille."""
        before = self.rect.size
        self.rect.size = [min(most, n - 2 * _MARGIN) for most, n in zip(_MAX_SIZE, size)]
        if self.rect.size != before:
            self._select(self.selected)  # la garder à l'écran
        self.rect.center = size[0] // 2, size[1] // 2
        y = self.rect.bottom - _PAD - _BUTTON_H
        self.confirm_button.set_position(self.rect.x + _PAD, y)
        self.close_button.set_position(self.rect.right - _PAD - self.close_button.rect.width, y)
        self.delete_button.set_position(self.close_button.rect.x - 8 - self.delete_button.rect.width, y)

    def list_rect(self) -> pygame.Rect:
        top = self.rect.y + _LIST_Y + (_FIELD_H + 12 if self.mode == SAVE else 0)
        return pygame.Rect(self.rect.x + _PAD, top, self.rect.width - 2 * _PAD,
                           self.rect.bottom - _FOOTER_H - top)

    def field_rect(self) -> pygame.Rect:
        """Zone de saisie du nom."""
        left = self.rect.x + _PAD + 60
        return pygame.Rect(left, self.rect.y + _LIST_Y, self.rect.right - _PAD - left, _FIELD_H)

    def close_rect(self) -> pygame.Rect:
        return pygame.Rect(self.rect.right - _CLOSE - 14, self.rect.y + 14, _CLOSE, _CLOSE)

    @property
    def _room(self) -> int:
        """Nombre de lignes visibles à la fois."""
        return max(1, self.list_rect().height // _ROW_H)

    def row_rect(self, index: int) -> pygame.Rect:
        """Emprise d'une ligne visible."""
        area = self.list_rect()
        width = area.width - (_SCROLLBAR + 6 if len(self.saves) > self._room else 0)
        return pygame.Rect(area.x, area.y + (index - self._first) * _ROW_H, width, _ROW_H - 4)

    def _visible_rows(self) -> range:
        return range(self._first, min(len(self.saves), self._first + self._room))

    # ---------- Entrées ----------

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si le panneau est ouvert : rien ne doit le traverser."""
        if not self.visible:
            return False
        if self.dialog.visible:
            self.dialog.handle_event(event)
        elif event.type == pygame.KEYDOWN:
            self._press(event.key)
        elif event.type == pygame.TEXTINPUT and self.mode == SAVE:
            self._type(event.text)
        elif event.type == pygame.MOUSEWHEEL:
            self._scroll(-event.y)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._click(event.pos)
        return True

    def _press(self, key) -> None:
        if key == pygame.K_ESCAPE:
            self.close()
        elif key in _ENTER:
            self._confirm()
        elif key == pygame.K_DELETE:
            self._ask_delete()
        elif key in (pygame.K_UP, pygame.K_DOWN) and self.saves:
            self._choose_row(max(0, self.selected + (1 if key == pygame.K_DOWN else -1)))
        elif key == pygame.K_BACKSPACE and self.mode == SAVE:
            self.name = "" if self._replace_name else self.name[:-1]
            self._replace_name = False

    def _type(self, text: str) -> None:
        name = text if self._replace_name else self.name + text
        self.name, self._replace_name = name[:MAX_NAME], False

    def _click(self, pos) -> None:
        if self.close_rect().collidepoint(pos) or self.close_button.is_clicked(pos):
            self.close()
        elif self.confirm_button.is_clicked(pos):
            self._confirm()
        elif self.delete_button.is_clicked(pos):
            self._ask_delete()
        for i in self._visible_rows():
            if self.row_rect(i).collidepoint(pos):
                now, (row, before) = pygame.time.get_ticks(), self._last_click
                self._last_click = i, now
                self._choose_row(i)
                if row == i and now - before < _DOUBLE_CLICK:
                    self._last_click = None, 0
                    self._confirm()
                return

    def _choose_row(self, index: int) -> None:
        self._select(index)
        self.message = ""
        if self.mode == SAVE and self.current:
            self.name, self._replace_name = self.current.name, True

    def _select(self, index: int) -> None:
        self.selected = min(index, len(self.saves) - 1)
        self._first = max(self.selected - self._room + 1, min(self._first, max(0, self.selected)))
        self._scroll(0)

    def _scroll(self, rows: int) -> None:
        self._first = max(0, min(self._first + rows, len(self.saves) - self._room))

    def _confirm(self) -> None:
        if self.mode == LOAD:
            if self.current is None:
                return
            if self.current.error:
                self.message = f"Impossible à charger : {self.current.error}."
            else:
                self._on_choose(self.current)
            return
        name = clean_name(self.name)
        if not name:
            self.message = "Donnez un nom à la sauvegarde."
        elif same := self.folder.named(name):
            self.dialog.ask(
                "Remplacer cette sauvegarde ?",
                [(f"« {name} » sera perdue : {same.kingdom}, tour {same.turn}, "
                  f"{date_label(same.saved_at).lower()}.", C_TEXT)],
                "Remplacer", lambda: self._on_choose(name), icon="danger",
            )
        else:
            self._on_choose(name)

    def _ask_delete(self) -> None:
        save = self.current
        if save is None:
            return

        def delete():
            try:
                self.folder.delete(save)
            except OSError as error:
                self.refresh(f"Suppression impossible : {error.strerror}.")
            else:
                self.refresh()

        self.dialog.ask(
            "Supprimer cette sauvegarde ?",
            [(f"« {save.name} », {date_label(save.saved_at)}, sera effacée pour de bon.", C_TEXT)],
            "Supprimer", delete, icon="danger",
        )

    # ---------- Dessin ----------

    def draw(self, screen, mouse_pos, dt=0.016) -> None:
        if not self.visible:
            return
        self.layout(screen.get_size())
        covered = self.dialog.visible
        over = (-1, -1) if covered else mouse_pos
        rect = self.rect
        draw_panel(screen, rect)
        title = "Charger une partie" if self.mode == LOAD else "Sauvegarder la partie"
        draw_text(screen, title, C_GOLD, HEADING, midleft=(rect.x + _PAD, rect.y + 27))
        small_button(screen, self.close_rect(), "cross", self.close_rect().collidepoint(over))
        if self.mode == SAVE:
            self._draw_field(screen)
        for i in self._visible_rows():
            self._draw_row(screen, i, over)
        self._draw_scrollbar(screen)
        area = self.list_rect()
        if not self.saves:
            text = "Aucune sauvegarde" if self.mode == LOAD else "Vos sauvegardes apparaîtront ici"
            draw_text(screen, text, C_TEXT_DIM, center=area.center)
        if self.message:
            y = rect.bottom - _FOOTER_H + 14
            icon = draw_glyph(screen, "danger", C_RED, midleft=(rect.x + _PAD, y))
            draw_text(screen, self.message, C_RED, max_width=rect.right - _PAD - icon.right - 8,
                      midleft=(icon.right + 8, y))
        self.delete_button.muted = self.current is None
        self.confirm_button.muted = self.mode == LOAD and (
            self.current is None or bool(self.current.error)
        )
        for button in (self.confirm_button, self.delete_button, self.close_button):
            button.update(over, dt)
            button.draw(screen)
        self.dialog.update(mouse_pos, dt)
        self.dialog.draw(screen)

    def _draw_field(self, screen) -> None:
        """Nom saisi, en creux ; proposé, il est surligné car la première lettre le remplace."""
        field = self.field_rect()
        draw_text(screen, "Nom", C_TEXT, HEADING, midleft=(self.rect.x + _PAD, field.centery))
        pygame.draw.rect(screen, SHADOW, field)
        pygame.draw.rect(screen, C_GOLD, field, 1)
        width = min(text_width(self.name, HEADING), field.width - 20)
        text = pygame.Rect(field.x + 8, field.y + 5, width, field.height - 10)
        if self._replace_name and self.name:
            pygame.draw.rect(screen, C_BORDER, text.inflate(6, 0))
        draw_text(screen, self.name, C_TEXT_BRIGHT, HEADING, field.width - 20,
                  midleft=(text.x, field.centery))
        if pygame.time.get_ticks() % 1000 < 600:
            pygame.draw.rect(screen, C_GOLD, (text.right + 3, text.y + 2, 2, text.height - 4))

    def _draw_row(self, screen, index: int, mouse_pos) -> None:
        save, rect = self.saves[index], self.row_rect(index)
        selected = index == self.selected
        pygame.draw.rect(screen, C_PANEL_BG2, rect)
        if selected or rect.collidepoint(mouse_pos):
            pygame.draw.rect(screen, C_GOLD if selected else C_BORDER, rect, 1)
        if selected:  # repérée aussi par un trait à gauche
            pygame.draw.rect(screen, C_GOLD, (rect.x, rect.y, 4, rect.height))
        x, top, bottom = rect.x + 14, rect.y + 13, rect.bottom - 11
        date = draw_text(screen, date_label(save.saved_at), C_TEXT_DIM,
                         midright=(rect.right - 10, top))
        if save.error:
            x = draw_glyph(screen, "danger", C_RED, 2, midleft=(x, rect.centery)).right + 10
        elif save.kind in _KIND_LABELS:
            draw_text(screen, _KIND_LABELS[save.kind], C_BLUE_ACC, midright=(rect.right - 10, bottom))
        draw_text(screen, save.name, C_TEXT_BRIGHT, HEADING, date.left - x - 10, midleft=(x, top))
        draw_text(screen, details(save), C_RED if save.error else C_TEXT, TEXT,
                  rect.right - 100 - x, midleft=(x, bottom))

    def _draw_scrollbar(self, screen) -> None:
        if len(self.saves) <= self._room:
            return
        area = self.list_rect()
        track = pygame.Rect(area.right - _SCROLLBAR, area.y, _SCROLLBAR, self._room * _ROW_H - 4)
        pygame.draw.rect(screen, SHADOW, track)
        height = max(16, track.height * self._room // len(self.saves))
        spare = track.height - height
        y = track.y + spare * self._first // (len(self.saves) - self._room)
        pygame.draw.rect(screen, C_GOLD, (track.x, y, _SCROLLBAR, height))
