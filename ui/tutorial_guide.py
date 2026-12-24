"""
Tutoriel à l'écran : une carte avec la leçon et ses objectifs, et des flèches dorées.

Les étapes et leur logique sont dans core/tutorial/ ; ce module les montre, transmet ce que fait
le joueur et choisit où se placer. La carte va là où elle ne cache ni ce qu'elle désigne, ni un
menu, ni « Fin du tour ». Quand un panneau occupe toute la place, elle se réduit à une ligne dans
la barre de statut (strip).

UIManager possède un TutorialGuide, inactif hors du tutoriel : il ne coûte alors rien.
"""

import math
import re
from functools import lru_cache

import pygame

from config import GameConfig as gc
from core.tutorial import chapters
from core.tutorial.progress import Tutorial
from core.tutorial.stage import PLAYER, Pointer, wake_up
from core.tutorial.steps import CLOSE_PANEL, HINTS
from ui.button import Button
from ui.camera import world_to_screen
from ui.fonts import HEADING, draw_text, text_width
from ui.frames import panel as draw_panel
from ui.glyphs import draw_glyph, glyph
from ui.notifications import wrap_text
from ui.palette import (
    C_BORDER, C_BORDER_LIT, C_GOLD, C_GREEN, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM, SHADOW,
)
from ui.renderer import CITY_LABEL_Y
from ui.rule_values import tutorial_values
from ui import tutorial_save
from ui.terrain import PIXELS_PER_CELL
from ui.tutorial_targets import Targets
from ui.ui_utils import compute_tile_size
from world.unit import UnitType

PRAISE_TIME = 2.0  # secondes pendant lesquelles une étape réussie reste affichée

_WIDTH = 336
_PAD = 14
_LINE_H = 18
_LOWER = 50  # une tuile montrée est un peu au-dessus du centre, pour laisser place à la carte
_SCAN = 24  # pas de recherche d'une place libre hors des coins
_MARGIN = 10  # écart de la carte avec les bords et avec ce qu'elle ne doit pas cacher
_BUTTON_H = 26
_BIG_BUTTON_H = 32
_BOX = 11  # case à cocher d'un objectif
# Étapes dont le geste attendu demande une confirmation, à encadrer elle aussi
_CONFIRMED = ("assaut", "guerre", "phalange", "demobiliser")
_NEXT_KEYS = (pygame.K_RETURN, pygame.K_KP_ENTER)
_LEAVE = "Quitter le tutoriel"  # à ne pas confondre avec « Quitter le jeu » du menu pause
_LEAVE_TITLE = "Quitter le tutoriel ?"
_LEAVE_TEXT = (
    "Vous pouvez garder cette partie, sans guide mais avec des voisins bien réveillés, ou revenir "
    "à l'accueil. Le tutoriel vous y attendra."
)


@lru_cache(maxsize=64)
def _wrapped(text: str, width: int) -> tuple:
    # Guillemets et signes doubles restent avec leur mot : l'espace y devient un « _ » provisoire
    glued = re.sub(r"« | (?=[»:;!?%])", lambda space: space[0].replace(" ", "_"), text)
    return tuple(line.replace("_", " ") for line in wrap_text(glued, width, text_width))


class TutorialGuide:
    """Affiche le tutoriel en cours, et y réagit."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.tutorial = None
        self.home_requested = False  # le joueur veut revenir à l'accueil, lu par la boucle de jeu
        self.menu_requested = False  # et y retrouver le menu des chapitres
        self.targets = Targets(ui_manager)
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.next_button = Button(0, 0, 0, _BIG_BUTTON_H, "", primary=True)
        self.home_button = Button(0, 0, 0, _BUTTON_H, "Écran d'accueil")
        self.skip_button = Button(0, 0, 0, _BUTTON_H, "Passer l'étape")
        self.leave_button = Button(0, 0, 0, _BUTTON_H, _LEAVE)
        self._reset()

    def _reset(self) -> None:
        self.leaving = False  # demande s'il faut quitter
        self.compact = False  # réduit à une ligne de la barre de statut
        self._pointer = Pointer()
        self._values = {}
        self._seen = None  # ce que faisait le joueur à la dernière lecture
        self._gifts = 0  # dernières mises en place vues de la régie
        self._events = 0  # entrées et actions reçues : elles ont pu tout changer
        self._timer = 0.0  # temps restant à féliciter le joueur
        self._shown_tiles = None
        self._open_panel = None  # nom du grand panneau ouvert
        self._corner = None  # place actuelle de la carte
        self._pulse = 0.0
        self._ui.renderer.guide_tiles = frozenset()
        self.targets.reset()
        self._recorded = None  # dernière étape mémorisée

    # ---------- Vie du tutoriel ----------

    @property
    def active(self) -> bool:
        return self.tutorial is not None

    def start(self, chapter_id: str = chapters.BASICS.id, step: int = 0) -> None:
        """Guide la partie affichée, qui doit venir de la fonction `create` du chapitre."""
        self._reset()
        self.menu_requested = False
        self.tutorial = Tutorial(self._ui.game_engine, chapters.get(chapter_id), step)
        self._read()

    @property
    def chapter_id(self) -> str:
        return self.tutorial.chapter.id

    def note(self, fact: str) -> None:
        """Retient un geste que seule l'interface connaît, voir goals.FACTS."""
        if self.active:
            self.tutorial.note(fact)
            self._events += 1

    def stop(self) -> None:
        """Oublie le tutoriel : une autre partie commence, ou celle-ci continue sans guide."""
        if self.active:
            self.tutorial = None
            self._reset()

    def play_on(self) -> None:
        """Rend la partie ordinaire et la laisse au joueur."""
        engine = self._ui.game_engine
        self.stop()
        wake_up(engine)
        self._ui.notifications.push("Le tutoriel est fini : vos voisins se réveillent", "info")

    def pop_home(self) -> bool:
        """Vrai une seule fois quand le joueur a demandé l'écran d'accueil."""
        asked, self.home_requested = self.home_requested, False
        return asked

    def refuse(self, what: str) -> None:
        """Explique qu'une commande ne sert pas pendant le tutoriel."""
        self._ui.audio.play("refuse")
        self._ui.notifications.push(what, "info")

    # ---------- Ce que fait le joueur ----------

    def observe(self, action) -> None:
        """Reçoit les actions annoncées par le moteur."""
        if self.active:
            self.tutorial.observe(action)
            self._events += 1

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si elle est consommée et ne doit pas atteindre le jeu."""
        if not self.active:
            return False
        if event.type == pygame.KEYDOWN:
            self._events += 1
            # Sans la carte, Entrée ne doit pas passer une leçon que l'on n'a pas vue
            if event.key in _NEXT_KEYS and self._next_label() and (
                not self.compact or self.tutorial.is_done
            ):
                self._next()
                return True
            if event.key == pygame.K_ESCAPE and self.leaving:
                self.leaving = False
                return True
            return False
        if event.type not in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            return False
        self._events += 1
        if not self.contains(event.pos):
            return False
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._click(event.pos)
        return True

    def watch_event(self) -> None:
        """Signale une entrée reçue ailleurs, qui a pu changer la partie : elle sera relue."""
        self._events += 1

    def _click(self, pos) -> None:
        if self._next_label() and self.next_button.is_clicked(pos):
            self._next()
        elif self._choosing and self.home_button.is_clicked(pos):
            self.home_requested = True
            self.menu_requested = not self.leaving
        elif self.leaving and self.leave_button.is_clicked(pos):
            self.leaving = False
        elif not self._choosing and self.skip_button.is_clicked(pos):
            self._ui.audio.play("click")
            self._advance()
        elif not self._choosing and self.leave_button.is_clicked(pos):
            self._ui.audio.play("click")
            self.leaving = True

    @property
    def _choosing(self) -> bool:
        """La carte propose de continuer la partie ou de revenir à l'accueil."""
        return self.leaving or self.tutorial.is_last

    def _next_label(self) -> str:
        """Texte du grand bouton, vide si l'étape attend une action."""
        if self._choosing:
            return "Continuer la partie (Entrée)"
        if self.tutorial.is_done:
            return "Suite (Entrée)"
        return "" if self.tutorial.step.goals else "Compris (Entrée)"

    def _next(self) -> None:
        self._ui.audio.play("click")
        if self._choosing:
            self.play_on()
        else:
            self._advance()

    def _advance(self) -> None:
        self._timer = 0.0
        self.tutorial.advance()
        self._read()

    # ---------- Suivi de la partie ----------

    def update(self, mouse_pos, dt: float) -> None:
        """Relit la partie si elle a pu changer, puis place la carte. À appeler à chaque image."""
        if not self.active:
            return
        self._pulse += dt
        ui, camera = self._ui, self._ui.camera
        if camera.is_moving:
            self.tutorial.note("panned")
        if self._seen is not None and camera.zoom != self._seen[0]:
            self.tutorial.note("zoomed")
        if ui.selected_unit is not None and ui.selected_unit.owner == PLAYER:
            self.tutorial.note("selected")
        self.tutorial.stage.chosen = list(ui.marches.selector.chosen)
        if len(ui.marches.selector.group) >= 2:
            self.tutorial.note("grouped")
        panels = {
            "inventory": ui.inventory_panel, "diplomacy": ui.diplomacy.panel,
            "victory": ui.victory_panel, "help": ui.help_panel, "research": ui.research_panel,
            "characters": ui.characters.panel, "city": ui.city_panel,
        }
        if ui.characters.panel.visible:
            self.tutorial.note("characters")
        self._open_panel = next((name for name, panel in panels.items() if panel.visible), None)
        if self._open_panel not in (None, "research"):
            self.tutorial.note(self._open_panel)
        seen = (camera.zoom, camera.is_moving, id(ui.selected_unit), self._open_panel,
                ui.game_engine.state.turn, self._events, ui.diplomacy.dialog.visible,
                tuple(unit.id for unit in self.tutorial.stage.chosen))
        if seen != self._seen:
            self._seen = seen
            self._read()
        if self._timer > 0:
            self._timer -= dt
            if self._timer <= 0 and not self.leaving:
                self._advance()
        self._layout()
        for button in self._buttons():
            button.update(mouse_pos, dt)

    def _read(self) -> None:
        """Relit les objectifs, ce qu'il faut montrer et les mots du texte."""
        tutorial, was_done = self.tutorial, self.tutorial.is_done
        step = tutorial.step
        tutorial.refresh()
        if tutorial.is_done and not was_done and tutorial.step is step:
            self._timer = PRAISE_TIME
            self._ui.audio.play("notify")
        if tutorial.stage.gifts != self._gifts:  # la mise en place a changé la partie
            self._gifts = tutorial.stage.gifts
            self._ui.diplomacy.panel.invalidate()
            self._ui.characters.panel.invalidate()
        state = self._ui.game_engine.state
        values = {**tutorial_values(state), **tutorial.stage.words}
        if tutorial.is_done and tutorial.step is step:
            values["building"] = self._values.get("building", values["building"])  # déjà bâti
        self._values = values
        if (tutorial.index, tutorial.is_last) != self._recorded:
            self._recorded = tutorial.index, tutorial.is_last
            tutorial_save.record(tutorial.chapter.id, tutorial.index, tutorial.is_last)
        self._pointer = tutorial.pointer(self._ui.selected_unit)
        self._ui.renderer.guide_tiles = frozenset(self._pointer.tiles)
        shown = tutorial.step.id, self._pointer.tiles
        if shown != self._shown_tiles:
            self._shown_tiles = shown
            self._show_target()

    def _show_target(self) -> None:
        """Recentre la vue si la tuile désignée est au bord, sous une annonce ou hors de vue."""
        if not self._pointer.tiles:
            return
        ui, tile_id = self._ui, self._pointer.tiles[0]
        clear = pygame.Rect(gc.SIDEBAR_WIDTH + 40, 110, ui.screen_width - gc.SIDEBAR_WIDTH - 260,
                            ui.screen_height - gc.STATUS_H - 150)
        if clear.collidepoint(self._tile_center(tile_id)):
            return
        size = compute_tile_size(ui.screen_width, ui.screen_height, ui.game_engine.state.map)
        x, y = ui.game_engine.state.map.tiles[tile_id].center
        camera = ui.camera
        camera.center_on(x * size, y * size + _LOWER / camera.zoom, ui.screen_width,
                         ui.screen_height, camera.zoom)

    # ---------- Contenu ----------

    def _text(self) -> str:
        """Leçon de l'étape, ou ce qui convient à l'instant."""
        tutorial, step = self.tutorial, self.tutorial.step
        if self.leaving:
            return _LEAVE_TEXT
        if self._timer > 0:
            text = step.praise
        elif self._in_step_panel() and step.panel_text:
            text = step.panel_text
        else:
            text = step.text
        return text.format_map(self._values)

    def _in_step_panel(self) -> bool:
        """Un panneau est ouvert, et c'est un de ceux où l'étape se passe."""
        return self._open_panel is not None and self._open_panel in (self.tutorial.step.panel or "").split()

    def _hint(self) -> str:
        if self.leaving or self._timer > 0:
            return ""
        if self.tutorial.done_before:
            return "Déjà fait !"
        return HINTS.get(self._pointer.hint, "")

    def strip(self) -> str:
        """Ligne à écrire dans la barre de statut quand la carte n'a pas de place, sinon vide."""
        if not self.active or not self.compact:
            return ""
        step, panel = self.tutorial.step, self._open_panel
        if self._timer > 0:
            text = step.praise
        elif panel and (not self._in_step_panel() or self.tutorial.is_done or not step.panel_text):
            text = CLOSE_PANEL
        elif panel:
            text = step.panel_text
        else:
            text = next((label for label, done in self.tutorial.goals if not done), step.title)
        return text.format_map(self._values)

    # ---------- Mise en page ----------

    def _buttons(self) -> list:
        if self.leaving:
            return [self.next_button, self.home_button, self.leave_button]
        if self.tutorial.is_last:
            return [self.next_button, self.home_button]
        main = [self.next_button] if self._next_label() else []
        return [*main, self.skip_button, self.leave_button]

    def contains(self, pos) -> bool:
        """La carte est affichée et recouvre ce point."""
        return self.active and not self.compact and self.rect.collidepoint(pos)

    def covers(self, rect) -> bool:
        """La carte est affichée et passe sur cette emprise."""
        return self.active and not self.compact and self.rect.colliderect(rect)

    def _rows(self) -> tuple:
        """Lignes du texte, objectifs sous forme [(lignes, rempli)], et lignes du conseil."""
        width = _WIDTH - 2 * _PAD
        goals = [] if self.leaving else [
            (_wrapped(label.format_map(self._values), width - _BOX - 8), done)
            for label, done in self.tutorial.goals
        ]
        return _wrapped(self._text(), width), goals, _wrapped(self._hint(), width - 18)

    def _layout(self) -> None:
        """Choisit une place libre, en gardant l'actuelle tant qu'elle convient."""
        text, goals, hint = self._rows()
        lines = len(text) + len(hint) + sum(len(rows) for rows, _ in goals)
        height = 42 + lines * _LINE_H + 4 * (len(goals) + bool(hint)) + _BUTTON_H + 2 * _PAD - 4
        if self._next_label():
            height += _BIG_BUTTON_H + 6
        area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, self._ui.screen_width - gc.SIDEBAR_WIDTH,
                           self._ui.screen_height - gc.STATUS_H).inflate(-2 * _MARGIN, -2 * _MARGIN)
        obstacles = self._obstacles()
        places = self._places(area, height)
        places.sort(key=lambda place: place[0] != self._corner)

        free = [(corner, rect) for corner, rect in places
                if area.contains(rect) and rect.collidelist(obstacles) == -1]
        self.compact = not free
        if self.compact:
            return
        # À défaut d'une place qui la laisse voir, la leçon passe avant la minicarte
        minimap = self._ui.minimap.rect
        self._corner, self.rect = next(
            (place for place in free if not place[1].colliderect(minimap)), free[0]
        )
        self._place_buttons()

    def _places(self, area, height: int) -> list:
        """Emplacements possibles, du meilleur au moins bon : [(nom, rect)]."""
        card = pygame.Rect(0, 0, _WIDTH, height)
        result = []
        for corner, anchor in (("bottomleft", area.bottomleft), ("topleft", area.topleft),
                               ("midright", area.midright), ("midbottom", area.midbottom)):
            rect = card.copy()
            setattr(rect, corner, anchor)
            result.append((corner, rect))
        # Coins pris (panneau d'un groupe, petite fenêtre) : toute autre place libre, à défaut
        xs = range(area.left, area.right - _WIDTH + 1, _SCAN)
        ys = range(area.top, area.bottom - height + 1, _SCAN)
        spots = sorted(((x, y) for x in xs for y in ys),
                       key=lambda spot: (area.bottom - height - spot[1]) + (spot[0] - area.left))
        result.extend((spot, pygame.Rect(spot, card.size)) for spot in spots)
        return result

    def _obstacles(self) -> list:
        """Ce que la carte ne doit pas cacher : commandes, panneaux, menu et cibles."""
        ui = self._ui
        if ui.diplomacy.dialog.visible:  # placée avant d'être dessinée
            ui.diplomacy.dialog.layout((ui.screen_width, ui.screen_height))
        rects = [
            ui.next_turn_button.rect, ui.quit_button.rect, ui.help_button.rect,
            ui.sound_rect, ui.diplomacy_button.rect, ui.victory_button.rect, ui._turn_indicator_rect(),
            ui.character_button.rect, self.button_rect(),
        ]
        if ui._troubled_city() is not None:
            rects.append(ui.unrest_button.rect)
        rects += [p.rect for p in ui.big_panels() if p.visible]
        menu = ui.menu_rect()
        if menu is not None:
            rects.append(menu)
        if ui.marches.rect.width:
            rects.append(ui.marches.rect)
        rects += [self._tile_box(tile_id) for tile_id in self._pointer.tiles]
        return [rect.inflate(8, 8) for rect in rects if rect is not None]

    def _tile_center(self, tile_id: int) -> tuple:
        ui, game_map = self._ui, self._ui.game_engine.state.map
        size = compute_tile_size(ui.screen_width, ui.screen_height, game_map)
        x, y = game_map.tiles[tile_id].center
        camera = ui.camera
        return world_to_screen(x * size, y * size, camera.x, camera.y, camera.zoom)

    def _tile_box(self, tile_id: int) -> pygame.Rect:
        """Emprise à l'écran d'une tuile désignée, avec sa flèche."""
        x, y = self._tile_center(tile_id)
        above = self._arrow_height(tile_id) + 18
        return pygame.Rect(x - 26, y - above, 52, above + 26)

    def _arrow_height(self, tile_id: int) -> int:
        """Hauteur de la flèche au-dessus du centre d'une tuile, sans cacher le nom d'une ville."""
        state = self._ui.game_engine.state
        size = compute_tile_size(self._ui.screen_width, self._ui.screen_height, state.map)
        scale = size * self._ui.camera.zoom / PIXELS_PER_CELL
        if any(city.center_tile_id == tile_id for city in state.cities):
            return int(CITY_LABEL_Y * scale) + 34
        return max(34, min(int(13 * scale), 90))

    def _place_buttons(self) -> None:
        x, width = self.rect.x + _PAD, self.rect.width - 2 * _PAD
        y = self.rect.bottom - _PAD - _BUTTON_H + 2
        small = [b for b in self._buttons() if b is not self.next_button]
        share = (width - 6 * (len(small) - 1)) // len(small)
        for i, button in enumerate(small):
            button.set_size(share, _BUTTON_H)
            button.set_position(x + i * (share + 6), y)
        self.leave_button.set_text("Retour au tutoriel" if self.leaving else _LEAVE)
        self.home_button.set_text("Écran d'accueil" if self.leaving else "Autres chapitres")
        self.next_button.set_text(self._next_label())
        self.next_button.set_size(width, _BIG_BUTTON_H)
        self.next_button.set_position(x, y - _BIG_BUTTON_H - 6)

    def message_bounds(self, bounds) -> tuple:
        """Zone des annonces (gauche, haut, droite, bas), à côté ou sous la carte."""
        left, top, right, bottom = bounds
        if not self.active or self.compact or self.rect.top > top + 60 or self.rect.left > right:
            return bounds
        if right - self.rect.right - 8 >= 260:
            return self.rect.right + 8, top, right, bottom
        return left, self.rect.bottom + 6, right, bottom

    # ---------- Dessin ----------

    def draw_map(self, screen) -> None:
        """Flèches au-dessus des tuiles désignées, ou au bord vers celles qui sont hors de vue."""
        if not self.active or self._open_panel or self._ui.menu_rect() is not None \
                or self._ui.diplomacy.dialog.visible:
            return
        area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, self._ui.screen_width - gc.SIDEBAR_WIDTH,
                           self._ui.screen_height - gc.STATUS_H)
        for tile_id in self._pointer.tiles:
            x, y = self._tile_center(tile_id)
            if area.collidepoint(x, y):
                above = self._arrow_height(tile_id)
                self._arrow(screen, "down", (x, y - above if y > above + 26 else y + 30), (0, -1))
                continue
            inner = area.inflate(-60, -60)
            edge = max(inner.left, min(x, inner.right)), max(inner.top, min(y, inner.bottom))
            if x < area.left or x >= area.right:
                name, move = ("left", (-1, 0)) if x < area.left else ("right", (1, 0))
            else:
                name, move = ("up", (0, -1)) if y < area.top else ("down", (0, 1))
            self._arrow(screen, name, edge, move)
            break  # une seule flèche suffit à dire de quel côté regarder

    def _wave(self) -> float:
        """Balancement des flèches, de 0 à 1 ; immobile quand les animations sont coupées."""
        if not self._ui.renderer.animator.enabled:
            return 0.0
        return (1 + math.sin(self._pulse * 5)) / 2

    def _arrow(self, screen, name: str, center, move) -> None:
        shift = 6 * self._wave()
        center = center[0] + round(move[0] * shift), center[1] + round(move[1] * shift)
        dark = glyph(name, SHADOW, 4)
        for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2), (0, 4)):
            screen.blit(dark, dark.get_rect(center=(center[0] + dx, center[1] + dy)))
        draw_glyph(screen, name, C_GOLD, 4, center=center)

    def button_rect(self):
        """Bouton de l'interface à encadrer, ou None s'il n'y en a pas ou s'il est caché."""
        ui, step = self._ui, self.tutorial.step
        if self.tutorial.is_done or self.leaving:
            return None
        if ui.diplomacy.dialog.visible:
            wanted = step.id in _CONFIRMED and ui.diplomacy.dialog.confirm_button.rect.width
            return ui.diplomacy.dialog.confirm_button.rect if wanted else None
        if ui.menu_rect() is not None:
            return ui.menu_entry_rect(self._is_wanted_entry)
        if self._open_panel:
            return self.targets.find(self.tutorial) if self._in_step_panel() else None
        if (rect := self.targets.find(self.tutorial)) is not None:
            return rect  # un bouton du panneau de sélection
        rect = {
            "end_turn": ui.next_turn_button.rect, "inventory": ui.inventory_button.rect,
            "research": ui.research_button.rect, "diplomacy": ui.diplomacy_button.rect,
            "help": ui.help_button.rect, "characters": ui.character_button.rect,
            "victory": ui.victory_button.rect,
            "unrest": ui.unrest_button.rect,
            "minimap": ui.minimap.rect if ui.renderer.show_minimap and ui.minimap.rect.width else None,
        }.get(self._pointer.button)
        return None if rect is None or ui.is_covered(rect) else rect

    def _is_wanted_entry(self, action: str, payload) -> bool:
        """Entrée du menu contextuel que demande l'étape."""
        menu = self.tutorial.step.menu
        if menu == "build":
            return action == "build" and payload == self._values["building"]
        if menu == "road":
            return action == "build" and payload == "Route"
        if menu == "recruit":
            return action == "buy_unit" and payload is UnitType.SOLDIER
        return action == menu

    def draw(self, screen) -> None:
        """Cadre du bouton désigné, puis carte de l'étape."""
        if not self.active:
            return
        self._layout()  # les panneaux viennent d'être dessinés : leur emprise a pu changer
        rect = self.button_rect()
        if rect is not None:
            self._draw_frame(screen, rect)
        if not self.compact:
            self._draw_card(screen)

    def draw_menu_frame(self, screen) -> None:
        """Encadre de nouveau l'entrée désignée, le menu contextuel se dessinant après la carte."""
        rect = self.button_rect() if self.active and self._ui.menu_rect() is not None else None
        if rect is not None:
            self._draw_frame(screen, rect)

    def _draw_frame(self, screen, rect) -> None:
        """Cadre doré qui bat autour d'un bouton, et flèche à côté s'il est isolé."""
        grow = 4 + 2 * round(2 * self._wave())
        pygame.draw.rect(screen, SHADOW, rect.inflate(grow + 4, grow + 4), 5)
        pygame.draw.rect(screen, C_GOLD, rect.inflate(grow + 2, grow + 2), 3)
        if self._open_panel not in (None, "research") or self._ui.menu_rect() is not None \
                or self._ui.diplomacy.dialog.visible:
            return  # la flèche y cacherait d'autres commandes
        if rect.left > self._ui.screen_width // 2:
            self._arrow(screen, "right", (rect.left - 26, rect.centery), (-1, 0))
        elif rect.right + 40 < self._ui.screen_width:
            self._arrow(screen, "left", (rect.right + 26, rect.centery), (1, 0))

    def _draw_card(self, screen) -> None:
        rect, tutorial = self.rect, self.tutorial
        text, goals, hint = self._rows()
        draw_panel(screen, rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)
        x, right, y = rect.x + _PAD, rect.right - _PAD, rect.y + 24
        number = f"{tutorial.index + 1}/{len(tutorial.steps)}"
        left = draw_text(screen, number, C_TEXT_DIM, midright=(right, y)).left
        title = _LEAVE_TITLE if self.leaving else tutorial.step.title
        draw_text(screen, title, C_GOLD, HEADING, left - x - 8, midleft=(x, y))
        pygame.draw.line(screen, C_BORDER, (x, y + 15), (right, y + 15))
        done = round((right - x) * (tutorial.index + 1) / len(tutorial.steps))
        pygame.draw.line(screen, C_GOLD, (x, y + 15), (x + done, y + 15), 2)

        y += 28
        praising = self._timer > 0 and not self.leaving
        for line in text:
            draw_text(screen, line, C_GREEN if praising else C_TEXT, midleft=(x, y))
            y += _LINE_H
        for rows, reached in goals:
            y += 4
            box = pygame.Rect(x, y - _BOX // 2 - 1, _BOX, _BOX)
            pygame.draw.rect(screen, SHADOW, box)
            pygame.draw.rect(screen, C_GREEN if reached else C_GOLD, box, 1)
            if reached:
                draw_glyph(screen, "check", C_GREEN, center=(box.centerx + 1, box.centery - 1))
            for line in rows:
                draw_text(screen, line, C_GREEN if reached else C_TEXT_BRIGHT,
                          midleft=(x + _BOX + 8, y))
                y += _LINE_H
        if hint:
            y += 4
            draw_glyph(screen, "info", C_GOLD, midleft=(x, y))
            for line in hint:
                draw_text(screen, line, C_GOLD, midleft=(x + 18, y))
                y += _LINE_H
        for button in self._buttons():
            button.draw(screen)
