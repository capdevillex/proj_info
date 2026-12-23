"""Les personnages eux-mêmes : candidats, coût, expérience, bonus et sauvegarde."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.characters.model import (
    EXPLORER, GENERAL, GOVERNOR, PRESETS, Character, Roster, candidates, default_settings,
)
from core.systems.combat import Combat
from core.systems.forecast import gold_change
from world.unit import Soldier


def make(**values) -> Character:
    base = dict(id=1, owner=0, name="Livia Varus", gender="f", age=30, seed=4,
                affinity=GOVERNOR, capacity=1, reactivity=1, trait="tresorier")
    return Character(**{**base, **values})


def test_candidates_depend_only_on_the_game_the_kingdom_and_the_period():
    first = candidates(5, 0, 2)
    assert first == candidates(5, 0, 2)
    assert first != candidates(5, 1, 2) and first != candidates(5, 0, 3)
    assert len(first) == gc.CHARACTER_CANDIDATES
    assert len({c.name for c in first}) == len(first)
    assert {c.affinity for c in first} == {GOVERNOR, GENERAL, EXPLORER}
    assert all(c.id < 0 for c in first)


def test_the_more_capable_and_reactive_the_more_expensive():
    modest, gifted = make(), make(capacity=3, reactivity=3)
    assert (modest.price, modest.salary) == (15, 1)
    assert (gifted.price, gifted.salary) == (55, 3)
    assert make(capacity=2).price > modest.price
    assert gifted.group_size > modest.group_size and gifted.actions > modest.actions
    assert gifted.alert_radius > modest.alert_radius


def test_experience_is_slower_outside_the_affinity():
    at_home, away = make(city=0), make(units=[1], affinity=GOVERNOR)
    for character in (at_home, away):
        for _ in range(8):
            character.gain(gc.CHARACTER_TURN_XP)
    assert at_home.level(GOVERNOR) == 1
    assert away.level(GENERAL) == 0 and away.xp[GENERAL] == at_home.xp[GOVERNOR] / 2
    assert not make().gain(100)  # sans poste, rien à exercer


def test_bonuses_come_from_the_trait_in_its_domain_and_from_levels():
    governor = make(city=0)
    assert governor.bonus("gold") == 1
    governor.xp[GOVERNOR] = gc.CHARACTER_LEVELS[1]
    assert governor.bonus("gold") == 3
    governor.city, governor.units = None, [1]  # le trait de gouverneur ne sert plus
    assert governor.bonus("gold") == 0 and governor.bonus("attack") == 0


def test_texts_agree_with_the_gender():
    assert make().title == "Gouverneure" and make().agree("mort", "morte") == "morte"
    assert make(gender="m", affinity=EXPLORER).title == "Explorateur"


def test_presets_cover_every_setting_without_sharing_lists():
    keys = set(default_settings())
    for name in PRESETS:
        settings = default_settings(name)
        assert set(settings) == keys and settings["preset"] == name
    default_settings()["troops"].append("CAVALRY")
    assert default_settings()["troops"] == ["SOLDIER", "ARCHER"]


def test_roster_round_trip_and_old_saves():
    roster = Roster()
    assert Roster.deserialize(None).characters == {} and not roster
    roster.characters[1] = make(city=3, reports=[[1, "done", "x", 4]])
    roster.hired[0], roster.orders[0], roster.next_id = [[0, 2]], ["defend"], 2
    loaded = Roster.deserialize(roster.serialize())
    assert loaded.characters == roster.characters and loaded.next_id == 2
    assert loaded.hired == roster.hired and loaded.ordered(0, "defend")


@pytest.fixture
def state():
    state = make_state(make_grid_map(8, 1), ai_kingdoms=1)
    add_city(state, 0, 1, [0, 2])
    return state


def test_salaries_weigh_on_the_forecast(state):
    before = gold_change(state, 0)
    state.roster.characters[1] = make(city=state.cities[0].id, capacity=2, reactivity=2,
                                      trait="forgeron")
    assert gold_change(state, 0) == before - 2
    state.roster.characters[1].settings["activity"] = "pause"
    assert gold_change(state, 0) == before


def test_a_governor_adds_to_the_production_of_his_city(state):
    city = state.cities[0]
    city.calculate_production(state.map)
    plain = city.production["gold"]
    state.roster.characters[1] = make(city=city.id)
    city.calculate_production(state.map)
    assert city.production["gold"] == plain + 1


def test_a_general_strengthens_only_his_own_units(state):
    attacker, defender = Soldier(tile_id=3, owner=0), Soldier(tile_id=4, owner=1)
    plain = Combat.compute_damage(state, attacker, defender)
    state.roster.characters[1] = make(units=[attacker.id], trait="meneur", affinity=GENERAL)
    assert Combat.compute_damage(state, attacker, defender) > plain
    assert Combat.compute_damage(state, defender, attacker) == pytest.approx(plain)
