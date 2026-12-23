"""Lac au clair de lune de l'écran d'accueil, indépendant de la seed de partie."""

from functools import lru_cache
from math import sin
from random import Random

import pygame

from ui.sprites import load_image


def _sky(scene, rng):
    width, height = scene.get_size()
    horizon = int(height * .69)
    for y in range(horizon):
        t = (y / horizon) ** 1.7
        color = tuple(int(a + (b - a) * t) for a, b in zip((10, 17, 38), (171, 120, 132)))
        pygame.draw.line(scene, color, (0, y), (width, y))
    for _ in range(width * horizon // 430):
        x, y = rng.randrange(width), rng.randrange(horizon)
        light = rng.choice([(87, 100, 145), (150, 169, 197), (231, 214, 174)])
        if rng.randrange(12) == 0:
            pygame.draw.line(scene, light, (x, y-1), (x, y+1))
            pygame.draw.line(scene, light, (x-1, y), (x+1, y))
            light = (255, 248, 208)
        scene.set_at((x, y), light)

    # La lune reste à gauche du panneau, sauf dans la plus petite fenêtre.
    moon = (round(width * .085), round(height * .21))
    radius = max(6, min(width // 31, height // 17))
    halo = pygame.Surface(scene.get_size(), pygame.SRCALPHA)
    for size, alpha in ((2.5, 6), (1.8, 12), (1.35, 26), (1.12, 55)):
        pygame.draw.circle(halo, (255, 216, 152, alpha), moon, round(radius * size))
    scene.blit(halo, (0, 0))
    pygame.draw.circle(scene, (255, 224, 160), moon, radius)
    pygame.draw.circle(scene, (255, 243, 197), (moon[0]+1, moon[1]-1), radius-1)
    for _ in range(width // 22):
        x, y = rng.randrange(width), rng.randrange(horizon // 2, horizon)
        for i in range(4):
            left = x + rng.randint(-10, 10)
            pygame.draw.line(scene, (151, 117, 141), (left, y+i), (left+rng.randint(9, 40), y+i))
    return horizon, moon[0]


def _castle(scene, x, y):
    wall, roof, light = (30, 37, 65), (23, 30, 54), (255, 192, 102)
    pygame.draw.polygon(scene, wall, [
        (x-48, scene.get_height()), (x-36, y+14), (x-31, y+11),
        (x-25, y+1), (x-20, y-3), (x+21, y-3), (x+30, y+7),
        (x+33, y+6), (x+43, scene.get_height()),
    ])
    pygame.draw.rect(scene, wall, (x-20, y-18, 40, 20))
    for dx, h in ((-18, 28), (18, 31), (6, 39), (-5, 46)):
        top = y-h
        pygame.draw.rect(scene, wall, (x+dx-4, top, 9, h))
        pygame.draw.polygon(scene, roof, [(x+dx-6, top), (x+dx, top-13), (x+dx+6, top)])
        for dy in (4, 12):
            pygame.draw.rect(scene, light, (x+dx-2, top+dy, 2, 3))
    pygame.draw.line(scene, roof, (x-5, y-66), (x-5, y-57))
    pygame.draw.polygon(scene, (198, 92, 82), [(x-4, y-66), (x+7, y-64), (x-4, y-62)])


@lru_cache(maxsize=1)
def _landscape(size):
    rng = Random(42)
    scale = max(2, round(size[1] / 250))
    width, height = (max(1, round(n / scale)) for n in size)
    scene = pygame.Surface((width, height))
    horizon, moon_x = _sky(scene, rng)
    for layer, color in enumerate(((77, 73, 110), (50, 56, 90), (30, 37, 65))):
        for x in range(width):
            ridge = .48 + layer * .07 + .075 * sin(x / 23 + layer) + .025 * sin(x / 8)
            y = int(height * ridge) + rng.randint(-1, 1)
            pygame.draw.line(scene, color, (x, y), (x, horizon))
    _castle(scene, round(width * .92), round(height * .60))
    pygame.draw.rect(scene, (49, 62, 93), (0, horizon, width, height-horizon))
    for _ in range(width * 2):
        x, y = rng.randrange(width), rng.randrange(horizon, height)
        color = rng.choice(((65, 81, 110), (40, 50, 81), (91, 87, 112)))
        if abs(x - moon_x) < (y - horizon) // 5 + 6:
            color = rng.choice(((191, 142, 113), (249, 203, 132)))
        pygame.draw.line(scene, color, (x, y), (x+rng.randint(2, 12), y))

    for layer, color in enumerate(((19, 34, 55), (9, 18, 34))):
        mask = pygame.mask.from_surface(load_image("terrain/sapin", "Sapin"))
        pine = mask.to_surface(setcolor=color, unsetcolor=(0, 0, 0, 0))
        for x in range(0, width + 5, 5):
            bank = .93 + .07 * layer - .16 * abs(2*x / width - 1) ** 3 + .024 * sin(x / 21)
            y = int(height * bank)
            pygame.draw.rect(scene, color, (x, y, 5, height))
            h = rng.randint(12, 32) + layer * 9
            tree = pygame.transform.scale(pine, (h//2, h))
            scene.blit(tree, tree.get_rect(midbottom=(x, y+6)))
    return pygame.transform.scale(scene, size)


def draw_backdrop(screen):
    screen.blit(_landscape(screen.get_size()), (0, 0))
