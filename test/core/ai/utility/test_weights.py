"""Tests des poids et des profils."""
import pytest

from core.ai.utility.weights import DEFAULT_PROFILE, WEIGHTS, load_profiles, resolve

PROFILES = load_profiles()


@pytest.mark.parametrize("name", PROFILES)
def test_profiles_hold_known_weights_within_bounds(name):
    profile = PROFILES[name]
    assert profile["description"]
    assert not profile["style"].keys() & profile["regle"].keys()
    for key, value in {**profile["style"], **profile["regle"]}.items():
        assert WEIGHTS[key].low <= value <= WEIGHTS[key].high
        assert not WEIGHTS[key].integer or value == int(value)


def test_defaults_are_within_bounds():
    assert all(w.low <= w.default <= w.high for w in WEIGHTS.values())


def test_resolution_order():
    style = PROFILES["agressif"]["style"]
    weights = resolve({"profile": "agressif", "spacing": 5, "strategy": "utility"})
    assert set(weights) == set(WEIGHTS)
    assert weights["army_share"] == style["army_share"]
    assert weights["spacing"] == 5


def test_unknown_profile_falls_back():
    assert resolve({"profile": "disparu"}) == resolve({"profile": DEFAULT_PROFILE}) == resolve({})
