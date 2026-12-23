"""Tests des soins en ville et des réparations au port."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.actions import UnitsHealed
from core.game_engine import GameEngine
from core.relations import Status
from core.systems.healing import planned_healing
from world.construction import Port
from world.unit import UnitType

RATE = gc.HEALING_RATIO


@pytest.fixture
def engine():
    """Ligne de 14 tuiles : ville du joueur sur 0-2, mer en 3-4, ville étrangère sur 8-10."""
    state = make_state(make_grid_map(14, 1, water={3, 4}), ai_kingdoms=1)
    add_city(state, 0, 1, [0, 2])
    add_city(state, 1, 9, [8, 10])
    for city in state.cities:
        city.stock.update(food=20, gold=20)
    return GameEngine(state)


def wounded(engine, tile_id, unit_type=UnitType.SOLDIER, owner=0, share=0.5):
    unit = engine.spawn_unit(unit_type, tile_id, owner)
    unit.hp = share * unit.BASE_HP
    return unit


def test_units_heal_at_home_only(engine):
    home, plane, away = wounded(engine, 1), wounded(engine, 2, UnitType.PLANE), wounded(engine, 6)
    actions = []
    engine.on_action = actions.append
    assert planned_healing(engine.state, home).amount == RATE * home.BASE_HP
    engine.end_turn()
    assert home.hp == (0.5 + RATE) * home.BASE_HP and plane.hp == (0.5 + RATE) * plane.BASE_HP
    assert away.hp == 0.5 * away.BASE_HP
    healed = [a for a in actions if isinstance(a, UnitsHealed)]
    assert [unit for unit, _ in healed[0].healed] == [home, plane]


def test_never_above_full_health(engine):
    unit = wounded(engine, 1, share=0.99)
    engine.end_turn()
    assert unit.hp == unit.BASE_HP
    assert planned_healing(engine.state, unit) == (0, None, True)


def test_boats_need_a_port(engine):
    boat = wounded(engine, 3, UnitType.BOAT)
    land = wounded(engine, 1)
    assert "port" in planned_healing(engine.state, boat).refusal
    engine.state.map.tiles[2].constructions.append(Port(engine.state.map.tiles[2]))
    assert planned_healing(engine.state, boat).amount == RATE * boat.BASE_HP
    assert planned_healing(engine.state, land).amount > 0  # le port ne change rien pour elle
    boat.tile_id = 4
    assert not planned_healing(engine.state, boat).sheltered


def test_embarked_troops_are_not_boats(engine):
    engine.state.map.tiles[2].constructions.append(Port(engine.state.map.tiles[2]))
    swimmer = wounded(engine, 1)
    swimmer.tile_id = 3
    assert not planned_healing(engine.state, swimmer).sheltered


def test_a_fight_prevents_healing_until_the_next_turn(engine):
    garrison, attacker = wounded(engine, 1), wounded(engine, 0, owner=1, share=1)
    assert engine.attack_unit(attacker, 1)["success"]
    hp = garrison.hp
    assert attacker.has_fought and "combattu" in planned_healing(engine.state, garrison).refusal
    engine.end_turn()
    assert garrison.hp == hp
    engine.end_turn()
    assert garrison.hp > hp


def test_a_starving_city_or_unpaid_army_gets_nothing(engine):
    unit = wounded(engine, 1)
    city = engine.state.cities[0]
    city.stock["food"] = 0
    assert city.name in planned_healing(engine.state, unit).refusal
    city.stock.update(food=20, gold=0)
    for tile_id in (0, 2):
        wounded(engine, tile_id, UnitType.PLANE)
    engine.end_turn()
    assert engine.economy.unpaid == {0} and unit.hp < 0.5 * unit.BASE_HP


def test_allies_share_their_cities(engine):
    guest = wounded(engine, 8)
    assert not planned_healing(engine.state, guest).sheltered
    engine.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    assert not planned_healing(engine.state, guest).sheltered
    engine.state.diplomacy.edit(0, 1).status = Status.ALLIANCE
    assert planned_healing(engine.state, guest).amount > 0
