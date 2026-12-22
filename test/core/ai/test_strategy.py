"""Tests du raisonnement stratégique : phases, poids de décision et recherche."""
import dataclasses

import pytest

from core.ai.strategy import (
    LATE_GOLD_INCOME, LATE_TECHS, Phase, Situation, adapt_params, choose_technology, phase_of,
)
from core.systems.research import Research
from world.kingdom import Kingdom
from world.technology import TECH_TREE

BASE = {"aggression": 0.5, "exploration": 0.5, "expansion": 0.5, "defense": 0.5}
SITUATION = Situation(
    cities=3, city_target=6, can_expand=True, gold_income=10, techs=1,
    army_power=50, enemy_power=50, threatened=0.0,
)


def situation(**changes):
    return dataclasses.replace(SITUATION, **changes)


@pytest.mark.parametrize("changes, phase", [
    ({}, Phase.EARLY),
    ({"cities": 6}, Phase.MID),
    ({"can_expand": False}, Phase.MID),
    ({"cities": 1, "can_expand": False}, Phase.EARLY),
    ({"gold_income": LATE_GOLD_INCOME}, Phase.LATE),
    ({"techs": LATE_TECHS}, Phase.LATE),
])
def test_phase_follows_the_state_of_the_kingdom(changes, phase):
    assert phase_of(situation(**changes)) is phase


def test_phases_shift_priorities():
    early, late = (adapt_params(BASE, SITUATION, p) for p in (Phase.EARLY, Phase.LATE))
    assert early["expansion"] > late["expansion"]
    assert early["aggression"] < late["aggression"]


def test_military_advantage_raises_aggression():
    even = adapt_params(BASE, SITUATION, Phase.MID)
    strong = adapt_params(BASE, situation(army_power=200), Phase.MID)
    weak = adapt_params(BASE, situation(army_power=10), Phase.MID)
    assert weak["aggression"] < even["aggression"] < strong["aggression"]
    assert weak["defense"] > even["defense"]


def test_threat_raises_defense_and_params_stay_bounded():
    calm = adapt_params(BASE, SITUATION, Phase.MID)
    threatened = adapt_params(BASE, situation(threatened=1.0), Phase.MID)
    assert threatened["defense"] > calm["defense"]
    extreme = adapt_params({k: 1.0 for k in BASE}, situation(threatened=1.0, army_power=999), Phase.LATE)
    assert all(0 <= value <= 1 for value in extreme.values())


def test_whole_tree_gets_researched():
    kingdom = Kingdom(1, "IA", (0, 0, 0))
    for _ in TECH_TREE:
        tech_id = choose_technology(kingdom, Phase.MID, BASE)
        assert Research.can_research(kingdom, tech_id)
        kingdom.researched.add(tech_id)
    assert choose_technology(kingdom, Phase.MID, BASE) is None


def test_choice_depends_on_phase():
    kingdom = Kingdom(1, "IA", (0, 0, 0))
    assert TECH_TREE[choose_technology(kingdom, Phase.EARLY, BASE)].branch == "Économie"
    warlike = {**BASE, "aggression": 1.0}
    assert TECH_TREE[choose_technology(kingdom, Phase.LATE, warlike)].branch == "Militaire"
