"""Lance les scénarios de pause_scenarios.py (menu pause et sauvegardes) avec le vrai pygame."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("pause_scenarios.py")
_NAMES = re.findall(
    r"^        (\w+),$", _SCRIPT.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
)


@pytest.fixture(scope="module")
def outputs():
    """Sortie de chaque scénario ; trois tournent à la fois."""
    def play(name):
        result = subprocess.run(
            [sys.executable, str(_SCRIPT), name], capture_output=True, text=True,
            encoding="utf-8", timeout=180, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        return result.stdout[-6000:] + result.stderr[-3000:]

    with ThreadPoolExecutor(3) as pool:
        return dict(zip(_NAMES, pool.map(play, _NAMES)))


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name, outputs):
    assert f"OK {name}\n" in outputs[name], outputs[name]
