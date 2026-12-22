"""Tests des effets technologiques branchés hors de l'économie."""
import pytest

from core.systems.combat import Combat
from helpers import MockGameState, make_linear_map
from world.kingdom import Kingdom
from world.unit import Archer, Cavalry


@pytest.fixture
def state():
    state = MockGameState(make_linear_map(8))
    state.kingdoms = [Kingdom(0, "A", (0, 0, 0)), Kingdom(1, "B", (0, 0, 0))]
    return state


class TestCombat:
    def _damage(self, state):
        return Combat().compute_damage(state, Cavalry(0, owner=0), Archer(1, owner=1))

    def test_attack_bonus(self, state):
        before = self._damage(state)
        state.kingdoms[1].researched.add("forge")  # sans effet pour le défenseur
        assert self._damage(state) == before
        state.kingdoms[0].researched.add("forge")
        assert self._damage(state) > before

    def test_defense_bonus(self, state):
        before = self._damage(state)
        state.kingdoms[1].researched.add("armures")
        assert self._damage(state) < before
