"""Tests du banc d'essai sur une petite carte fictive."""
import math
import random

import pytest

import tools.ai_arena as arena_module
from ai_helpers import make_grid_map, make_state
from tools.ai_arena import (
    Arena, estimate, format_result, game_shares, load_map, make_controller, parse_seeds, parse_spec, play_game,
    solo_race, verdict,
)
from core.map_size import MapSize
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import Soldier


def small_map(*_):
    map_ = make_grid_map(12, 8)
    for tile in map_.tiles.values():
        tile.resource = [Resource.FOOD2, Resource.WOOD1, Resource.STONE1, Resource.NONE][tile.id % 4]
    return map_


@pytest.fixture
def fake_map(monkeypatch):
    monkeypatch.setattr(arena_module, "load_map", small_map)


def test_parse_seeds():
    assert parse_seeds("0-3,7,10-11") == [0, 1, 2, 3, 7, 10, 11]


@pytest.mark.parametrize("spec, expected", [
    ("basic", (None, "basic", {})),
    ("utility:agressif", (None, "utility", {"profile": "agressif"})),
    ("utility:agressif,spacing=4", (None, "utility", {"profile": "agressif", "spacing": 4})),
    ("/tmp/x.py:MonIA:aggression=0.8", ("/tmp/x.py", "MonIA", {"aggression": 0.8})),
])
def test_parse_spec(spec, expected):
    assert parse_spec(spec) == expected


def test_controller_from_a_file(tmp_path):
    path = tmp_path / "externe.py"
    path.write_text("from core.ai.basic_ai import BasicAI\nclass Externe(BasicAI):\n    pass\n")
    ai = make_controller(f"{path}:Externe:aggression=1", Kingdom(3, "IA", (0, 0, 0)), random.Random(0))
    assert type(ai).__name__ == "Externe"
    assert (ai.kingdom_id, ai.params["aggression"]) == (3, 1)


def test_unknown_ai_is_rejected():
    with pytest.raises(ValueError):
        make_controller("inconnue", Kingdom(1, "IA", (0, 0, 0)), random.Random(0))


def test_estimate_narrows_with_more_seeds():
    few, many = estimate([0.4, 0.6]), estimate([0.4, 0.6] * 20)
    assert few.mean == many.mean == pytest.approx(0.5)
    assert few.margin > many.margin > 0
    assert estimate([0.7]).margin == math.inf


def test_verdict_needs_significance():
    assert verdict({"part": estimate([0.9, 0.1])}, 0.5) == "non significatif"
    assert verdict({"part": estimate([0.8, 0.82, 0.81])}, 0.5) == "supérieur"
    assert verdict({"part": estimate([0.2, 0.18, 0.19])}, 0.5) == "inférieur"


def test_shares_follow_points_unless_someone_won():
    game = {"vainqueur": None, "royaumes": [{"points": 30}, {"points": 10}, {"points": 30}, {"points": 10}]}
    assert game_shares(game, (0, 1, 0, 1), 2) == [0.75, 0.25]
    assert game_shares({**game, "vainqueur": 1}, (0, 1, 0, 1), 2) == [0.0, 1.0]


def test_games_are_reproducible(fake_map):
    games = [play_game(["basic", "basic"], 3, 20, 1, None) for _ in range(2)]
    for game in games:
        assert game["erreurs"] == 0
        del game["temps"]
    assert games[0] == games[1]
    assert all(kingdom["villes"] for kingdom in games[0]["royaumes"])


def test_power_is_counted_in_soldiers():
    """Quelles que soient les statistiques du jeu, un soldat en pleine forme vaut 1."""
    state = make_state(make_grid_map(3, 3))
    state.units = [Soldier(0, 0), Soldier(1, 0)]
    state.units[1].hp /= 2
    assert arena_module.measure(state, 0, 0)["puissance"] == pytest.approx(1.5)


def test_identical_ais_are_exactly_even(fake_map):
    """Les rotations annulent l'avantage du terrain."""
    with Arena(turns=12, copies=1, city_states=0, jobs=1) as arena:
        rows = arena.meet(["basic", "basic"], [1, 2])["concurrents"]
    assert [row["part"].mean for row in rows] == [pytest.approx(0.5), pytest.approx(0.5)]


def test_solo_race_stops_at_the_horizon(fake_map):
    assert solo_race("basic", 1, 1, 5, None) == 5


def test_map_is_generated_once(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(arena_module, "Map", lambda *a, **k: calls.append(a) or {"carte": a[2]})
    assert load_map(7, tmp_path) == load_map(7, tmp_path) == {"carte": 7}
    assert len(calls) == 1


def test_a_meeting_with_errors_is_void(fake_map, tmp_path):
    """Une IA qui plante perd ses tours : sa défaite ne doit pas passer pour un résultat."""
    path = tmp_path / "fautive.py"
    path.write_text(
        "from core.ai.basic_ai import BasicAI\n"
        "class Fautive(BasicAI):\n    def play_turn(self, state, engine):\n        raise RuntimeError('panne')\n"
    )
    with Arena(turns=3, copies=1, city_states=0, jobs=1) as arena:
        text = format_result(arena.meet(["basic", f"{path}:Fautive"], [1]))
    assert "NUL (erreurs)" in text and "panne" in text
    assert "supérieur" not in text


@pytest.mark.parametrize("seed", [2, 5])
def test_a_reloaded_map_plays_like_a_new_one(tmp_path, seed):
    """Une carte relue du cache parcourt ses voisins comme une carte neuve : même partie."""
    fresh = load_map(seed, tmp_path, MapSize.MEDIUM)
    cached = load_map(seed, tmp_path, MapSize.MEDIUM)
    assert fresh is not cached
    assert [list(t.neighbors) for t in fresh.tiles.values()] == [list(t.neighbors) for t in cached.tiles.values()]

    games = [play_game(["utility", "basic"], seed, 15, 1, tmp_path, map_size=MapSize.MEDIUM) for _ in range(2)]
    for game in games:
        del game["temps"]
    assert games[0] == games[1]
