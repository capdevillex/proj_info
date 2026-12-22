"""Pictogrammes dessinés point par point, teintés et agrandis à la demande."""

from functools import lru_cache

import pygame

_GLYPHS = {
    "check": """
.......##
......##.
#....##..
##..##...
.####....
..##.....
""",
    "cross": """
##...##
.##.##.
..###..
..###..
.##.##.
##...##
""",
    "lock": """
..###..
.#...#.
.#...#.
#######
###.###
###.###
#######
""",
    "danger": """
..##..
..##..
..##..
..##..
......
..##..
..##..
""",
    "info": """
..##..
..##..
......
.###..
..##..
..##..
.####.
""",
    "science": """
..####..
...##...
...##...
..#..#..
.#....#.
.######.
########
.######.
""",
    "hourglass": """
#######
.#...#.
.##.##.
..###..
...#...
..#.#..
.#.#.#.
.#####.
#######
""",
    "flag": """
##.......
########.
#########
########.
#########
########.
##.......
##.......
##.......
##.......
""",
    "road": """
....##....
....##....
...#..#...
...#..#...
...####...
..#.##.#..
..#....#..
.#..##..#.
.#..##..#.
.#..##..#.
##########
""",
    "overflow": """
...##...
..####..
.##..##.
...##...
#..##..#
#......#
#......#
########
""",
    "unlinked": """
.###.......
#...#......
#...#.#.#..
.###.......
......###..
..#.#.#...#
......#...#
.......###.
""",
    "target": """
....#....
..#####..
.#..#..#.
.#.....#.
###.#.###
.#.....#.
.#..#..#.
..#####..
....#....
""",
    "list": """
#.#######
.........
#.#######
.........
#.#######
.........
#.#######
""",
    "left": """
...##
..##.
.##..
##...
.##..
..##.
...##
""",
    "right": """
##...
.##..
..##.
...##
..##.
.##..
##...
""",
    "up": """
...#...
..###..
.##.##.
##...##
#.....#
""",
    "down": """
#.....#
##...##
.##.##.
..###..
...#...
""",
    "minus": """
.......
.......
.......
#######
#######
.......
.......
""",
    "plus": """
..##..
..##..
######
######
..##..
..##..
""",
}


@lru_cache(maxsize=256)
def glyph(name: str, color: tuple, scale: int = 1):
    """Image d'un pictogramme, à ne pas modifier."""
    rows = _GLYPHS[name].split()
    image = pygame.Surface((len(rows[0]), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, point in enumerate(row):
            if point == "#":
                image.set_at((x, y), color)
    return pygame.transform.scale_by(image, scale)


def draw_glyph(surface, name: str, color, scale: int = 1, **anchor):
    """Dessine un pictogramme placé par une ancre de Rect, et rend son emprise."""
    image = glyph(name, tuple(color), scale)
    return surface.blit(image, image.get_rect(**anchor))
