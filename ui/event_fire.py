"""
Incendie de forêt : la forêt, encore debout un instant, flambe, noircit et laisse voir la
plaine. Fumée, braises et un écureuil qui n'a rien demandé à personne.
"""

import math
from functools import lru_cache

import pygame

from core.systems.events import FIRE
from ui import event_art
from ui.animation_sprites import effect_image
from ui.event_brush import Painter, clamp, noise
from ui.sprites import load_image
from world.biome import Biome

_DURATION = 3.0
_FLAMES, _PUFFS, _EMBERS, _TREES = 11, 9, 20, 6

_FIRE = {"r": (214, 62, 36), "o": (246, 132, 36), "y": (255, 208, 74), "w": (255, 246, 190),
         "#": (110, 28, 24)}
event_art.add("flame1", _FIRE,
              "...#...", "..#r#..", "..#r#..", ".#ror#.", ".#roo#.", "#rooyr#", "#royyo#",
              "#royww#", ".#oyw#.", "..###..")
event_art.add("flame2", _FIRE,
              ".#.....", "#r#.#..", ".#r#r#.", ".#rrr#.", "#roor#.", "#royor#", "#oyyor#",
              "#oywyo#", ".#ywo#.", "..###..")
event_art.add("flame3", _FIRE,
              ".....#.", "..#.#r#", ".#r#r#.", "..#ro#.", ".#roor#", "#rooor#", "#royyr#",
              "#oywyo#", ".#wyo#.", "..###..")
# Tourné vers la gauche, où il s'enfuit
_SQUIRREL = {"b": (192, 112, 52), "c": (232, 182, 120), "#": (40, 24, 18), "w": (250, 250, 250)}
event_art.add("squirrel1", _SQUIRREL,
              ".......##.", "..#...#bb#", ".#b#.#bcb#", "#bb#.#bb#.", ".#bbbbb#..",
              ".#bccbb#..", ".#b##b#...", "##....##..")
event_art.add("squirrel2", _SQUIRREL,
              "..........", "..#....##.", ".#b#..#bb#", "#bb#.#bcb#", ".#bbbbbb#.",
              ".#bccbb#..", "#b####b#..", "##.....##.")


@lru_cache(maxsize=None)
def smoke(radius: int):
    """Bouffée de fumée ronde, plus claire en haut."""
    image = pygame.Surface((2 * radius + 1, 2 * radius + 1), pygame.SRCALPHA)
    pygame.draw.circle(image, (58, 52, 56), (radius, radius), radius)
    pygame.draw.circle(image, (104, 96, 98), (radius - 1, radius - 1), max(1, radius - 1))
    return image


class _Forest:
    """La forêt perdue d'une tuile, peinte à son premier besoin puis noircie par paliers."""

    def __init__(self):
        self._key = self._ids = None
        self._steps = []
        self._origin = (0, 0)

    def draw(self, brush, tile_id: int, char: float, alpha: float) -> None:
        key = (id(brush.world.ids), tile_id)
        if key != self._key or self._ids is not brush.world.ids:
            image, self._origin = brush.world.patch(tile_id, Biome.FOREST)
            self._plant(brush, tile_id, image)
            self._steps = [image]
            for shade in (190, 135, 85):
                burnt = image.copy()
                burnt.fill((shade, shade * 3 // 4, shade * 2 // 3),
                           special_flags=pygame.BLEND_RGB_MULT)
                self._steps.append(burnt)
            self._key, self._ids = key, brush.world.ids
        step = min(3, int(char * 4))
        brush.draw(self._steps[step], ("forest", key, step), *self._origin, alpha, "topleft")

    def _plant(self, brush, tile_id: int, image) -> None:
        """Quelques arbres de plus, pour qu'une petite tuile ait bien l'air d'une forêt."""
        spots = sorted((brush.spot(tile_id, i, 41) for i in range(_TREES)), key=lambda p: p[1])
        for i, (x, y) in enumerate(spots):
            name = ("arbre1", "sapin", "arbre2")[i % 3]
            tree = load_image(f"terrain/{name}", name)
            foot = x - self._origin[0], y - self._origin[1] + 3
            image.blit(tree, tree.get_rect(midbottom=foot))


_FOREST = _Forest()


def _ground(brush, scene, t):
    tile_id = scene.tile_id
    if tile_id not in brush.visible:
        return
    if t < 2.5:
        _FOREST.draw(brush, tile_id, clamp((t - 0.3) / 1.4), clamp((2.5 - t) / 0.9))
    for i in range(_FLAMES):
        x, y = brush.spot(tile_id, i, 21)
        lit = 0.05 + noise(i, 4) * 0.6
        out = 2.0 + noise(i, 6) * 0.7
        if lit <= t < out:
            frame = 1 + int(t * 9 + i) % 3
            alpha = clamp((t - lit) * 6) * clamp((out - t) * 3)
            brush.art(f"flame{frame}", x, y + 2, alpha, "midbottom")
    if 1.8 < t:  # quelques tisons sur la plaine neuve
        for i in range(7):
            x, y = brush.spot(tile_id, i, 33)
            brush.art("ash", x, y, clamp((t - 1.8) * 2) * clamp((_DURATION - t) * 2))


event_art.add("ash", {"k": (52, 44, 40), "g": (104, 92, 84)}, ".kk.", "kgkk", ".kk.")
event_art.add("ember", {"y": (255, 196, 70), "o": (238, 108, 36)}, "y", "o")


def _sky(brush, scene, t):
    tile_id = scene.tile_id
    if tile_id not in brush.visible:
        return
    cx, cy = brush.center(tile_id)
    for i in range(_PUFFS):
        born = i * 0.24
        age = (t - born) / 1.2
        if 0 <= age < 1:
            radius = 2 + int(age * 4)
            x = cx + (noise(i, 7) - 0.5) * 16 + age * 9
            y = cy - 6 - age * 24
            brush.draw(smoke(radius), f"smoke{radius}", x, y, 0.62 * (1 - age))
    for i in range(_EMBERS):
        born = noise(i, 8) * 2.0
        age = (t - born) / 0.7
        if 0 <= age < 1:
            x = cx + (noise(i, 9) - 0.5) * 22 + math.sin(age * 6 + i) * 2
            brush.art("ember", x, cy + 2 - age * (14 + 12 * noise(i, 10)), 1 - age * age)
    if 0.35 <= t < 2.2:
        run = (t - 0.35) / 1.85
        hop = abs(math.sin(run * math.pi * 7))
        brush.art(f"squirrel{1 if hop > 0.5 else 2}", cx - 8 - 34 * run, cy + 6 - 5 * hop,
                  clamp((2.2 - t) * 3), "midbottom")
    if 0.15 <= t < 1.3:
        pop = math.sin(min(1.0, (t - 0.15) * 5) * math.pi / 2)
        brush.draw(effect_image("!AU FEU", (255, 190, 90)), "au_feu", cx, cy - 10 - 7 * pop,
                   clamp((1.3 - t) * 4))


PAINTERS = {(FIRE, "instant"): Painter(_DURATION, _ground, _sky, ("crash", 0.6))}
