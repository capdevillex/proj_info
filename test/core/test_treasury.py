"""Tests de core/treasury.py : le stock d'un royaume est la somme de ses villes."""
from core.treasury import withdraw_shared
from helpers import MockGameState, MockMap
from world.city import City


def make_state(*woods):
    state = MockGameState(MockMap())
    for i, wood in enumerate(woods):
        city = City("X", 0, i, state)
        city.stock["wood"] = wood
        state.cities.append(city)
    return state


def woods(state):
    return [city.stock["wood"] for city in state.cities]


def test_total_is_the_sum_of_the_cities():
    state = make_state(3, 4)
    assert state.player_resources[0]["wood"] == 7
    assert dict(state.player_resources[0]) == {"food": 0, "wood": 7, "stone": 0, "iron": 0, "gold": 0}


def test_purse_goes_to_the_first_city():
    state = make_state()
    state.player_resources[0]["wood"] = 5
    assert state.player_resources[0]["wood"] == 5
    state.cities.append(City("X", 0, 0, state))
    assert state.player_resources[0]["wood"] == 5
    assert woods(state) == [5]


def test_a_withdrawal_is_shared():
    state = make_state(0, 10, 31)
    assert withdraw_shared(state.cities, "wood", 21) == 0
    assert woods(state) == [0, 5, 15]


def test_a_withdrawal_reports_what_is_missing():
    state = make_state(2, 3)
    assert withdraw_shared(state.cities, "wood", 9) == 4
    assert woods(state) == [0, 0]
