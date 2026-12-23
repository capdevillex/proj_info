"""
Révolte : des pancartes, des torches et de la fumée autour de la ville, tant qu'elle dure.
Quand elle couve seulement, une fourche se lève et ça grommelle. Elle finit en drapeau blanc.
"""

import math

from core.systems.events import REVOLT, UNREST
from ui import event_art
from ui.animation_sprites import effect_image
from ui.event_brush import Painter, clamp, noise
from ui.event_fire import smoke

_INTRO, _OUTRO = 2.8, 1.8

_WOOD = {"b": (150, 104, 62), "k": (23, 23, 23)}
_PAPER = {"w": (246, 238, 214), "r": (208, 52, 44), **_WOOD}
event_art.add("sign_no", _PAPER,
              "kkkkkkkkkkkkkkkkk",
              "kwwwwwwwwwwwwwwwk",
              "kwrwwrwrrrwrwwrwk",
              "kwrrwrwrwrwrrwrwk",
              "kwrwrrwrwrwrwrrwk",
              "kwrwwrwrwrwrwwrwk",
              "kwrwwrwrrrwrwwrwk",
              "kwwwwwwwwwwwwwwwk",
              "kkkkkkkkkkkkkkkkk",
              ".......kbk.......",
              ".......kbk.......",
              ".......kbk.......",
              ".......kkk.......")
event_art.add("sign_angry", _PAPER,
              "kkkkkkkkkkk", "kwwwwrwwwwk", "kwwwwrwwwwk", "kwwwwrwwwwk", "kwwwwwwwwwk",
              "kwwwwrwwwwk", "kkkkkkkkkkk", "....kbk....", "....kbk....", "....kbk....",
              "....kkk....")
_TORCH = {"r": (226, 82, 40), "o": (248, 146, 40), "y": (255, 220, 100), **_WOOD}
event_art.add("torch1", _TORCH,
              "..r..", ".ror.", "royor", "royyr", ".roo.", ".kkk.", ".kbk.", ".kbk.", ".kbk.",
              ".kbk.", ".kkk.")
event_art.add("torch2", _TORCH,
              "...r.", ".r.o.", ".ooor", "royor", ".ryr.", ".kkk.", ".kbk.", ".kbk.", ".kbk.",
              ".kbk.", ".kkk.")
_IRON = {"g": (190, 196, 210), **_WOOD}
event_art.add("fork", _IRON,
              "k.k.k", "kgkgk", "kgkgk", "kgggk", ".kkk.", ".kbk.", ".kbk.", ".kbk.",
              ".kbk.", ".kbk.", ".kbk.", ".kkk.")
_BUBBLE = {"w": (255, 252, 240), "r": (208, 52, 44), "k": (23, 23, 23)}
event_art.add("bubble", _BUBBLE,
              ".kkkkkkk.", "kwwwrwwwk", "kwwwrwwwk", "kwwwrwwwk", "kwwwwwwwk", "kwwwrwwwk",
              ".kkkkkkk.", "..kwk....", "..kk.....")
event_art.add("white_flag", _PAPER,
              "kkkkkkkkkkkk.",
              "kbwwwwwwwwwwk",
              "kbwwwwwwwwwwk",
              "kbwwwwwwwwwwk",
              "kbwwwwwwwwwwk",
              "kbwwwwwwwwwwk",
              "kbwwwwwwwwwwk",
              "kbkkkkkkkkkk.",
              "kbk..........",
              "kbk..........",
              "kbk..........",
              "kbk..........",
              "kbk..........",
              "kbk..........",
              "kbk..........",
              "kkk..........")

# Places autour de la ville, en pixels de l'image du monde : (x, pied)
_CROWD = (("sign_no", -19, 12), ("torch", -28, 4), ("sign_angry", 17, -1),
          ("torch", 22, 9), ("sign_no", -3, 17), ("torch", 14, 14))


def _rise(t: float, start: float) -> float:
    """Surgissement avec un petit dépassement, de 0 à 1."""
    p = clamp((t - start) / 0.35)
    return p + math.sin(p * math.pi) * 0.45


def _protester(brush, name, x, y, t, index, pace, alpha=1.0):
    """Une pancarte qu'on agite ou une torche qui vacille."""
    if name == "torch":
        name = f"torch{1 + int(t * 5 + index) % 2}"
    hop = max(0.0, math.sin(t * pace + index * 2.1))
    brush.art(name, x, y - round(2 * hop), alpha, "midbottom")


def _wisps(brush, x, y, t, count, period, alpha):
    """Filets de fumée qui montent de la ville."""
    for i in range(count):
        age = (t / period + i / count) % 1
        radius = 2 + int(age * 3)
        sway = math.sin(age * 5 + i) * 2
        brush.draw(smoke(radius), f"smoke{radius}", x + (i % 2) * 12 - 6 + sway, y - age * 16,
                   alpha * min(1.0, age * 5) * (1 - age))


def _intro_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    fade = clamp((_INTRO - t) * 3)
    for i, (name, dx, dy) in enumerate(_CROWD):
        rise = _rise(t, 0.1 + i * 0.13)
        if rise > 0:
            leaving = fade if i > 1 else 1.0  # les deux premiers restent : la marque durable
            _protester(brush, name, x + dx, y + dy + 8 * (1 - rise), t, i, 9,
                       clamp(rise * 2) * leaving)


def _intro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _wisps(brush, x, y - 10, t, 7, 1.4, 0.95 * clamp(t * 2) * clamp((_INTRO - t) * 2))
    for start, dx, word in ((0.45, -13, "!NON"), (1.25, 14, "!ASSEZ")):
        if start <= t < start + 1.0:
            pop = math.sin(min(1.0, (t - start) * 5) * math.pi / 2)
            brush.draw(effect_image(word, (255, 130, 108)), word, x + dx, y + 14 + 7 * pop,
                       clamp((start + 1.0 - t) * 4))


def _loop_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    for i, (name, dx, dy) in enumerate(_CROWD[:2]):
        _protester(brush, name, x + dx, y + dy, t, i, 2.4)


def _loop_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _wisps(brush, x, y - 10, t, 3, 3.2, 0.6)


def _outro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    fade = clamp((_OUTRO - t) * 2.5)
    fall = clamp(t / 0.45)
    if fall < 1:  # la dernière pancarte pique du nez
        brush.art("sign_no", x - 19 - 6 * fall, y + 12 + 5 * fall * fall, 1 - fall, "midbottom")
    brush.art("white_flag", x - 19 + math.sin(t * 7) * 1.5, y + 11 + 6 * (1 - _rise(t, 0.2)),
              clamp((t - 0.2) * 4) * fade, "midbottom")
    if t >= 0.5:
        brush.draw(effect_image("!OUF", (190, 236, 160)), "ouf", x + 4,
                   y + 17 + min(4.0, (t - 0.5) * 12), fade)


def _fork(brush, x, y, t, start):
    """La fourche se lève, retombe, et recommence plus tard."""
    brush.art("fork", x - 19, y + 10 - round(5 * start), 1.0, "midbottom")


def _unrest_loop_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _fork(brush, x, y, t, max(0.0, math.sin(t * 2.2)))


def _unrest_loop_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    brush.art("bubble", x + 16, y - 2 - round(1.5 * math.sin(t * 2.6)), 0.92, "midbottom")


def _unrest_intro_ground(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _fork(brush, x, y, t, abs(math.sin(t * 6)) * clamp((1.8 - t) * 2))


def _unrest_intro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    brush.art("bubble", x + 16, y - 2 + 5 * (1 - _rise(t, 0.1)), clamp(t * 5), "midbottom")
    for i in range(3):
        start = 0.3 + i * 0.4
        if start <= t < start + 0.8:
            age = t - start
            brush.draw(effect_image("!GRR", (255, 170, 110)), "grr",
                       x + (noise(i, 12) - 0.5) * 30, y + 17 + 4 * noise(i, 13) - age * 5,
                       clamp((0.8 - age) * 4))


PAINTERS = {
    (REVOLT, "intro"): Painter(_INTRO, _intro_ground, _intro_sky, ("rattle", 0.7)),
    (REVOLT, "loop"): Painter(0.0, _loop_ground, _loop_sky),
    (REVOLT, "outro"): Painter(_OUTRO, None, _outro_sky),
    (UNREST, "intro"): Painter(2.0, _unrest_intro_ground, _unrest_intro_sky),
    (UNREST, "loop"): Painter(0.0, _unrest_loop_ground, _unrest_loop_sky),
}
