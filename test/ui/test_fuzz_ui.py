"""Version courte de l'explorateur de l'interface (tools/fuzz_ui.py), à seeds fixes."""
import pytest

from tools.fuzz_ui import run_one


@pytest.mark.parametrize("seed", [0, 5])
def test_random_gestures_do_not_break_the_game(seed):
    assert run_one(seed, frames=700, timeout=300) == ""
