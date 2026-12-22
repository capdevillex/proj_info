"""Tests des effets technologiques branchés hors de l'économie."""
import pytest

from core.systems.combat import Combat
from core.systems.movement import Movement
from helpers import MockGameState, make_linear_map
from world.kingdom import Kingdom
from world.unit import Archer, Cavalry, Plane, Soldier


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


class TestMovement:
    def test_ground_unit(self, state):
        soldier = Soldier(0, owner=0)
        assert Movement.get_reachable_tiles(state, soldier) == {1, 2, 3}
        state.kingdoms[0].researched |= {"equitation", "logistique"}
        assert Movement.get_reachable_tiles(state, soldier) == {1, 2, 3, 4, 5}
        assert Movement.execute_move(state, soldier, 5)

    def test_flying_unit(self, state):
        # Tuiles espacées de 10 cellules, soit 10/6 de point de mouvement : 6 au plus pour 10
        plane = Plane(0, owner=0)
        assert 7 not in Movement.get_reachable_tiles(state, plane)
        state.kingdoms[0].researched |= {"equitation", "logistique"}
        assert 7 in Movement.get_reachable_tiles(state, plane)
