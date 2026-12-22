"""Une sauvegarde d'avant le retrait des marchands se charge, et leur cargaison est rendue.

saves/marchands.json a été écrite par la dernière version du jeu qui en contenait. Le marchand du
royaume 0 va d'Aube à Brume avec 10 bois et 8 pierres. Celui du royaume 1, qui a perdu ses
villes, porte 10 fers et 10 nourritures.
"""
import json
from pathlib import Path

import pytest

from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from core.placement import hop_distances
from core.systems.networks import network_of
from world.unit import Soldier

OLD_SAVE = Path(__file__).parent / "saves" / "marchands.json"


@pytest.fixture
def data():
    return json.loads(OLD_SAVE.read_text(encoding="utf-8"))


@pytest.fixture
def load(data, tmp_path):
    """Charge la sauvegarde, avec les changements faits à `data`."""
    def _load():
        path = tmp_path / "partie.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return load_game(str(path))
    return _load


def stock(state, name):
    city = next(c for c in state.cities if c.name == name)
    return {resource: amount for resource, amount in city.stock.items() if amount}


def test_cargo_goes_to_the_destination():
    state = load_game(str(OLD_SAVE))
    assert [type(unit) for unit in state.units] == [Soldier]
    assert sum(len(tile.units) for tile in state.map.tiles.values()) == 1
    assert stock(state, "Aube") == {"wood": 10, "stone": 8}
    assert stock(state, "Brume") == {"wood": 10, "stone": 8}


def test_kingdom_without_a_city_keeps_the_cargo_in_its_purse():
    state = load_game(str(OLD_SAVE))
    assert dict(state.player_resources[1]) == {"food": 10, "wood": 0, "stone": 0, "iron": 10, "gold": 0}
    assert stock(state, "Corne") == {"food": 10, "iron": 10}  # rien pour le vainqueur


def test_cargo_goes_to_the_nearest_city_when_the_destination_is_lost(data, load):
    data["cities"][1]["owner"] = 2
    tile_id = data["units"][0]["tile_id"] = data["cities"][0]["center_tile_id"]
    data["cities"][3]["owner"] = 0
    state = load()
    distances = hop_distances(state.map, [tile_id])
    assert distances[state.cities[0].center_tile_id] < distances[state.cities[3].center_tile_id]
    assert stock(state, "Aube") == {"wood": 20, "stone": 16}
    assert stock(state, "Brume") == stock(state, "Dune") == {}


def test_what_does_not_fit_is_lost(data, load):
    data["cities"][1]["stock"].update(wood=15, stone=25)
    assert stock(load(), "Brume") == {"wood": 20, "stone": 25}


def test_the_whole_network_offers_its_room(data, load):
    aube, brume = data["cities"][:2]
    tiles = load().map.tiles
    inside, outside = next(
        (t, n) for t in aube["tile_ids"] for n in sorted(tiles[t].neighbors)
        if n not in aube["tile_ids"] and not tiles[n].is_water()
    )
    brume["tile_ids"].append(outside)
    data["constructions"] = {inside: ["Route"], outside: ["Route"]}
    brume["stock"]["wood"] = 15
    state = load()
    network = network_of(state, state.cities[0])
    assert len(network.cities) == 2 and network["wood"] == 35  # 40 places à elles deux


def test_gold_goes_to_the_treasury(data, load):
    data["units"][0]["cargo"] = {"gold": 12}
    assert load().player_resources[0]["gold"] == 12


def test_the_game_goes_on_and_is_saved_without_merchants(tmp_path):
    state = load_game(str(OLD_SAVE))
    GameEngine(state).end_turn()
    path = tmp_path / "suite.json"
    save_game(state, str(path))
    assert "MERCHANT" not in path.read_text(encoding="utf-8")
    assert len(load_game(str(path)).units) == 1
