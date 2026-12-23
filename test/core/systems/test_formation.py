"""Tests de la phalange : conditions et refus, ce qu'elle hérite des soldats, combat, sauvegarde."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.actions import SoldiersGathered, UnitRemoved, UnitSpawned
from core.game_engine import GameEngine
from core.game_state import GameState
from core.persistence import load_game, save_game
from core.systems.combat import Combat
from core.systems.economy import Economy
from world.unit import Phalanx, Soldier, UnitType

W = 7
CENTER, NORTH, SOUTH, EAST, WEST = 24, 17, 31, 25, 23


@pytest.fixture
def engine():
    """Carré de 7 × 7, mer sur la première ligne ; le joueur connaît la phalange."""
    state = make_state(make_grid_map(W, W, water=set(range(W))), ai_kingdoms=1)
    state.get_kingdom(0).researched |= {"forge", "phalange"}
    return GameEngine(state)


def soldiers(engine, *tiles, owner=0):
    return [engine.spawn_unit(UnitType.SOLDIER, tile, owner) for tile in tiles]


def test_three_soldiers_become_one_unit(engine):
    trio = soldiers(engine, CENTER, NORTH, WEST)
    trio[1].hp, trio[2].turns_without_supply = 40, 2
    upkeep = Economy.upkeep_by_kingdom(engine.state)[0]
    actions = []
    engine.on_action = actions.append
    phalanx = engine.form_phalanx(trio, 0)
    assert engine.state.units == [phalanx] and phalanx.tile_id == CENTER
    assert not engine.state.map.tiles[NORTH].units
    assert phalanx.hp == 2 * Soldier.BASE_HP + 40  # aucun soin
    assert Economy.upkeep_by_kingdom(engine.state)[0] == upkeep
    assert not phalanx.can_move() and phalanx.has_attacked
    assert phalanx.turns_without_supply == 2
    assert [type(a) for a in actions] == [SoldiersGathered, *[UnitRemoved] * 3, UnitSpawned]


def test_one_soldier_calls_the_fittest_of_its_neighbours(engine):
    pivot, hurt, fit, guard = soldiers(engine, CENTER, NORTH, WEST, EAST)
    add_city(engine.state, 0, EAST)
    hurt.hp = 10
    plan = engine.phalanx_plan([pivot], 0)
    assert plan.soldiers == (pivot, fit, hurt)  # la garnison reste à son poste
    assert (plan.hp, plan.upkeep) == (2 * Soldier.BASE_HP + 10, 3)
    engine.form_phalanx([pivot], 0)
    assert guard in engine.state.units


def test_the_middle_one_gives_the_tile_unless_another_is_asked_and_can(engine):
    trio = soldiers(engine, WEST, CENTER, EAST)
    assert engine.phalanx_plan(trio, 0).soldiers[0] is trio[1]
    assert engine.phalanx_plan(trio, 0, trio[2]).soldiers[0] is trio[1]


def refuse(engine, units, reason, owner=0):
    count = len(engine.state.units)
    assert reason in engine.phalanx_plan(units, owner).error
    assert engine.form_phalanx(units, owner) is None
    assert len(engine.state.units) == count


def test_refusals_tell_why_and_change_nothing(engine):
    trio = soldiers(engine, CENTER, NORTH, WEST)
    kingdom = engine.state.get_kingdom(0)
    kingdom.researched.remove("phalange")
    refuse(engine, trio, "technologie Phalange")
    kingdom.researched.add("phalange")
    refuse(engine, trio[:2], "exactement 3")
    refuse(engine, [*trio, *soldiers(engine, EAST)], "exactement 3")
    refuse(engine, [trio[0], trio[1], *soldiers(engine, 47)], "toucher les deux autres")
    archer = engine.spawn_unit(UnitType.ARCHER, SOUTH, 0)
    refuse(engine, [trio[0], trio[1], archer], "Seuls des soldats")
    refuse(engine, [archer], "Seuls des soldats")
    refuse(engine, [engine.state.units[-2]], "2 autres soldats")
    trio[1].has_moved = True
    refuse(engine, trio, "déjà agi")


def test_foreign_soldiers_do_not_join(engine):
    pivot, *_ = soldiers(engine, CENTER, NORTH)
    foreign = soldiers(engine, WEST, owner=1)[0]
    refuse(engine, [pivot], "2 autres soldats")
    refuse(engine, [pivot, engine.state.units[1], foreign], "pas à vous")


def test_neither_at_sea_nor_on_the_march(engine):
    trio = soldiers(engine, 2 + W, 3 + W, 4 + W)
    engine.move_unit(trio[0], 2)
    trio[0].has_moved = trio[0].has_attacked = False
    refuse(engine, trio, "sur l'eau")
    land = soldiers(engine, CENTER, SOUTH, EAST)
    engine.state.orders[land[1].id] = object()
    refuse(engine, land, "ordre de marche")
    refuse(engine, [land[0]], "ordre de marche")


def test_a_phalanx_is_not_for_sale(engine):
    city = add_city(engine.state, 0, CENTER, [EAST])
    city.stock.update(gold=1000, iron=1000)
    assert engine.buy_unit(UnitType.PHALANX, EAST, 0) is None
    assert city.stock["iron"] == 1000


def test_disbanding_one_returns_no_more_than_its_soldiers(engine):
    add_city(engine.state, 0, CENTER, [NORTH, WEST])
    trio = soldiers(engine, CENTER, NORTH, WEST)
    apart = engine.disband_plan(trio, 0)
    phalanx = engine.form_phalanx(trio, 0)
    phalanx.has_moved = phalanx.has_attacked = False
    together = engine.disband_plan([phalanx], 0)
    assert (together.upkeep, together.materials) == (apart.upkeep, apart.materials)


def _exchange(engine, attacker_type, defender_type, attackers=1):
    """Dégâts reçus par le défenseur et par les attaquants."""
    foe = engine.spawn_unit(defender_type, CENTER, 1)
    units = [engine.spawn_unit(attacker_type, t, 0) for t in (NORTH, WEST, EAST)[:attackers]]
    for unit in units:
        if foe in engine.state.units:
            engine.attack_unit(unit, CENTER)
    dealt = foe.BASE_HP - max(0, foe.hp)
    taken = sum(unit.BASE_HP - max(0, unit.hp) for unit in units)
    for unit in list(engine.state.units):
        engine.remove_unit(unit)
    return dealt, taken


def test_holds_better_but_strikes_less_than_three_soldiers(engine):
    dealt, taken = _exchange(engine, UnitType.PHALANX, UnitType.PHALANX)
    three_dealt, three_taken = _exchange(engine, UnitType.SOLDIER, UnitType.PHALANX, 3)
    assert three_dealt > dealt and three_taken > taken


def test_strengths_and_weaknesses():
    def factor(attacker, defender):
        return Combat.EFFECTIVENESS.get(attacker, {}).get(defender, 1)

    assert factor(UnitType.CAVALRY, UnitType.PHALANX) < 1 < factor(UnitType.PHALANX, UnitType.CAVALRY)
    assert factor(UnitType.ARCHER, UnitType.PHALANX) > 1 and factor(UnitType.ARTILLERY, UnitType.PHALANX) > 1
    assert Phalanx.MAX_DISTANCE < Soldier.MAX_DISTANCE
    assert Soldier.BASE_ATTACK < Phalanx.BASE_ATTACK < 3 * Soldier.BASE_ATTACK


def test_survives_a_save(tmp_path):
    state = GameState(60, 40, seed=1, tile_area=35, log=False)
    engine = GameEngine(state)
    tile = next(t for t in state.map.tiles.values() if not t.is_water())
    phalanx = engine.spawn_unit(UnitType.PHALANX, tile.id, 0)
    phalanx.hp, phalanx.has_moved = 255, True
    state.get_kingdom(0).researched |= {"forge", "phalange"}
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    loaded = load_game(path)
    unit, = loaded.units
    assert unit.unit_type is UnitType.PHALANX and unit.tile_id == tile.id
    assert (unit.hp, unit.upkeep_cost, unit.has_moved) == (255, 3, True)
    assert "phalange" in loaded.get_kingdom(0).researched
