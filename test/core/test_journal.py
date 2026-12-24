"""Pertes annoncées et journal de tour (core/journal.py, ui/journal_content.py)."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.journal import COMBAT, FAMINE, NEWS, SUPPLY, Entry, Journal
from core.persistence import load_game, save_game
from core.systems.logistics import Logistics
from ui.journal_content import entry_text, loss_summaries
from world.unit import UnitType


@pytest.fixture
def engine():
    state = make_state(make_grid_map(20, 1), ai_kingdoms=1)
    add_city(state, 0, 1, [0, 2])
    add_city(state, 1, 18, [17, 19])
    return GameEngine(state)


def losses(engine, owner=0):
    return [(e.kind, e.subject, e.tile_id) for e in engine.take_losses(owner)]


def test_a_unit_killed_by_an_enemy_is_reported_to_its_owner(engine):
    victim = engine.spawn_unit(UnitType.SOLDIER, 8, owner=0)
    victim.hp = 1
    attacker = engine.spawn_unit(UnitType.SOLDIER, 9, owner=1)
    assert engine.attack_unit(attacker, 8)["defender_killed"]
    assert losses(engine) == [(COMBAT, "SOLDIER", 8)]
    assert losses(engine) == []  # annoncée une seule fois
    assert len(engine.state.journal.of(0)) == 1  # mais gardée
    assert engine.state.journal.of(1) == []  # les IA n'ont pas de journal


def test_a_unit_killed_by_the_riposte_is_reported(engine):
    attacker = engine.spawn_unit(UnitType.SOLDIER, 8, owner=0)
    attacker.hp = 1
    engine.spawn_unit(UnitType.SOLDIER, 9, owner=1)
    assert engine.attack_unit(attacker, 9)["attacker_killed"]
    assert losses(engine) == [(COMBAT, "SOLDIER", 8)]


def test_a_unit_starved_of_supply_is_reported(engine):
    unit = engine.spawn_unit(UnitType.SOLDIER, 10, owner=0)
    unit.hp, unit.turns_without_supply = 1, Logistics.GRACE_TURNS
    engine.end_turn()
    assert unit not in engine.state.units
    assert losses(engine) == [(SUPPLY, "SOLDIER", 10)]


def test_a_famine_is_reported(engine):
    city = engine.state.cities[0]
    city.population = 50
    city.stock["food"] = 0
    engine.end_turn()
    assert city.population == 49
    assert (FAMINE, city.name, 1) in losses(engine)


def test_a_fallen_city_is_in_the_journal_with_its_place(engine):
    city = engine.state.cities[0]
    engine.spawn_unit(UnitType.SOLDIER, 1, owner=1)
    engine._occupy(city, 1)
    engine.state.turn += 1
    engine._settle_occupations(1)
    last = engine.state.journal.of(0)[-1]
    assert last.kind == NEWS and "tombée" in last.subject and last.tile_id == 1


def test_the_journal_is_bounded():
    log = Journal()
    for turn in range(gc.JOURNAL_MAX_ENTRIES + 5):
        log.add(0, Entry(turn, NEWS, "info", "x"))
    assert len(log.of(0)) == gc.JOURNAL_MAX_ENTRIES and log.of(0)[0].turn == 5


def test_the_journal_survives_a_save(tmp_path):
    state = make_state(make_grid_map(3, 1))
    state.journal.add(0, Entry(4, COMBAT, "danger", "ARCHER", 2, False))
    assert Journal.deserialize(state.journal.serialize()) == state.journal
    assert Journal.deserialize(None) == Journal()


def test_many_losses_are_summed_up():
    entries = [Entry(1, COMBAT, "danger", "SOLDIER", 1), Entry(1, COMBAT, "danger", "SOLDIER", 2),
               Entry(1, COMBAT, "danger", "ARCHER", 3), Entry(1, FAMINE, "danger", "Nova", 4)]
    assert loss_summaries(entries) == [
        ("3 pertes au combat : Soldat × 2, Archer × 1", "danger"),
        (entry_text(entries[-1]), "danger"),
    ]
    assert loss_summaries([]) == []
