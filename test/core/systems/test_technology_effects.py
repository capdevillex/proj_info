"""Tests des effets technologiques branchés hors de l'économie."""
import pytest

from core.game_state import GameState
from core.systems.combat import Combat
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from core.systems.research import BASE_SCIENCE, Research
from helpers import MockGameState, make_linear_map
from world.biome import Biome
from world.city import City
from world.construction import Road
from world.kingdom import Kingdom
from world.technology import TECH_TREE
from world.unit import Archer, Boat, Cavalry, Plane, Soldier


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

    def test_navigation_only_boosts_boat_attacks(self, state):
        state.map.tiles[0].biome = Biome.WATER
        boat, target = Boat(0, owner=0), Archer(1, owner=1)
        kingdom = state.kingdoms[0]
        kingdom.researched.add("forge")
        cavalry_damage = self._damage(state)
        kingdom.researched.add("navigation")
        assert self._damage(state) == cavalry_damage
        expected = boat.BASE_ATTACK * 1.30 - target.BASE_DEFENSE
        assert Combat.compute_damage(state, boat, target) == pytest.approx(expected)

    def test_intendance_extends_supply_and_stacks_with_armour(self, state):
        state.cities = [City("Ville", 1, 0, state)]
        tile = state.map.tiles[1]
        tile.constructions.append(Road(tile))
        soldier = Soldier(1 + Logistics.SUPPLY_RANGE + 1, owner=1)
        state.kingdoms[1].researched.add("armures")
        before = self._damage(state)
        assert not Logistics.is_supplied(state, soldier)
        state.kingdoms[1].researched.add("intendance")
        assert self._damage(state) < before
        assert Logistics.is_supplied(state, soldier)
        assert soldier.tile_id + 1 not in Logistics.get_supplied_tiles(state, 1)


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


def test_vision_bonus():
    state = GameState(60, 40, 7, tile_area=35, log=False)
    tile_id = next(iter(state.map.tiles))
    state.units = [Soldier(tile_id, owner=0)]
    near = Movement.get_tiles_in_range(state.map, tile_id, 1) | {tile_id}
    far = Movement.get_tiles_in_range(state.map, tile_id, 2) | {tile_id}
    assert near != far

    state.update_fow()
    assert state.visibility == sum(1 << i for i in near)
    state.kingdoms[0].researched.add("cartographie")
    state.update_fow()
    assert state.visibility == sum(1 << i for i in far)
    assert state.get_kingdom_visibility(0) == state.visibility
    state.kingdoms[0].researched.add("navigation")
    state.update_fow()
    horizon = Movement.get_tiles_in_range(state.map, tile_id, 3) | {tile_id}
    assert horizon != far
    assert state.visibility == sum(1 << i for i in horizon)


def test_astronomy_requires_navigation_and_adds_to_writing(state):
    kingdom = state.kingdoms[0]
    state.cities = [City("Ville", 0, 0, state)]
    kingdom.researched |= {"cartographie", "ecriture"}
    assert not Research.start(kingdom, "astronomie")
    kingdom.researched.add("navigation")
    assert Research.start(kingdom, "astronomie")
    kingdom.research_progress = TECH_TREE["astronomie"].cost - 1
    assert Research.update(state) == [(0, "astronomie")]
    assert Research.science_per_turn(state, 0) == pytest.approx(BASE_SCIENCE * 1.35)
