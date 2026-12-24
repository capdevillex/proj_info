"""IA neuronale : réseau, encodage, légalité des actions, déterminisme, fichiers et repli."""
import random

import numpy as np
import pytest

from ai_helpers import make_grid_map, make_state
from core.ai import factory
from core.ai.neural import NeuralAI, features, network
from core.ai.utility import UtilityAI
from core.game_engine import GameEngine
from core.game_state import GameState
from core.new_game import Difficulty, GameSettings, add_kingdoms
from core.persistence import load_game, save_game
from world.resources import Resource


def rich_map():
    map_ = make_grid_map(12, 10, water={5, 17, 29})
    for tile in map_.tiles.values():
        tile.resource = [Resource.FOOD2, Resource.WOOD1, Resource.STONE1, Resource.NONE, Resource.GOLD1][tile.id % 5]
    return map_


def neural_game(seed=1, model=None, model_class=NeuralAI):
    """Partie de deux royaumes neuronaux, chacun parti d'un colon."""
    random.seed(seed)
    from world.city import City
    from world.unit import Unit

    Unit._unit_counter, City._next_id = 0, 0
    state = make_state(rich_map(), ai_kingdoms=2)
    engine = GameEngine(state)
    for kingdom, tile_id in zip((1, 2), (0, 119)):
        engine.spawn_unit(__import__("world.unit").unit.UnitType.COLON, tile_id, owner=kingdom)
        state.player_resources[kingdom].update({"gold": 300, "wood": 20, "stone": 20, "iron": 20, "food": 20})
        engine.register_ai(model_class(kingdom, {}, rng=random.Random(seed), model=model or network.Network.random(3)))
    return state, engine


def snapshot(state):
    return (
        sorted((u.owner, u.unit_type.name, u.tile_id, round(u.hp, 3)) for u in state.units),
        sorted((c.owner, c.center_tile_id, c.population, sorted(c.tile_ids)) for c in state.cities),
        {k: dict(v) for k, v in state.player_resources.items()},
    )


def test_network_scores_each_action():
    net = network.Network.random(0)
    for family in features.FAMILIES:
        x = np.random.default_rng(0).standard_normal((4, features.input_size(family))).astype(np.float32)
        scores = net.scores(family, x)
        assert scores.shape == (4,) and np.isfinite(scores).all()
        assert net.best(family, x) == int(np.argmax(np.round(scores, 5)))


def test_wrong_weights_are_rejected():
    with pytest.raises(ValueError):
        network.Network(np.zeros(3))
    with pytest.raises(ValueError):
        network.Network(np.full(network.size(), np.nan))


def test_encoding_places_and_bounds_values():
    situation = features.global_vector({name: 0.5 for name in features.GLOBAL})
    x = features.encode("diplo", situation, {"war": 1.0, "ratio": 99.0})
    assert x.shape == (features.input_size("diplo"),)
    assert x[len(features.GLOBAL) + features.ACTIONS["diplo"].index("war")] == 1.0
    assert x.max() == 5.0
    with pytest.raises(KeyError):
        features.encode("diplo", situation, {"inconnu": 1.0})


def test_save_and_load(tmp_path):
    path = tmp_path / "poids.npz"
    net = network.Network.random(7)
    net.save(path, origine="test")
    assert np.array_equal(network.load(path).theta, net.theta)
    assert path.stat().st_size < 1_000_000


def test_unusable_files_load_as_nothing(tmp_path, monkeypatch):
    assert network.load(tmp_path / "absent.npz") is None
    broken = tmp_path / "abime.npz"
    broken.write_bytes(b"ceci n'est pas un npz")
    assert network.load(broken) is None
    old = tmp_path / "ancien.npz"
    monkeypatch.setattr(network, "FEATURE_VERSION", 999)
    network.Network.random(0).save(old)
    monkeypatch.undo()
    assert network.load(old) is None


def test_shipped_weights_are_usable():
    assert network.load(network.WEIGHTS_PATH) is not None
    assert network.WEIGHTS_PATH.stat().st_size < 1_000_000


def test_without_weights_the_default_ai_plays(monkeypatch):
    state = make_state(make_grid_map(4, 4), ai_kingdoms=1, strategy="neural")
    kingdom = state.get_kingdom(1)
    assert type(factory.create_ai(kingdom)) is NeuralAI
    monkeypatch.setattr(factory, "default_network", lambda: None)
    assert type(factory.create_ai(kingdom)) is UtilityAI


class Explorer(NeuralAI):
    """Choisit au hasard parmi les actions offertes et note celles que le moteur refuse."""

    refused: list = []

    def choose(self, family, choices):
        picked = self.rng.choice(choices)
        run = picked.run

        def checked():
            done = run()
            if not done:
                type(self).refused.append((family, picked.tag))
            return done

        return picked._replace(run=checked)


@pytest.mark.parametrize("seed", range(4))
def test_offered_actions_are_legal(seed, capfd):
    Explorer.refused = []
    state, engine = neural_game(seed, model_class=Explorer)
    for _ in range(40):
        engine.end_turn()
    assert "Traceback" not in capfd.readouterr().err
    assert state.cities
    # Ces actions-là sont vérifiées avant d'être proposées
    strict = {("diplo", "war"), ("diplo", "gift"), ("unit", "strike")}
    assert not [r for r in Explorer.refused if r in strict or r[0] == "research"]
    assert all(v >= 0 for stock in state.player_resources.values() for v in stock.values())


def test_games_are_deterministic(capfd):
    results = []
    for _ in range(2):
        state, engine = neural_game(5)
        for _ in range(30):
            engine.end_turn()
        results.append(snapshot(state))
    assert results[0] == results[1]
    assert "Traceback" not in capfd.readouterr().err


def test_the_network_decides(capfd):
    """Deux réseaux différents ne jouent pas la même partie."""
    results = []
    for seed in (1, 2):
        state, engine = neural_game(5, model=network.Network.random(seed))
        for _ in range(30):
            engine.end_turn()
        results.append(snapshot(state))
    assert results[0] != results[1]


def test_neural_level_survives_a_reload(tmp_path):
    state = GameState(60, 40, 7, tile_area=35, log=False)
    add_kingdoms(state, GameSettings(ai_kingdoms=2, difficulty=Difficulty.NEURAL))
    path = str(tmp_path / "partie.json")
    save_game(state, path)
    loaded = load_game(path)
    assert GameSettings.from_state(loaded).difficulty is Difficulty.NEURAL
    engine = GameEngine(loaded)
    factory.register_controllers(engine)
    assert [type(ai) for ai in engine._ai_controllers.values()] == [NeuralAI, NeuralAI]
