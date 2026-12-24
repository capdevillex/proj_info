"""Lance les scénarios de character_scenarios.py (personnages) avec le vrai pygame."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("character_scenarios.py")
_NAMES = [f"{name}_{width}" for name in ("recruit_and_set", "appoint", "panel_leaves_the_others_clean",
                                     "tooltip")
          for width in (1280, 888, 1920)]


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name):
    result = subprocess.run(
        [sys.executable, str(_SCRIPT), name], capture_output=True, text=True,
        encoding="utf-8", timeout=180, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == 0, result.stdout[-4000:] + result.stderr[-3000:]
