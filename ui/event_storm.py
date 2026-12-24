"""Tempête : la zone s'assombrit, des nuages arrivent, il pleut et la foudre tombe quatre fois."""

import math
from functools import lru_cache

import pygame

from core.systems.events import STORM
from ui import event_art
from ui.animation_sprites import effect_image
from ui.event_brush import Painter, clamp, noise

_DURATION = 6.0
_STRIKES = (0.85, 1.9, 3.3, 4.6)  # instants de la foudre, assez espacés pour ne pas clignoter
_NIGHT = (112, 122, 168)  # multiplié : un bleu de nuit
_DROPS, _CLOUDS = 130, 9  # au plus, quelle que soit la zone

event_art.add("drop", {"d": (188, 214, 255), "e": (128, 164, 236)},
              "..d", "..d", ".d.", ".e.", "e..")
event_art.add("splash", {"d": (204, 226, 255)},
              "d...d", ".d.d.")


@lru_cache(maxsize=None)
def _cloud(variant: int):
    """Gros nuage d'orage fait de boules, cerné, plus sombre dessous."""
    width, height = 34, 19
    mask = pygame.Surface((width, height), pygame.SRCALPHA)
    balls = ((9, 11, 6), (17, 8, 8), (25, 11, 6), (13, 12, 6), (21, 12, 6))
    for i, (x, y, radius) in enumerate(balls):
        shift = int(noise(i, variant) * 3) - 1
        pygame.draw.circle(mask, (255, 255, 255), (x + shift, y), radius)
    mask.fill((0, 0, 0, 0), (0, 16, width, 3))  # dessous plat
    shape = pygame.mask.from_surface(mask)
    cloud = pygame.Surface((width, height), pygame.SRCALPHA)
    for y in range(height):
        for x in range(width):
            if not shape.get_at((x, y)):
                continue
            above = y > 0 and shape.get_at((x, y - 1))
            edge = not above or any(
                not (0 <= a < width and b < height and shape.get_at((a, b)))
                for a, b in ((x - 1, y), (x + 1, y), (x, y + 1))
            )
            if edge:
                color = (38, 38, 58)
            elif y >= 12:
                color = (70, 74, 104)
            elif y >= 8 or (x + y) % 2 and y >= 7:
                color = (96, 102, 134)
            elif not shape.get_at((x, max(0, y - 3))):
                color = (168, 176, 202)
            else:
                color = (128, 136, 166)
            cloud.set_at((x, y), color)
    return cloud


@lru_cache(maxsize=None)
def _bolt(variant: int):
    """Éclair en zigzag : halo bleuté puis cœur presque blanc."""
    surface = pygame.Surface((17, 40), pygame.SRCALPHA)
    points = [(8, 0)]
    for i in range(1, 6):
        side = 1 if (i + variant) % 2 else -1
        points.append((8 + side * (2 + int(noise(i, variant) * 4)), i * 7 + int(noise(i, 9) * 3)))
    points.append((8, 39))
    pygame.draw.lines(surface, (120, 150, 255, 150), False, points, 5)
    pygame.draw.lines(surface, (255, 236, 130), False, points, 3)
    pygame.draw.lines(surface, (255, 255, 236), False, points, 1)
    return surface


def _presence(t: float) -> float:
    """La tempête arrive, reste, puis se dissipe."""
    return clamp(t / 0.45) * clamp((_DURATION - t) / 0.6)


def _flash(t: float) -> float:
    """Lueur d'un éclair, qui s'éteint en un quart de seconde."""
    return max((1 - (t - s) / 0.25 for s in _STRIKES if s <= t < s + 0.25), default=0.0)


def _ground(brush, scene, t):
    brush.shade(brush.visible, _NIGHT, _presence(t))
    glow = _flash(t)
    if glow:
        brush.glow(brush.visible, (52, 56, 70), glow)


def _sky(brush, scene, t):
    tiles = sorted(brush.visible)
    presence = _presence(t)

    # La pluie, chaque goutte au-dessus d'un même point de la zone
    drop = event_art.art("drop")
    for i in range(min(_DROPS, 9 * len(tiles))):
        x, y = brush.spot(tiles[i % len(tiles)], i, 11)
        fall = (t * 2.1 + noise(i, 5)) % 1
        if fall < 0.85:
            height = 26 * (1 - fall / 0.85)
            brush.draw(drop, "drop", x + height * 0.3, y - height, 0.85 * presence)
        else:
            brush.art("splash", x, y, 0.7 * presence)

    # La foudre tombe sous les nuages, sur la tuile frappée puis à côté
    for number, strike in enumerate(_STRIKES):
        if strike <= t < strike + 0.3:
            tile_id = scene.tile_id if number == 0 else tiles[len(tiles) * number // len(_STRIKES)]
            if tile_id in brush.visible:
                x, y = brush.center(tile_id)
                brush.draw(_bolt(number), f"bolt{number}", x, y + 3,
                           1 - (t - strike) / 0.3, "midbottom")

    # Des nuages translucides, haut perchés : les unités restent lisibles dessous
    step = max(1, len(tiles) // _CLOUDS)
    for i, tile_id in enumerate(tiles[::step][:_CLOUDS]):
        x, y = brush.center(tile_id)
        drift = 30 * (1 - clamp(t / 0.6)) ** 2 - 1.5 * t + (noise(i, 2) - 0.5) * 10
        bob = math.sin(t * 2 + i) * 1.2
        variant = i % 3
        brush.draw(_cloud(variant), f"cloud{variant}", x - drift, y - 22 + bob, 0.74 * presence)

    if 1.05 <= t < 3.4 and scene.tile_id in brush.visible:
        x, y = brush.center(scene.tile_id)
        pop = math.sin(min(1.0, (t - 1.05) * 5) * math.pi / 2)
        brush.draw(effect_image("!BRRR", (196, 226, 255)), "brrr",
                   x + math.sin(t * 40) * 0.6, y + 10 + 6 * pop, clamp((3.4 - t) * 3))


PAINTERS = {(STORM, "instant"): Painter(_DURATION, _ground, _sky, ("boom", 0.75))}
