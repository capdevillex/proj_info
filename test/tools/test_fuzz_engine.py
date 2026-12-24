"""Version courte de l'explorateur du moteur (tools/fuzz_engine.py), à seeds fixes."""
import pytest

from tools.fuzz_engine import explore


@pytest.mark.parametrize("seed", [3, 8, 21])
def test_random_actions_keep_the_game_sound(seed):
    explore(seed, turns=20)
