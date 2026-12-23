"""
Menu pause : reprendre, sauvegarder, charger, paramètres, aide, accueil, quitter.

Tant qu'il est actif, il reçoit toutes les entrées et la partie est figée : la boucle de jeu
n'avance plus rien et redessine une image gardée. Entre deux joueurs humains, cette image est
l'écran de passage : rien de la partie ne se voit derrière le menu.

Dans la boucle principale :
    if pause.handle_event(event):
        continue  # l'événement est consommé
    ...
    request = pause.pop_request()  # NEW, HOME, QUIT, ou la sauvegarde (Save) à charger
"""

import pygame

from config import GameConfig as gc
from core.saves import Save
from ui.button import Button
from ui.confirm_dialog import ConfirmDialog
from ui.fonts import HEADING, TITLE, draw_text
from ui.frames import panel as draw_panel
from ui.help_panel import HelpPanel
from ui.palette import C_GOLD, C_TEXT, C_TEXT_DIM
from ui.save_panel import LOAD, SAVE, SavePanel

NEW, HOME, QUIT = "new", "home", "quit"
_RESUME, _SAVE, _LOAD, _SETTINGS, _HELP = "resume", "save", "load", "settings", "help"
_ENTRIES = (
    (_RESUME, "Reprendre (Échap)"),
    (_SAVE, "Sauvegarder"),
    (_LOAD, "Charger"),
    (_SETTINGS, "Paramètres"),
    (_HELP, "Aide"),
    (HOME, "Retour à l'accueil"),
    (QUIT, "Quitter le jeu"),
)
_BUTTON_SIZE = (260, 38)
_PITCH = 44
_SIZE = (360, 82 + len(_ENTRIES) * _PITCH + 42)
_VEIL = (16, 9, 8, 175)
_ENTER = (pygame.K_RETURN, pygame.K_KP_ENTER)
NO_TUTORIAL_SAVE = "Le tutoriel ne se sauvegarde pas"


class PauseMenu:
    """Menu, ses panneaux, et les demandes qu'il transmet à la boucle de jeu."""

    def __init__(self, ui_manager, session, settings):
        self._ui, self._session = ui_manager, session
        self.visible = False
        self.settings = settings
        self.saves = SavePanel(session.folder)
        self.help = HelpPanel()
        self.dialog = ConfirmDialog()
        self.rect = pygame.Rect((0, 0), _SIZE)
        self.buttons = {
            name: Button(0, 0, *_BUTTON_SIZE, text, HEADING, primary=name == _RESUME)
            for name, text in _ENTRIES
        }
        self._selected = 0  # bouton choisi au clavier
        self.message = ""  # ce que la dernière commande a donné
        self._request = None
        self._picture = None  # image figée de la partie

    @property
    def active(self) -> bool:
        """La partie est figée, par le menu ou par une demande de confirmation."""
        return self.visible or self.dialog.visible

    def open(self) -> None:
        """Fige la partie et montre le menu."""
        self._ui.map_mouse.cancel()  # le bouton de la souris sera relâché dans le menu
        self.visible, self._selected, self.message = True, 0, ""
        self._picture = None
        self.buttons[_SAVE].muted = self._ui.tutorial.active
        self._ui.audio.play("click")

    def close(self) -> None:
        """Rend la main à la partie."""
        self.visible = False
        for panel in (self.saves, self.settings, self.help, self.dialog):
            panel.close()

    # ---------- Commandes ----------

    def pop_request(self):
        """Ce que la boucle de jeu doit faire, une seule fois : NEW, HOME, QUIT, Save ou None."""
        request, self._request = self._request, None
        return request

    def ask(self, request) -> None:
        """Demande à quitter la partie affichée, avec confirmation si l'on y perd quelque chose."""
        ui = self._ui
        turns = None if ui.game_engine.game_over_pending else self._session.lost_turns()
        if turns is None:
            self._grant(request)
            return
        if ui.tutorial.active:
            lost = f"{NO_TUTORIAL_SAVE} : il reprendra au début."
        elif turns > 0:
            count = "Le tour joué" if turns == 1 else f"Les {turns} tours joués"
            lost = f"{count} depuis la dernière sauvegarde {'sera perdu' if turns == 1 else 'seront perdus'}."
        else:
            lost = "Ce que vous avez joué pendant ce tour n'est pas sauvegardé et sera perdu."
        title, label = {
            NEW: ("Commencer une nouvelle partie ?", "Nouvelle partie"),
            HOME: ("Revenir à l'accueil ?", "Accueil"),
            QUIT: ("Quitter le jeu ?", "Quitter"),
        }.get(request, ("Charger cette sauvegarde ?", "Charger"))
        ui.map_mouse.cancel()
        self._picture = None if not self.visible else self._picture
        self.dialog.ask(title, [(lost, C_TEXT)], label, lambda: self._grant(request), icon="danger")

    def restart(self) -> None:
        """Recommence sans rien demander (tutoriel)."""
        self._grant(NEW)

    def _grant(self, request) -> None:
        self._request = request

    def load_failed(self, save: Save, reason: str) -> None:
        """La boucle de jeu n'a pas pu charger cette sauvegarde : la partie continue."""
        text = f"« {save.name} » est illisible : {reason}."
        if self.saves.visible:
            self.saves.refresh(text)
        else:
            self._say(text, "danger")

    def _say(self, text: str, level: str) -> None:
        """Répond dans le menu s'il est ouvert, sinon sur la partie."""
        if level == "danger":
            self._ui.audio.play("refuse")
        if self.visible:
            self.message = text
        else:
            self._ui.notifications.push(text, level)

    def quick_save(self) -> None:
        """F5 : remplace la sauvegarde rapide."""
        if self._ui.tutorial.active:
            # Une sauvegarde ne retient pas les étapes, et l'ancienne vaut mieux
            self._say(NO_TUTORIAL_SAVE, "danger")
            return
        try:
            self._session.save_quick()
        except OSError as error:
            self._say(_failure(error), "danger")
        else:
            self._say("Sauvegarde rapide faite, F9 la recharge", "success")

    def quick_load(self) -> None:
        """F9 : charge la sauvegarde rapide."""
        save = self._session.folder.quick()
        if save is None:
            self._say("Aucune sauvegarde rapide à charger", "danger")
        elif save.error:
            self.load_failed(save, save.error)
        else:
            self.ask(save)

    def autosave(self) -> None:
        """Sauvegarde si un tour vient de finir. À appeler à chaque image, ne coûte rien sinon."""
        try:
            self._session.follow(savable=not self._ui.tutorial.active)
        except OSError as error:
            self._say(f"Sauvegarde automatique : {_failure(error)}", "danger")

    def save_on_exit(self) -> None:
        """La fenêtre se ferme : garde ce qui serait perdu, si la sauvegarde automatique est active."""
        self._ui.marches.settle()  # un ordre tout juste donné fait partie de la partie
        try:
            self._session.save_on_exit(savable=not self._ui.tutorial.active)
        except OSError as error:
            print(f" --- {_failure(error)} --- ")

    def _proposed_name(self) -> str:
        state = self._ui.game_engine.state
        return f"{state.get_kingdom(state.current_player).name}, tour {state.turn}"

    def _save(self, name: str) -> None:
        try:
            self._session.save(name)
        except OSError as error:
            self.saves.refresh(_failure(error))
        else:
            self.saves.close()
            self.message = f"Partie sauvegardée : {name}"

    def _run(self, name: str) -> None:
        """Exécute une commande du menu."""
        self.message = ""
        if name == _SAVE and self._ui.tutorial.active:
            self._say(NO_TUTORIAL_SAVE, "danger")
            return
        self._ui.audio.play("click")
        if name == _RESUME:
            self.close()
        elif name == _SAVE:
            self.saves.open(SAVE, self._save, self._proposed_name())
        elif name == _LOAD:
            self.saves.open(LOAD, self.ask)
        elif name == _SETTINGS:
            self.settings.open()
        elif name == _HELP:
            self.help.toggle(self._ui.game_engine.state)
        else:
            self.ask(name)

    # ---------- Entrées ----------

    def handle_event(self, event) -> bool:
        """Traite une entrée. True si le menu est actif : rien ne doit atteindre la partie."""
        if not self.active:
            return False
        if self.dialog.handle_event(event) or self.dialog.visible:
            return True
        if not self.saves.typing and self._shortcut(event):
            return True
        if any(panel.handle_event(event) for panel in (self.saves, self.settings)):
            return True
        if self.help.visible:
            self._browse_help(event)
        elif event.type == pygame.KEYDOWN:
            self._press(event.key)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            for name, button in self.buttons.items():
                if button.is_clicked(event.pos):
                    self._run(name)
                    break
        return True

    def _shortcut(self, event) -> bool:
        """Raccourcis de la partie qui gardent leur sens dans le menu."""
        if event.type != pygame.KEYDOWN or self.settings.visible:
            return False
        if event.key == pygame.K_m:
            self._ui.audio.toggle_mute()
        elif event.key == pygame.K_F2 and not self.saves.visible:
            self.help.close()
            self.settings.open()
        elif event.key == pygame.K_F5 and not self.saves.visible:
            self.quick_save()
        elif event.key == pygame.K_F9 and not self.saves.visible:
            self.quick_load()
        else:
            return False
        return True

    def _press(self, key) -> None:
        if key == pygame.K_ESCAPE:
            self.close()
        elif key == pygame.K_h:
            self._run(_HELP)
        elif key in (pygame.K_UP, pygame.K_DOWN):
            step = 1 if key == pygame.K_DOWN else -1
            self._selected = (self._selected + step) % len(_ENTRIES)
        elif key in _ENTER:
            self._run(_ENTRIES[self._selected][0])

    def _browse_help(self, event) -> None:
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_h):
            self.help.close()
        elif event.type == pygame.MOUSEWHEEL:
            self.help.scroll(event.y)
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            if self.help.contains(event.pos):
                self.help.click(event.pos)
            else:
                self.help.close()

    # ---------- Dessin ----------

    def has_picture(self, size) -> bool:
        """L'image figée existe à cette taille ; sinon la boucle doit dessiner la partie."""
        return self._picture is not None and self._picture.get_size() == size

    def take_picture(self, screen) -> None:
        """Garde ce qui vient d'être dessiné comme fond, assombri."""
        self._picture = screen.copy()
        veil = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        veil.fill(_VEIL)
        self._picture.blit(veil, (0, 0))

    def layout(self, size) -> None:
        """Centre le menu dans une fenêtre de cette taille."""
        self.rect.center = size[0] // 2, size[1] // 2
        for i, button in enumerate(self.buttons.values()):
            button.set_position(self.rect.centerx - _BUTTON_SIZE[0] // 2, self.rect.y + 70 + i * _PITCH)

    def draw(self, screen, mouse_pos, dt=0.016) -> None:
        """Dessine l'image figée, puis le menu ou le panneau qu'il a ouvert."""
        screen.blit(self._picture, (0, 0))
        self.layout(screen.get_size())
        over = (-1, -1) if self.dialog.visible else mouse_pos
        if self.saves.visible:
            self.saves.draw(screen, over, dt)
        elif self.settings.visible:
            self.settings.draw(screen, over, dt)
        elif self.help.visible:
            self.help.set_bounds((0, 0, *screen.get_size()))
            self.help.draw(screen, over)
        elif self.visible:
            self._draw_menu(screen, over, dt)
        self.dialog.update(mouse_pos, dt)
        self.dialog.draw(screen)

    def _draw_menu(self, screen, mouse_pos, dt) -> None:
        rect = self.rect
        draw_panel(screen, rect)
        draw_text(screen, "Pause", C_GOLD, TITLE, center=(rect.centerx, rect.y + 36))
        for i, button in enumerate(self.buttons.values()):
            button.update(mouse_pos, dt)
            button.draw(screen)
            if i == self._selected:  # repère du clavier
                pygame.draw.rect(screen, C_GOLD, (button.rect.x - 14, button.rect.centery - 5, 5, 10))
        draw_text(screen, self.message or self._status(), C_GOLD if self.message else C_TEXT_DIM,
                  max_width=rect.width - 2 * 16, center=(rect.centerx, rect.bottom - 24))

    def _status(self) -> str:
        if self._ui.tutorial.active:
            return NO_TUTORIAL_SAVE
        state = self._ui.game_engine.state
        return f"{state.get_kingdom(state.current_player).name}, tour {state.turn}"


def _failure(error: OSError) -> str:
    return f"Écriture impossible : {error.strerror or error}"
