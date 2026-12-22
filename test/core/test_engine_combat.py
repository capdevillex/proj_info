"""Tests des effets du combat et de la logistique dans core/game_engine.py"""
import pytest
from world.unit import Soldier, Baby
from core.game_engine import GameEngine
from helpers import make_linear_map, MockGameState


class EngineState(MockGameState):
    """MockGameState complété du strict nécessaire pour GameEngine."""

    def __init__(self, map_):
        super().__init__(map_)
        self.turn = 0

    def update_fow(self):
        pass


@pytest.fixture
def engine():
    return GameEngine(EngineState(make_linear_map(5)))


def place(engine, cls, tile_id, owner, hp=None):
    """Pose une unité sur la carte, avec des PV éventuellement réduits."""
    unit = cls(tile_id=tile_id, owner=owner)
    if hp is not None:
        unit.hp = hp
    engine.state.map.tiles[tile_id].add_unit(unit)
    engine.state.units.append(unit)
    return unit


class TestAttackUnit:
    def test_killed_defender_is_removed(self, engine):
        atk = place(engine, Soldier, 0, owner=0)
        dfn = place(engine, Soldier, 1, owner=1, hp=1)
        engine.attack_unit(atk, 1)
        assert engine.state.units == [atk]
        assert not engine.state.map.tiles[1].has_units()
        assert dfn.hp <= 0

    def test_attacker_killed_by_counter_is_removed(self, engine):
        atk = place(engine, Soldier, 0, owner=0, hp=1)
        dfn = place(engine, Baby, 1, owner=1)
        result = engine.attack_unit(atk, 1)
        assert result["attacker_killed"] is True
        assert engine.state.units == [dfn]
        assert not engine.state.map.tiles[0].has_units()

    def test_refused_attack_removes_nobody(self, engine):
        atk = place(engine, Soldier, 0, owner=0)
        assert engine.attack_unit(atk, 1)["success"] is False
        assert engine.state.units == [atk]
