"""
Âge d'or : confettis, couronne qui tombe sur la ville et éclats dorés. Ensuite la couronne
reste, avec quelques scintillements lents, jusqu'aux derniers confettis, tout gris.
"""

import math

from core.systems.events import GOLDEN_AGE
from ui import event_art
from ui.animation_sprites import effect_image
from ui.event_brush import Painter, clamp, noise

_INTRO, _OUTRO = 2.8, 1.8
_CONFETTI = 46
_COLORS = ((236, 80, 74), (84, 170, 236), (255, 214, 74), (120, 208, 104), (214, 130, 226))

_GOLD = {"y": (255, 214, 74), "w": (255, 250, 214), "o": (206, 142, 36), "r": (220, 58, 66),
         "k": (58, 36, 14)}
event_art.add("crown", _GOLD,
              "k...k...k", "ykkyrykky", "yywyyywyy", "yyyyyyyyy", "orooroooo", "kkkkkkkkk")
event_art.add("sparkle1", _GOLD, ".y.", "ywy", ".y.")
event_art.add("sparkle2", _GOLD, "..y..", "..y..", "yywyy", "..y..", "..y..")
event_art.add("coin", _GOLD, ".kkk.", "kywyk", "kyoyk", "kyyyk", ".kkk.")
for _i, _color in enumerate(_COLORS):
    event_art.add(f"confetti{_i}", {"c": _color}, "cc", "cc")
event_art.add("confetti_dull", {"c": (150, 146, 140)}, "cc", "cc")

# Scintillements autour de la ville, en pixels de l'image du monde
_GLINTS = ((-17, -3), (16, 6), (-9, 13), (19, -10), (4, -14), (-20, 8))


def _glints(brush, x, y, count: int, strength: float):
    """Éclats qui s'allument et s'éteignent lentement, chacun à son tour."""
    for i, (dx, dy) in enumerate(_GLINTS[:count]):
        glow = max(0.0, math.sin(brush.time * 2.4 + i * 2.1))
        if glow > 0.05:
            brush.art("sparkle2" if glow > 0.75 else "sparkle1", x + dx, y + dy, glow * strength)


def _crown(brush, x, y, alpha: float):
    brush.art("crown", x - 14, y - 7 + round(math.sin(brush.time * 1.8)), alpha)


def _intro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    fade = clamp((_INTRO - t) * 2)
    # Gerbe de confettis : une pluie lancée de la ville, qui retombe en voletant
    for i in range(_CONFETTI):
        age = t - 0.1 - noise(i, 3) * 0.25
        if age <= 0:
            continue
        vx, vy = (noise(i, 1) - 0.5) * 48, -(26 + 30 * noise(i, 2))
        brush.art(f"confetti{i % len(_COLORS)}",
                  x + vx * min(age, 1.4) + math.sin(age * 7 + i) * 1.5,
                  y - 4 + vy * age + 27 * age * age, fade * clamp((2.3 - age) * 2))
    for i in range(5):  # quelques pièces qui sautent
        age = t - 0.2 - i * 0.14
        if 0 < age < 0.9:
            brush.art("coin", x + (i - 2) * 9, y + 4 - 46 * age + 52 * age * age,
                      clamp((0.9 - age) * 4))
    _glints(brush, x, y, len(_GLINTS), fade)
    drop = clamp((t - 0.55) / 0.45)  # la couronne tombe et rebondit
    if t >= 0.55:
        bounce = 6 * abs(math.sin((t - 1.0) * 9)) * clamp(1.6 - t) if t > 1.0 else 0
        brush.art("crown", x - 14 * drop, y - 30 + 23 * drop * drop - bounce, clamp(drop * 3))
    if 0.9 <= t < 2.3:
        pop = math.sin(min(1.0, (t - 0.9) * 5) * math.pi / 2)
        brush.draw(effect_image("!HOURRA", (255, 222, 96)), "hourra", x, y + 14 + 8 * pop,
                   clamp((2.3 - t) * 3))


def _loop_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    _glints(brush, x, y, 4, 0.9)
    _crown(brush, x, y, 1.0)


def _outro_sky(brush, scene, t):
    x, y = brush.center(scene.tile_id)
    fade = clamp((_OUTRO - t) * 2)
    fall = clamp((t - 0.3) / 0.6)  # la couronne bascule et roule à terre
    brush.art("crown", x - 14 - 6 * fall, y - 7 + 19 * fall * fall, fade)
    for i in range(14):
        brush.art("confetti_dull", x + (noise(i, 14) - 0.5) * 34,
                  y - 22 + noise(i, 15) * 12 + t * (14 + 8 * noise(i, 16)), fade * clamp(t * 4))


PAINTERS = {
    (GOLDEN_AGE, "intro"): Painter(_INTRO, None, _intro_sky, ("coins", 0.8)),
    (GOLDEN_AGE, "loop"): Painter(0.0, None, _loop_sky),
    (GOLDEN_AGE, "outro"): Painter(_OUTRO, None, _outro_sky),
}
