"""Contrôles des conversions de fenêtre et des préférences d'affichage."""
import os
import subprocess
import sys

import pytest

from ui.scale import MIN_SIZE, auto_scale, logical_size, read_scale


@pytest.mark.parametrize("height, expected", [(1080, 1), (1440, 1.5), (2160, 2), (3240, 3)])
def test_auto_scale(height, expected):
    assert auto_scale(height) == expected


@pytest.mark.parametrize("factor", [1, 1.5, 2, 3])
def test_logical_size(factor):
    assert logical_size(tuple(round(n * factor) for n in MIN_SIZE), factor) == MIN_SIZE
    assert logical_size((444, 250), factor) == MIN_SIZE
    assert logical_size((1920, 1080), 2) == (960, 540)


@pytest.mark.parametrize("invalid", ["", "abc", "nan", "-1", "5"])
def test_invalid_preferences_fall_back_to_auto(tmp_path, invalid):
    path = tmp_path / "scale"
    path.write_text(invalid)
    assert read_scale(path) is None


def test_scale_shortcuts_and_mouse_with_real_pygame(tmp_path):
    # La suite principale simule pygame. Un processus isolé teste SDL et la surface réelle.
    subprocess.run([sys.executable, "-c", """
import pygame
from ui.scale import Display, read_scale

pygame.init()
display = Display()
display.desktop = (3840, 2160)
for scale in (1.5, 2, 3, 1):
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F7))
    display.events()
    assert read_scale(display.path) == scale
    w, h = display.window.get_size()
    pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, pos=(w//2, h//2), button=1))
    click = next(e for e in display.events() if e.type == pygame.MOUSEBUTTONUP)
    assert click.pos == display.screen.get_rect().center
    display.screen.fill((23, 31, 45))
    display.flip()
    assert display.window.get_at((w-1, h-1))[:3] == (23, 31, 45)
pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F8))
display.events()
assert display.scale == 2 and not display.path.exists()
pygame.quit()
"""], check=True, env={**os.environ, "XDG_CONFIG_HOME": str(tmp_path),
                       "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"})
