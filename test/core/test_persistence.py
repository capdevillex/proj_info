"""Tests d'aller-retour de la sauvegarde sur une vraie petite carte."""
import json
import random
from pathlib import Path

import pytest

from config import GameConfig as gc
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.game_state import GameState, TurnPhase
from core.persistence import load_game, save_game, serialize
from core.relations import Status, are_hostile
from core.systems.control_zone import ControlZone
from core.systems.networks import city_networks
from world.city import City
from world.construction import Farm, Fort, Road
from world.kingdom import Kingdom
from world.technology import TECH_TREE
from world.unit import Unit, UnitType


def land_tiles(state):
    return [t for t in state.map.tiles.values() if not t.is_water()]


@pytest.fixture
def game():
    """Partie à deux royaumes : villes, unités, bâtiments et quelques tours joués."""
    state = GameState(60, 40, 7, tile_area=35, log=False)
    state.add_kingdom(
        Kingdom(1, "Barbares", (190, 70, 60), is_ai=True, ai_params={"aggression": 0.8})
    )
    engine = GameEngine(state)
    engine.setup_start_units()
    # Les coins de la carte pouvant être en mer, les villes sont fondées sur la terre ferme
    free = [t for t in land_tiles(state) if not t.has_units()]
    for owner, tile in ((0, free[0]), (1, free[-1])):
        engine.found_city(engine.spawn_unit(UnitType.COLON, tile.id, owner))
    free[0].constructions += [Road(free[0]), Farm(free[0])]
    soldier = engine.spawn_unit(UnitType.SOLDIER, free[1].id, 0)
    state.kingdoms[0].researched.add("agriculture")
    engine.start_research(0, "irrigation")
    engine.start_research(1, "outillage")
    for _ in range(4):
        engine.end_turn()
    soldier.hp = 42.5
    soldier.has_moved = True
    return engine


@pytest.fixture
def path(tmp_path):
    return str(tmp_path / "partie.json")


def edit_save(path, edit):
    """Modifie une sauvegarde sur disque, pour simuler un ancien format."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    edit(data)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class TestRoundTrip:
    def test_saving_a_loaded_game_is_identical(self, game, path, tmp_path):
        saved = save_game(game.state, path)
        assert save_game(load_game(path), str(tmp_path / "bis.json")) == saved

    def test_map_is_regenerated(self, game, path):
        save_game(game.state, path)
        loaded = load_game(path)

        def describe(state):
            return {
                i: (t.biome, t.resource, t.center, t.neighbors) for i, t in state.map.tiles.items()
            }

        assert describe(loaded) == describe(game.state)

    def test_global_state(self, game, path):
        game.state.phase = TurnPhase.AI_TURN
        game.state.use_fow = True
        save_game(game.state, path)
        loaded = load_game(path)
        assert loaded.turn == 4
        assert loaded.phase == TurnPhase.AI_TURN
        assert loaded.turn_order == [0, 1]
        assert (loaded.use_fow, loaded.use_ti) == (True, False)
        assert loaded.discovered == game.state.discovered != 0
        assert loaded.visibility == game.state.visibility
        assert loaded.player_resources == game.state.player_resources
        assert loaded.kingdoms == game.state.kingdoms

    def test_units(self, game, path):
        save_game(game.state, path)
        loaded = load_game(path)
        assert [vars(u) for u in loaded.units] == [vars(u) for u in game.state.units]
        for unit in loaded.units:
            assert loaded.map.tiles[unit.tile_id].units == [unit]

    def test_a_fight_is_not_forgotten(self, game, path):
        fighter = game.state.units[0]
        fighter.has_fought = True
        data = save_game(game.state, path)
        assert load_game(path).units[0].has_fought
        for unit in data["units"]:  # sauvegarde antérieure aux soins
            del unit["has_fought"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        assert not any(u.has_fought and not u.has_attacked for u in load_game(path).units)

    def test_blockades(self, game, path):
        game.state.blockades = {(3, 8): [0, 1]}
        data = save_game(game.state, path)
        assert load_game(path).blockades == {(3, 8): [0, 1]}
        del data["blockades"]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        assert load_game(path).blockades == {}

    def test_cities(self, game, path):
        save_game(game.state, path)
        loaded = load_game(path)

        def describe(city):
            return {k: v for k, v in vars(city).items() if k != "state"}

        assert [describe(c) for c in loaded.cities] == [describe(c) for c in game.state.cities]
        assert all(c.state is loaded for c in loaded.cities)

    def test_constructions(self, game, path):
        save_game(game.state, path)
        loaded = load_game(path)
        tile_id = game.state.cities[0].center_tile_id
        built = loaded.map.tiles[tile_id].constructions
        assert [type(c) for c in built] == [Road, Farm]
        assert all(c.tile is loaded.map.tiles[tile_id] for c in built)

    def test_research(self, game, path):
        save_game(game.state, path)
        kingdom = load_game(path).get_kingdom(0)
        assert kingdom.researched == {"agriculture"}
        assert kingdom.current_research == "irrigation"
        assert kingdom.research_progress > 0

    def test_resume_astronomy_after_navigation(self, game, path):
        kingdom = game.state.get_kingdom(0)
        kingdom.researched |= {"cartographie", "navigation"}
        assert game.start_research(0, "astronomie")
        kingdom.research_progress = TECH_TREE["astronomie"].cost - 1
        save_game(game.state, path)
        loaded = load_game(path)
        GameEngine(loaded).end_turn()
        assert {"navigation", "astronomie"} <= loaded.get_kingdom(0).researched

    def test_new_ids_do_not_collide(self, game, path):
        save_game(game.state, path)
        Unit._unit_counter = 0
        City._next_id = 0
        loaded = load_game(path)
        free = next(t for t in land_tiles(loaded) if not t.has_units())
        used = {u.id for u in loaded.units}
        assert GameEngine(loaded).spawn_unit(UnitType.SOLDIER, free.id).id not in used
        assert City("X", 0, free.id, loaded).id not in {c.id for c in loaded.cities}

    def test_loaded_game_can_be_resumed(self, game, path):
        save_game(game.state, path)
        engine = GameEngine(load_game(path))
        engine.end_turn()
        assert engine.state.turn == 5


class TestCompatibility:
    def test_unknown_version_is_rejected(self, game, path):
        save_game(game.state, path)
        edit_save(path, lambda data: data.update(version=999))
        with pytest.raises(ValueError):
            load_game(path)

    def test_old_save_without_research(self, game, path):
        def strip(data):
            for k in data["kingdoms"]:
                del k["researched"], k["current_research"], k["research_progress"]

        save_game(game.state, path)
        edit_save(path, strip)
        loaded = load_game(path)
        assert all(k.researched == set() for k in loaded.kingdoms)
        assert GameEngine(loaded).start_research(0, "agriculture")

    def test_old_save_without_growth(self, game, path):
        save_game(game.state, path)
        edit_save(path, lambda data: [c.pop("growth") for c in data["cities"]])
        assert all(c.growth == 0 for c in load_game(path).cities)

    def test_old_save_without_upkeep_cost(self, game, path):
        save_game(game.state, path)
        edit_save(path, lambda data: [u.pop("upkeep_cost") for u in data["units"]])
        assert all(u.upkeep_cost == u.UPKEEP_COST for u in load_game(path).units)

    def test_old_save_no_longer_charges_colons(self, game, path):
        game.spawn_unit(UnitType.COLON, game.state.cities[0].center_tile_id, 0)
        save_game(game.state, path)
        edit_save(path, lambda data: [u.update(upkeep_cost=10) for u in data["units"] if u["type"] == "COLON"])
        colons = [u for u in load_game(path).units if u.unit_type is UnitType.COLON]
        assert colons and all(u.upkeep_cost == 0 for u in colons)


class TestRelations:
    def test_relations_and_control_zones(self, game, path):
        """Une paix et une guerre déclarée, un fort et ce qu'il contrôle, survivent à la sauvegarde."""
        state = game.state
        [center] = [c.center_tile_id for c in state.get_cities_by_owner(1)]
        fort = state.map.tiles[center]
        fort.constructions = [Fort(fort)]
        state.use_fow = state.use_ti = False
        for status in (Status.NEUTRAL, Status.WAR):
            relation = state.diplomacy.edit(0, 1)
            relation.status, relation.since = status, state.turn
            save_game(state, path)
            loaded = load_game(path)
            assert loaded.diplomacy == state.diplomacy
            zone = ControlZone(loaded, 0)
            assert zone.forts == ({} if status is Status.NEUTRAL else {center: 1})
            assert zone.closed == {center}  # en paix, ou au tour même de la déclaration
            assert zone.tiles_held_by_forts() == ControlZone(state, 0).tiles_held_by_forts()

    def test_old_save_knows_the_kingdoms_already_found(self, game, path):
        """Avant la diplomatie : tous en guerre, et connus de qui a découvert leurs villes."""
        [center] = [c.center_tile_id for c in game.state.get_cities_by_owner(1)]
        for discovered, met in ((0, set()), (1 << center, {1})):
            game.state.discovered = discovered
            game.state.kingdom_discovered = {}
            save_game(game.state, path)
            edit_save(path, lambda data: data.pop("diplomacy"))
            loaded = load_game(path)
            assert loaded.diplomacy.relations == {} and are_hostile(loaded, 0, 1)
            assert loaded.diplomacy.met[0] == met


class TestCityStocks:
    def test_warehouse_and_reserves(self, game, path):
        city = game.state.cities[0]
        city.warehouse, city.converted = 2, 7
        assert game.set_reserve(city, "wood", 5, 0) and not game.set_reserve(city, "wood", 0, 1)
        save_game(game.state, path)
        loaded = load_game(path).cities[0]
        assert (loaded.warehouse, loaded.converted, loaded.reserves) == (2, 7, {"wood": 5})

    def test_shared_stock_of_an_old_save_is_split(self, game, path):
        """Avant les inventaires par ville, une sauvegarde n'avait qu'un stock par royaume."""
        save_game(game.state, path)

        def downgrade(data):
            for city in data["cities"]:
                del city["stock"]
            data["resources"]["0"] = {"food": 3, "wood": 60, "stone": 0, "iron": 1, "gold": 70}

        edit_save(path, downgrade)
        [city] = load_game(path).get_cities_by_owner(0)
        assert city.stock == {"food": 3, "wood": 20, "stone": 0, "iron": 1, "gold": 70}

    def test_linked_cities_keep_their_shared_stock(self, game, path):
        """Une sauvegarde d'avant les réseaux a le même contenu : seule la route compte."""
        state, tiles = game.state, game.state.map.tiles
        [city] = state.get_cities_by_owner(0)
        center = city.center_tile_id
        near = next(n for n in sorted(tiles[center].neighbors) if not tiles[n].is_water())
        city.tile_ids = {center}
        other = City("Voisine", 0, near, state)
        state.add_city(other)
        city.stock.update(wood=20, gold=100)
        other.stock.update(wood=2, gold=7)
        city.reserves, other.warehouse = {"wood": 5}, 1
        for tile_id in (center, near):
            tiles[tile_id].constructions = [Road(tiles[tile_id])]
        save_game(state, path)
        [network] = city_networks(load_game(path), 0)
        assert (network["wood"], network.capacity("wood")) == (22, 50)
        assert (network["gold"], network.capacity("gold")) == (107, 225)
        assert network.reserve("wood") == 5 + 30

    def test_kingdom_without_a_city_keeps_its_purse(self, tmp_path):
        state = GameState(60, 40, 7, tile_area=35, log=False)
        state.player_resources[0].update(wood=15, gold=30)
        save_game(state, str(tmp_path / "p.json"))
        loaded = load_game(str(tmp_path / "p.json"))
        assert loaded.player_resources[0]["wood"] == 15 and loaded.player_resources[0]["gold"] == 30


class TestInterruptedSave:
    """Une sauvegarde interrompue laisse l'ancienne entière."""

    def test_previous_file_survives_a_failed_write(self, game, path, monkeypatch):
        save_game(game.state, path)
        before = open(path, encoding="utf-8").read()

        def interrupted(_):
            raise OSError("disque plein")

        monkeypatch.setattr("core.persistence.os.fsync", interrupted)
        with pytest.raises(OSError):
            save_game(game.state, path)
        assert open(path, encoding="utf-8").read() == before
        assert [p.name for p in Path(path).parent.iterdir()] == [Path(path).name]

    def test_label_is_written_beside_the_state(self, game, path):
        data = save_game(game.state, path, name="Été à Rome")
        assert json.loads(Path(path).read_text(encoding="utf-8"))["name"] == "Été à Rome"
        assert {key: value for key, value in data.items() if key != "name"} == serialize(game.state)
        assert load_game(path).turn == game.state.turn


class TestRandomness:
    """Le hasard de la partie reprend où il en était."""

    def play(self, engine, turns=20):
        register_controllers(engine)  # des IA neuves des deux côtés : leur mémoire n'est pas sauvegardée
        Unit._unit_counter = max(u.id for u in engine.state.units)  # compteur commun à toutes les parties
        City._next_id = max(c.id for c in engine.state.cities) + 1
        for _ in range(turns):
            engine.end_turn()
        return serialize(engine.state)

    def test_a_loaded_game_goes_on_like_the_original(self, game, path, monkeypatch):
        monkeypatch.setattr(gc, "EVENT_GRACE_TURNS", 0)
        monkeypatch.setattr(gc, "EVENT_CHANCE", 1.0)
        save_game(game.state, path)
        assert self.play(GameEngine(load_game(path))) == self.play(game)

    def test_the_draws_do_not_start_over(self, game, path):
        game.state.rng.random()
        save_game(game.state, path)
        loaded = load_game(path).rng
        assert loaded.getstate() == game.state.rng.getstate()
        assert loaded.getstate() != random.Random(f"partie/{game.state.map.seed}").getstate()

    def test_the_map_generation_leaves_the_draws_alone(self, game):
        state = game.state.rng.getstate()
        GameState(60, 40, 7, tile_area=35, log=False)
        assert game.state.rng.getstate() == state

    def test_old_save_without_random_state(self, game, path):
        save_game(game.state, path)
        edit_save(path, lambda data: data.pop("rng"))
        first, again = load_game(path), load_game(path)
        assert first.rng.getstate() == again.rng.getstate()
        assert first.rng.getstate() == random.Random(f"partie/{first.map.seed}/{first.turn}").getstate()
