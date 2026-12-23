"""Affichage à coordonnées logiques communes aux menus, à la carte et aux entrées.

Les polices et sprites en cache restent en pixels logiques. Seule l'image finale
est agrandie, au plus proche voisin pour conserver le contour du pixel art.
"""

import os
from pathlib import Path

import pygame

from config import GameConfig as gc


SCALES = (1, 1.5, 2, 3)
MIN_SIZE = (gc.SCREEN_WIDTH, gc.SCREEN_HEIGHT)


def auto_scale(height):
    """Utilise la hauteur annoncée par SDL, déjà logique sur certains bureaux."""
    if height >= 2880:
        return 3
    if height >= 1800:
        return 2
    if height >= 1350:
        return 1.5
    return 1


def logical_size(size, scale):
    """Réduire le facteur dans les petites fenêtres plutôt que couper les menus."""
    factor = min(scale, *(n / minimum for n, minimum in zip(size, MIN_SIZE)))
    return tuple(round(n / factor) for n in size)


def preference_path(name):
    """Fichier où le jeu mémorise un réglage d'affichage."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "imperium-novum" / name


def read_scale(path):
    try:
        value = float(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if value in SCALES else None


class Display:
    def __init__(self, window=None, path=None):
        self.path = path or preference_path("scale")
        self.desktop = pygame.display.get_desktop_sizes()[0]
        self.scale = read_scale(self.path) or auto_scale(self.desktop[1])
        self.window = window if window is not None else self._open(MIN_SIZE)
        self.screen = None
        self._requested = []
        self._refresh()

    def _open(self, size):
        target = tuple(min(max(current, round(minimum * self.scale)), available)
                       for current, minimum, available in zip(size, MIN_SIZE, self.desktop))
        return pygame.display.set_mode(target, pygame.RESIZABLE)

    def _refresh(self):
        actual = self.window.get_size()
        size = logical_size(actual, self.scale)
        if size == actual:
            self.screen = self.window
        elif self.screen is None or self.screen is self.window or self.screen.get_size() != size:
            self.screen = pygame.Surface(size).convert()

    @property
    def automatic(self):
        """L'échelle suit la hauteur du bureau, sans choix du joueur."""
        return read_scale(self.path) is None

    @property
    def factor(self):
        """Agrandissement réel, réduit dans une fenêtre trop petite pour l'échelle voulue."""
        return self.window.get_height() / self.screen.get_height()

    def request_scale(self, scale):
        """Change d'échelle à la prochaine image (None : automatique), car la surface change."""
        self._requested.append(scale)

    def _set_scale(self, scale):
        self.scale = scale or auto_scale(self.desktop[1])
        try:
            if scale is None:
                self.path.unlink(missing_ok=True)
            else:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(str(self.scale), encoding="utf-8")
        except OSError as error:
            print(f"Échelle appliquée sans sauvegarde : {error}")
        if any(n < minimum * self.scale for n, minimum in zip(self.window.get_size(), MIN_SIZE)):
            self.window = self._open(self.window.get_size())

    def position(self, pos):
        return tuple(v * logical // actual for v, logical, actual in
                     zip(pos, self.screen.get_size(), self.window.get_size()))

    def mouse(self):
        return self.position(pygame.mouse.get_pos())

    def events(self):
        """Pomper les événements avant de lire la taille, modifiée par SDL au redimensionnement."""
        pending = []
        while self._requested:
            self._set_scale(self._requested.pop(0))
        for event in pygame.event.get():
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_F7, pygame.K_F8):
                self._set_scale(None if event.key == pygame.K_F8 else
                                SCALES[(SCALES.index(self.scale) + 1) % len(SCALES)])
            else:
                pending.append(event)
        self._refresh()
        for event in pending:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                event.pos = self.position(event.pos)
        return pending

    def flip(self):
        if self.screen is not self.window:
            pygame.transform.scale(self.screen, self.window.get_size(), self.window)
        pygame.display.flip()
