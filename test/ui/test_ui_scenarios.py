"""Lance chaque scénario de ui_scenarios.py avec le vrai pygame."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).with_name("ui_scenarios.py")
_NAMES = re.findall(
    r"^        (\w+),$", _SCRIPT.read_text(encoding="utf-8").split("SCENARIOS = {")[1], re.M
)


@pytest.mark.parametrize("name", _NAMES)
def test_scenario(name):
    result = subprocess.run(
        [sys.executable, str(_SCRIPT), name], capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stdout + result.stderr
