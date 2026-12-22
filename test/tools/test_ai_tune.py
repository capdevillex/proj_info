"""Tests du réglage automatique des poids."""
import random

from core.ai.utility.weights import WEIGHTS
from tools.ai_tune import evolve, mutate


def test_mutations_stay_within_bounds():
    rng = random.Random(0)
    weights = {}
    for _ in range(200):
        weights = mutate(weights, list(WEIGHTS), rng)
        for name, value in weights.items():
            assert WEIGHTS[name].low <= value <= WEIGHTS[name].high
            assert not WEIGHTS[name].integer or isinstance(value, int)


def test_evolution_improves_a_simple_objective():
    def fitness(weights, seeds):
        return [-abs(weights.get("tile_bias", 1.0) - 3.0)] * len(seeds)

    best = evolve({}, ["tile_bias", "colon_bias"], fitness, range(8), 6, 10, random.Random(0))
    assert abs(best["tile_bias"] - 3.0) < 0.5
