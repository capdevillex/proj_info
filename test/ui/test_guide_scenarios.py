"""Lance les scénarios de guide_scenarios.py (aide et tutoriel) avec le vrai pygame."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("guide_scenarios.py")
_NAMES = re.findall(
    r"^        (\w+),$", _SCRIPT.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
)


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name):
    result = subprocess.run(
        [sys.executable, str(_SCRIPT), name], capture_output=True, text=True, encoding="utf-8",
        timeout=180, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    assert f"OK {name}\n" in result.stdout, result.stdout[-6000:] + result.stderr[-3000:]
