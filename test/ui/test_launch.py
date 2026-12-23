"""Le jeu se lance depuis n'importe quel dossier."""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Lance vraiment run_project.py, puis ferme la fenêtre après quelques images
_LAUNCH = """
import os, runpy, sys
sys.path.insert(0, {root!r})
import pygame
read, frames = pygame.event.get, []
def events(*args, **kwargs):
    frames.append(1)
    return read(*args, **kwargs) + ([pygame.event.Event(pygame.QUIT)] if len(frames) > 3 else [])
pygame.event.get = events
try:
    runpy.run_path(os.path.join({root!r}, "run_project.py"), run_name="__main__")
except SystemExit:
    pass
from ui import main, sprites
assert frames
assert main.SAVES == main.ROOT / "saves"
assert (sprites.SPRITE_DIR / "units" / "soldier.png").is_file() and sprites.SPRITE_DIR.is_absolute()
print("dossier courant :", os.getcwd())
"""


def test_the_game_starts_from_any_folder(tmp_path):
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
               XDG_CONFIG_HOME=str(tmp_path), PYTHONUTF8="1")
    done = subprocess.run(
        [sys.executable, "-c", _LAUNCH.format(root=str(ROOT))], cwd=tmp_path, env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert "No file" not in done.stdout  # image cherchée au mauvais endroit
    assert not (tmp_path / "saves").exists()
