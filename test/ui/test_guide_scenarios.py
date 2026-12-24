"""Lance avec le vrai pygame les scénarios de l'aide, du tutoriel, des unités, de la souris et des ordres."""
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

_SCRIPTS = {  # nom du scénario -> fichier
    name: script
    for script in map(Path(__file__).with_name,
                      ("guide_scenarios.py", "chapter_scenarios.py", "unit_scenarios.py",
                       "order_scenarios.py"))
    for name in re.findall(
        r"^        (\w+),$", script.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
    )
}


@pytest.fixture(scope="module")
def outputs():
    """Sortie de chaque scénario ; trois tournent à la fois."""
    def play(name):
        result = subprocess.run(
            [sys.executable, str(_SCRIPTS[name]), name], capture_output=True, text=True,
            encoding="utf-8", timeout=180, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        return result.stdout[-6000:] + result.stderr[-3000:]

    with ThreadPoolExecutor(3) as pool:
        return dict(zip(_SCRIPTS, pool.map(play, _SCRIPTS)))


@pytest.mark.parametrize("name", _SCRIPTS)
def test_scenario(name, outputs):
    assert f"OK {name}\n" in outputs[name], outputs[name]
