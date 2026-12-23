"""
Famine : les terres de chaque ville se ternissent et les épis piquent du nez. Une boule
d'herbes sèches passe de temps en temps. À la fin, le blé se redresse.
"""

import math

import pygame

from core.systems.events import FAMINE
from ui import event_art
from ui.animation_sprites import effect_image
from ui.event_brush import Painter, clamp

_INTRO, _OUTRO = 2.8, 1.8
_DULL = (184, 160, 136)  # multiplié : une terre roussie
_TINT, _TINT_LASTING = 1.0, 0.7
_ROLL_PERIOD = 7.0  # secondes entre deux passages de la boule d'herbes

_RIPE = {"y": (255, 222, 96), "o": (214, 150, 40), "g": (150, 170, 66), "k": (60, 40, 20)}
_DRY = {"y": (212, 184, 130), "o": (150, 118, 80), "b": (172, 142, 98), "k": (52, 36, 26)}
event_art.add("ear_ripe", _RIPE,
              "..k...k...k..",
              ".kyk.kyk.kyk.",
              ".koy.kok.yok.",
              ".kyk.kyk.kyk.",
              ".koy.kok.yok.",
              "..kgk.g.kgk..",
              "...kgkgkgk...",
              "....kgggk....",
              "....koook....",
              "....kgggk....",
              "...kgkgkgk...",
              "...kk.k.kk...")
event_art.add("ear_droop", _DRY,
              ".............",
              "...kk...kk...",
              "..kbbk.kbbk..",
              ".kbkkbkbkkbk.",
              "kyk..kbk..kyk",
              "yoyk.kbk.kyoy",
              "kyok.kbk.koyk",
              "yoy..kbk..yoy",
              ".k..koook..k.",
              "....kbbbk....",
              "...kbkbkbk...",
              "...kk.k.kk...")
event_art.add("tumbleweed", {"b": (168, 132, 84), "d": (112, 82, 50)},
              "...dbd...", ".bd.b.db.", ".d.bdb.d.", "db.d.b.bd", "b.bdbdb.b", "db.b.d.bd",
              ".d.dbd.d.", ".bd.d.db.", "...dbd...")

# Épis autour de la ville, en pixels de l'image du monde : (x, pied)
_EARS = ((-19, 9), (19, 1), (-9, 17), (14, 15), (-23, -2))


def _ears(brush, x, y, withered: float, alpha: float, count: int = len(_EARS), sway=True):
    """Épis mûrs (0) puis fanés (1)."""
    for i, (dx, dy) in enumerate(_EARS[:count]):
        dry = withered > 0.2 + i * 0.14
        lean = round(math.sin(brush.time * 1.3 + i * 1.7) * 0.7) if sway and dry else 0
        brush.art("ear_droop" if dry else "ear_ripe", x + dx + lean, y + dy, alpha, "midbottom")


def _tumbleweed(brush, x, y, run: float):
    """Traverse la ville de droite à gauche en rebondissant ; `run` va de 0 à 1."""
    if not 0 <= run < 1:
        return
    hop = abs(math.sin(run * math.pi * 5))
    # Quatre orientations suffisent à la faire rouler
    turn = int(run * 16) % 4
    image = pygame.transform.rotate(event_art.art("tumbleweed"), 90 * turn)
    brush.draw(image, f"tumbleweed{turn}", x + 32 - 64 * run,
               y + 18 - 4 * hop, min(1.0, run * 6, (1 - run) * 6), "midbottom")


def _intro_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    brush.shade(brush.visible, _DULL,
                _TINT_LASTING * clamp(t / 0.8) + (_TINT - _TINT_LASTING) * clamp((_INTRO - t)))
    _ears(brush, x, y, clamp((t - 0.6) / 1.2), clamp(t * 4), sway=False)


def _intro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _tumbleweed(brush, x, y, (t - 0.9) / 1.8)
    if 1.2 <= t < 2.4:
        brush.draw(effect_image("!GARGL", (232, 204, 156)), "gargl", x + math.sin(t * 28) * 0.7,
                   y + 24, clamp((t - 1.2) * 6) * clamp((2.4 - t) * 3))


def _loop_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    brush.shade(brush.visible, _DULL, _TINT_LASTING)
    _ears(brush, x, y, 1.0, 1.0, 3)


def _loop_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _tumbleweed(brush, x, y, (t % _ROLL_PERIOD) / 1.8)


def _outro_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    brush.shade(brush.visible, _DULL, _TINT_LASTING * clamp(1 - t / 0.8))
    fade = clamp((_OUTRO - t) * 2.5)
    _ears(brush, x, y, 1 - clamp((t - 0.2) / 0.7), fade, 3, sway=False)


def _outro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    if t >= 0.7:
        brush.draw(effect_image("!MIAM", (255, 224, 130)), "miam", x,
                   y + 20 + min(4.0, (t - 0.7) * 12), clamp((_OUTRO - t) * 2.5))


PAINTERS = {
    (FAMINE, "intro"): Painter(_INTRO, _intro_ground, _intro_sky),
    (FAMINE, "loop"): Painter(0.0, _loop_ground, _loop_sky),
    (FAMINE, "outro"): Painter(_OUTRO, _outro_ground, _outro_sky),
}
