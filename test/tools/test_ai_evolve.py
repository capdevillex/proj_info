"""Entraînement de l'IA neuronale : aptitude, croisement, mini-évolution et reprise."""
import argparse
import json

import numpy as np
import pytest

import tools.ai_evolve as evolve_module
from ai_helpers import make_grid_map
from core.ai.neural import network
from world.resources import Resource


def small_map(*_):
    map_ = make_grid_map(12, 8)
    for tile in map_.tiles.values():
        tile.resource = [Resource.FOOD2, Resource.WOOD1, Resource.STONE1, Resource.NONE][tile.id % 4]
    return map_


def game(winner=None, out=(None, None), points=(10.0, 10.0), turns=50):
    return {"vainqueur": winner, "elimines": list(out), "tours": turns,
            "royaumes": [{"points": p} for p in points]}


def test_winning_beats_every_other_outcome():
    fitness = evolve_module.fitness
    best_loss = fitness(game(points=(1000.0, 0.0)), 0, 100)
    assert fitness(game(winner=0, turns=100), 0, 100) > best_loss
    assert fitness(game(winner=0, turns=20), 0, 100) > fitness(game(winner=0, turns=90), 0, 100)
    assert fitness(game(out=(90, None), points=(0.0, 10.0)), 0, 100) < fitness(game(points=(1.0, 99.0)), 0, 100)
    assert fitness(game(points=(30.0, 10.0)), 0, 100) > fitness(game(points=(10.0, 30.0)), 0, 100)
    assert fitness(game(winner=1), 0, 100) < fitness(game(), 0, 100)


def test_breeding_keeps_the_best_unchanged():
    population = [network.Network.random(i).theta for i in range(6)]
    scores = [0.1, 0.9, 0.3, 0.2, 0.8, 0.0]
    rng = np.random.default_rng(0)
    children, sigmas, kept = evolve_module.breed(
        population, [0.1] * 6, scores, evolve_module.scales(population[0]), rng)
    assert len(children) == len(sigmas) == 6
    assert np.array_equal(children[0], population[1]) and np.array_equal(children[1], population[4])
    assert all(not np.array_equal(c, p) for c in children[kept:] for p in population)


def test_setups_are_shared_and_renewed():
    first = evolve_module.setups(0, 0, 8, [], 100)
    assert first == evolve_module.setups(0, 0, 8, [], 100)
    assert {s["seed"] for s in first}.isdisjoint(s["seed"] for s in evolve_module.setups(1, 0, 8, [], 100))
    assert all(s["seed"] < evolve_module.VALIDATION_SEEDS for s in first)


@pytest.fixture
def fake_map(monkeypatch):
    monkeypatch.setattr(evolve_module.arena, "load_map", small_map)


def run(out, generations, start=None):
    evolve_module.evolve(argparse.Namespace(
        out=str(out), depart=start, minutes=5, generations=generations, population=5, parties=2,
        tours=12, tours_max=12, graine=0, jobs=1,
    ))
    with np.load(out / "etat.npz", allow_pickle=False) as data:
        return data["population"].copy()


def test_a_tiny_evolution_saves_and_resumes(fake_map, tmp_path):
    straight = run(tmp_path / "a", 3)
    run(tmp_path / "b", 1)
    resumed = run(tmp_path / "b", 3)
    assert np.array_equal(straight, resumed)
    log = [json.loads(line) for line in (tmp_path / "a" / "journal.jsonl").read_text().splitlines()]
    assert [entry["generation"] for entry in log] == [0, 1, 2]
    assert network.load(tmp_path / "a" / "champion.npz") is not None


def test_duels_swap_seats(fake_map):
    theta = network.Network.random(0).theta
    with evolve_module.pool_of(1) as pool:
        row = evolve_module.duels(pool, theta, "basic", evolve_module.MapSize.MEDIUM, 4, 10, 1)
    assert row["parties"] == 4 and row["erreurs"] == 0
    assert 0 <= row["part"].mean <= 1
