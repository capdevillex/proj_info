"""Lance les scénarios de ui_scenarios.py avec le vrai pygame.

Démarrer Python et pygame coûte plus cher que les scénarios eux-mêmes : ils sont donc
répartis entre quelques processus simultanés, chaque scénario gardant son propre test.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("ui_scenarios.py")
_NAMES = re.findall(
    r"^        (\w+),$", _SCRIPT.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
)
_PROCESSES = 4


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    """Sortie de chaque processus, indexée par nom de scénario."""
    folder = tmp_path_factory.mktemp("scenarios")
    batches = [_NAMES[i::_PROCESSES] for i in range(_PROCESSES)]
    paths = [folder / f"{i}.txt" for i in range(_PROCESSES)]
    processes = []
    for batch, path in zip(batches, paths):
        with path.open("w", encoding="utf-8") as output:
            processes.append(subprocess.Popen(
                [sys.executable, str(_SCRIPT), *batch], stdout=output, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            ))
    try:
        for process in processes:
            process.wait(timeout=180)
    finally:
        for process in processes:
            process.kill()  # sans effet sur un processus déjà terminé
    return {
        name: path.read_text(encoding="utf-8")
        for batch, path in zip(batches, paths)
        for name in batch
    }


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name, outputs):
    assert f"OK {name}\n" in outputs[name], outputs[name]
