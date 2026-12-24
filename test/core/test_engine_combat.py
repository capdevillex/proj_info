"""Tests des effets du combat et de la logistique dans core/game_engine.py"""
import pytest
from world.biome import Biome
from world.city import City
from world.unit import UnitType, Soldier, Baby, Artillery
from core.game_engine import GameEngine
from core.history import History
from core.journal import Journal
from core.relations import DiplomacyState, Status
from core.systems.logistics import Logistics
from helpers import make_linear_map, MockGameState


class EngineState(MockGameState):
    """MockGameState complété du strict nécessaire pour GameEngine."""

    def __init__(self, map_):
        super().__init__(map_)
        self.turn = 0
        self.turn_order = self.human_ids = [0]
        self.settled_kingdoms = set()
        self.kingdoms = []
        self.diplomacy = DiplomacyState(default=Status.WAR)
        self.history = History()
        self.journal = Journal()
        self.orders = {}
        self.visibility = 0

    def get_kingdom(self, kingdom_id):
        return None

    def set_current_player(self, kingdom_id):
        self.current_player = kingdom_id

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

    def test_splash_victims_are_removed(self, engine):
        atk = place(engine, Artillery, 0, owner=0)
        place(engine, Soldier, 2, owner=1, hp=1)
        place(engine, Soldier, 3, owner=1, hp=1)
        survivor = place(engine, Soldier, 1, owner=1)
        engine.attack_unit(atk, 2)
        assert engine.state.units == [atk, survivor]
        assert not engine.state.map.tiles[3].has_units()

    def test_refused_attack_removes_nobody(self, engine):
        atk = place(engine, Soldier, 0, owner=0)
        assert engine.attack_unit(atk, 1)["success"] is False
        assert engine.state.units == [atk]


class TestBoatAndPlane:
    """Parcours complet apparition → déplacement → attaque via le moteur."""

    def test_boat(self, engine):
        tiles = engine.state.map.tiles
        for tile_id in (0, 1, 2):
            tiles[tile_id].biome = Biome.WATER
        assert engine.spawn_unit(UnitType.BOAT, 4) is None  # pas sur la terre
        boat = engine.spawn_unit(UnitType.BOAT, 0)
        target = place(engine, Soldier, 3, owner=1)
        assert engine.move_unit(boat, 2) is True
        result = engine.attack_unit(boat, 3)
        assert result["success"] is True
        assert target.hp < Soldier.BASE_HP

    def test_plane(self, engine):
        engine.state.map.tiles[1].biome = Biome.WATER
        plane = engine.spawn_unit(UnitType.PLANE, 0)
        target = place(engine, Soldier, 4, owner=1)
        assert engine.move_unit(plane, 2) is True
        result = engine.attack_unit(plane, 4)
        assert result["success"] is True
        assert target.hp < Soldier.BASE_HP
        assert result["counter_damage"] == 0  # hors de portée du soldat


class TestAttrition:
    def test_end_turn_removes_starved_unit(self):
        # Assez loin pour que l'extension automatique de la ville n'y change rien
        engine = GameEngine(EngineState(make_linear_map(20)))
        engine.state.cities.append(City("Ville", 0, 0, engine.state))
        starving = place(engine, Soldier, 19, owner=0, hp=1)
        fed = place(engine, Soldier, 1, owner=0, hp=1)
        for _ in range(Logistics.GRACE_TURNS):
            engine.end_turn()
        assert starving in engine.state.units
        engine.end_turn()
        assert engine.state.units == [fed]
        assert not engine.state.map.tiles[19].has_units()

    def test_no_attrition_before_first_city(self, engine):
        unit = place(engine, Soldier, 4, owner=0)
        for _ in range(10):
            engine.end_turn()
        assert unit.hp == Soldier.BASE_HP
