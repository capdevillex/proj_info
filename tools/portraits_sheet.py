"""
Planche de portraits, pour juger d'un coup d'œil de leur variété et de leur lisibilité.

    python tools/portraits_sheet.py [fichier.png] [--count 48] [--factor 4] [--seed 1]
"""
import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from core.characters.model import candidates  # noqa: E402
from ui.fonts import draw_text  # noqa: E402
from ui.palette import C_PANEL_BG, C_TEXT, C_TEXT_DIM  # noqa: E402
from ui.portraits import SIZE, face_badge, portrait  # noqa: E402

_COLUMNS = 8


def sheet(count: int, factor: int, seed: int) -> pygame.Surface:
    people, batch = [], 0
    while len(people) < count:
        people += candidates(seed, 0, batch)
        batch += 1
    people = people[:count]
    cell_w, cell_h = SIZE * factor + 16, SIZE * factor + 44
    rows = (count + _COLUMNS - 1) // _COLUMNS
    image = pygame.Surface((_COLUMNS * cell_w, rows * cell_h))
    image.fill(C_PANEL_BG)
    for i, person in enumerate(people):
        x, y = i % _COLUMNS * cell_w + 8, i // _COLUMNS * cell_h + 4
        image.blit(portrait(person, factor), (x, y))
        image.blit(face_badge(person), (x, y + SIZE * factor + 4))
        draw_text(image, person.name, C_TEXT, max_width=cell_w - 30,
                  topleft=(x + 26, y + SIZE * factor + 4))
        draw_text(image, f"{person.title}, {person.age} ans", C_TEXT_DIM, max_width=cell_w - 30,
                  topleft=(x + 26, y + SIZE * factor + 20))
    return image


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("output", nargs="?", default="portraits.png")
    parser.add_argument("--count", type=int, default=48)
    parser.add_argument("--factor", type=int, default=4)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    pygame.init()
    pygame.display.set_mode((1, 1))
    pygame.image.save(sheet(args.count, args.factor, args.seed), args.output)
    print(args.output)


if __name__ == "__main__":
    main()
