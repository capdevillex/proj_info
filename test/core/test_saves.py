"""Tests du dossier des sauvegardes (core/saves.py), toujours dans un dossier temporaire."""
import json
import os
import re

import pytest

from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.saves import (
    AUTO_COUNT, DAMAGED, MAX_NAME, QUICK_FILE, UNKNOWN_VERSION, SaveError, SaveFolder, SaveKind,
    clean_name, file_stem,
)
from world.city import City
from world.kingdom import Kingdom


@pytest.fixture(scope="module")
def state():
    state = GameState(60, 40, 7, tile_area=35, log=False)
    state.add_kingdom(Kingdom(1, "Carthage", (1, 2, 3)))
    state.add_kingdom(Kingdom(2, "Barbares", (190, 70, 60), is_ai=True))
    state.add_kingdom(Kingdom(3, "Tyr", (9, 9, 9), is_ai=True, is_city_state=True))
    GameEngine(state).setup_start_units()
    return state


@pytest.fixture
def saves(tmp_path):
    return SaveFolder(tmp_path / "saves")


def names(saves):
    return [save.path.name for save in saves.list()]


def test_no_folder_means_no_save(saves):
    assert saves.list() == [] and saves.latest() is None and saves.quick() is None
    assert not saves.folder.exists()


def test_a_save_describes_its_game(saves, state):
    state.turn = 12
    saves.write(state, "  Été   à\nRome ")
    [save] = saves.list()
    assert (save.name, save.kind, save.error) == ("Été à Rome", SaveKind.MANUAL, "")
    assert (save.kingdom, save.turn, save.humans, save.ais) == (state.kingdoms[0].name, 12, 2, 1)
    assert save.map_size is MapSize.LARGE and save.path.name == "partie-ete-a-rome.json"
    assert saves.load(save).state.turn == 12


def test_sorted_by_the_date_of_the_save_not_of_the_file(saves, state):
    for name in ("a", "b", "c"):
        saves.write(state, name)
    os.utime(saves.folder / "partie-a.json", (9e9, 9e9))  # recopiée plus tard
    assert names(saves) == ["partie-c.json", "partie-b.json", "partie-a.json"]


def test_the_same_name_is_replaced_and_a_similar_one_is_kept(saves, state):
    saves.write(state, "Été")
    saves.write(state, "Été")
    assert len(saves.list()) == 1 and saves.named(" Été ")
    assert saves.named("ete") is None
    saves.write(state, "ete")
    assert sorted(names(saves)) == ["partie-ete-2.json", "partie-ete.json"]


@pytest.mark.parametrize("name", ["CON", "nul", "a/b\\c:d*?\"<>|", "..", "日本", "x" * 200, "auto-1", ""])
def test_file_names_are_valid_everywhere(name):
    assert re.fullmatch(r"partie(-[a-z0-9]+)*", file_stem(name)) and len(file_stem(name)) < 60
    assert len(clean_name(name)) <= MAX_NAME


def test_automatic_saves_turn_and_leave_the_others_alone(saves, state):
    saves.write(state, "à moi")
    saves.write_quick(state)
    for turn in range(1, AUTO_COUNT + 3):
        state.turn = turn
        saves.write_auto(state)
    autos = [save for save in saves.list() if save.kind is SaveKind.AUTO]
    assert [save.turn for save in autos] == [5, 4, 3]
    assert len(saves.list()) == AUTO_COUNT + 2
    assert saves.quick().path.name == QUICK_FILE


def test_unreadable_saves_are_listed_and_never_replaced(saves, state):
    saves.write_auto(state)
    good = (saves.folder / "auto-1.json").read_text(encoding="utf-8")
    broken = {
        "auto-2.json": good[:200], "autosave.json": "", "liste.json": "[1]", "vide.json": "{}",
        "futur.json": json.dumps({"version": 99, "name": "Demain"}),
        "tour.json": json.dumps({**json.loads(good), "turn": None}),
        "date.json": json.dumps({**json.loads(good), "saved_at": 3}),
    }
    for name, text in broken.items():
        (saves.folder / name).write_text(text, encoding="utf-8")
    (saves.folder / "binaire.json").write_bytes(b"\xff\xfe\x00")
    errors = {save.path.name: save.error for save in saves.list()}
    assert errors.pop("auto-1.json") == ""
    assert errors.pop("futur.json") == UNKNOWN_VERSION
    assert set(errors.values()) == {DAMAGED} and len(errors) == len(broken)
    assert saves.latest().path.name == "auto-1.json"
    for _ in range(AUTO_COUNT + 2):
        saves.write_auto(state)
    assert (saves.folder / "auto-2.json").read_text(encoding="utf-8") == broken["auto-2.json"]
    assert sum(not save.error for save in saves.list()) == AUTO_COUNT


def test_damage_found_while_loading_is_remembered(saves, state):
    saves.write(state, "ancienne")
    saves.write(state, "récente")
    path = saves.folder / "partie-recente.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["units"]  # la liste n'en a pas besoin
    path.write_text(json.dumps(data), encoding="utf-8")
    City._next_id = 41
    with pytest.raises(SaveError, match=DAMAGED):
        saves.load(saves.latest())
    assert City._next_id == 41  # la partie en cours n'en souffre pas
    assert saves.latest().name == "ancienne" and path.exists()
    saves.delete(saves.list()[0])
    assert not path.exists()


def test_listing_again_reads_only_what_changed(saves, state, monkeypatch):
    saves.write(state, "a")
    saves.write(state, "b")
    saves.list()
    read = []
    original = json.loads
    monkeypatch.setattr("core.saves.json.loads", lambda text: read.append(1) or original(text))
    saves.list()
    assert not read
    saves.write(state, "b")  # écrite à l'instant : son contenu est connu
    assert [save.name for save in saves.list()] == ["b", "a"] and not read
    (saves.folder / "partie-a.json").write_text("{}", encoding="utf-8")
    saves.list()
    assert len(read) == 1
    assert SaveFolder(saves.folder).list() == saves.list()


def test_a_save_from_before_the_names_is_listed():
    folder = SaveFolder("test/core/saves")
    [save] = folder.list()
    assert save.name == "marchands" and not save.error and save.kingdom
