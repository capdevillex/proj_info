"""Lance les scénarios de victory_scenarios.py avec le vrai pygame, en deux processus."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("victory_scenarios.py")
_NAMES = re.findall(
    r"^        (\w+),$", _SCRIPT.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
)


@pytest.fixture(scope="module")
def output():
    processes = [
        subprocess.Popen(
            [sys.executable, str(_SCRIPT), *_NAMES[i::2]], stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        for i in range(2)
    ]
    try:
        return "".join(p.communicate(timeout=180)[0].decode("utf-8") for p in processes)
    finally:
        for process in processes:
            process.kill()  # sans effet sur un processus déjà terminé


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name, output):
    assert f"OK {name}{os.linesep}" in output, output
