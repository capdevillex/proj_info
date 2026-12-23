"""Tests du son : ordre des morceaux, réglages et sons qui suivent les animations."""
import random
from types import SimpleNamespace

import pytest

from test_animation import animator, engine, play_out, show_only, spawn  # noqa: F401
from core.actions import UnitAttacked
from core.relations import DiplomacyState, Status
from ui import audio as audio_module
from ui.audio import (
    DEFAULT_MUSIC, DEFAULT_SOUNDS, MAIN_THEME, TITLES, WAR_THEME, Audio, Playlist, War,
    list_pieces, read_settings,
)
from world.unit import UnitType


class FakeMixer:
    """Mixer sans pygame : retient ce qu'on lui demande de jouer."""

    def __init__(self, channels=9):
        self.busy = set()
        self.volumes = {}
        self.music = SimpleNamespace(
            volume=None, loaded=[], playing=False, fadeouts=0,
            set_volume=lambda v: setattr(self.music, "volume", v), load=self._load,
            play=lambda fade_ms=0: setattr(self.music, "playing", True),
            get_busy=lambda: self.music.playing, fadeout=self._fadeout,
        )

    def _load(self, path):
        self.music.loaded.append(path.replace("\\", "/").rsplit("/", 1)[1][:-4])

    def _fadeout(self, _):
        self.music.playing, self.music.fadeouts = False, self.music.fadeouts + 1

    def get_init(self):
        return 44100, -16, 2

    def set_num_channels(self, count):
        pass

    def Sound(self, path):
        return SimpleNamespace(path=path, get_length=lambda: 5.0)

    def Channel(self, index):
        return SimpleNamespace(
            get_busy=lambda: index in self.busy, play=lambda sound: self.busy.add(index),
            set_volume=lambda v: self.volumes.__setitem__(index, v),
        )


@pytest.fixture
def mixer(monkeypatch):
    """Mixer factice, et les six morceaux du jeu, que leurs fichiers soient là ou non."""
    fake = FakeMixer()
    monkeypatch.setattr(audio_module, "pygame", SimpleNamespace(mixer=fake, error=RuntimeError))
    monkeypatch.setattr(audio_module, "list_pieces", lambda folder: TITLES)
    return fake


# --- Musique ---


def test_playlist_varies_without_repeating():
    playlist = Playlist(TITLES, random.Random(4))
    order = [playlist.next() for _ in range(60)]
    assert order[0] == MAIN_THEME
    assert all(a != b for a, b in zip(order, order[1:]))
    assert set(order) == set(TITLES) - {WAR_THEME}
    assert set(order[:5]) == set(order)  # tous passent avant qu'un seul ne revienne


def test_war_brings_its_theme_every_other_time():
    playlist = Playlist(TITLES, random.Random(4))
    playlist.next()
    order = [playlist.next(war=True) for _ in range(20)]
    assert order[::2] == [WAR_THEME] * 10 and WAR_THEME not in order[1::2]


def test_music_never_touches_the_random_draws_of_the_game(mixer):
    random.seed(5)
    state = random.getstate()
    audio = Audio()
    for _ in range(3):
        audio.update(5)
        mixer.music.playing = False
    audio.play("step")
    assert len(mixer.music.loaded) >= 2 and random.getstate() == state


def test_pieces_are_those_of_the_folder(tmp_path):
    """Les fichiers du dossier font la liste : absents, remplacés ou ajoutés."""
    assert list_pieces(tmp_path) == {}
    (tmp_path / "music").mkdir()
    assert list_pieces(tmp_path) == {}
    for name in ("mon_morceau.ogg", f"{WAR_THEME}.ogg", "notes.txt"):
        (tmp_path / "music" / name).touch()
    assert list_pieces(tmp_path) == {
        WAR_THEME: TITLES[WAR_THEME], "mon_morceau": "Mon morceau"}


def test_playlist_adapts_to_the_pieces():
    """Sans les deux thèmes, ou avec un seul morceau, la musique s'enchaîne encore."""
    playlist = Playlist(["a", "b", "c"], random.Random(4))
    order = [playlist.next(war=i > 10) for i in range(30)]
    assert set(order[:3]) == {"a", "b", "c"} and all(a != b for a, b in zip(order, order[1:]))
    for name in ("a", WAR_THEME):
        alone = Playlist([name])
        assert [alone.next(), alone.next(), alone.next(war=True)] == [name] * 3


def test_war_does_not_cut_the_music_without_its_theme(mixer, monkeypatch):
    monkeypatch.setattr(audio_module, "list_pieces", lambda folder: {"a": "A", "b": "B"})
    audio = Audio()
    audio.update(0.1)
    audio.set_war(True)
    assert mixer.music.fadeouts == 0 and audio.title in ("A", "B")


def test_pieces_follow_each_other_after_a_pause(mixer):
    audio = Audio()
    audio.update(0.1)
    assert mixer.music.loaded == [MAIN_THEME] and audio.title == TITLES[MAIN_THEME]
    audio.update(0.1)
    mixer.music.playing = False
    audio.update(0.1)
    assert len(mixer.music.loaded) == 1 and audio.title == ""
    audio.update(5)
    assert len(mixer.music.loaded) == 2


def test_war_starts_after_several_blows_and_ends_by_itself(mixer):
    war = War()
    war.blow(3)
    war.blow(3)
    assert not war.active(3)
    war.blow(4)
    assert war.active(4) and not war.active(12)

    audio = Audio()
    audio.update(0.1)
    fight = UnitAttacked(SimpleNamespace(owner=1), SimpleNamespace(owner=0), 1, 0, [])
    for player in (2, 0):  # une guerre entre les autres ne change rien
        state = SimpleNamespace(current_player=player, turn=6, diplomacy=DiplomacyState())
        assert mixer.music.fadeouts == 0
        for _ in range(3):
            audio.observe(state, fight)
    assert mixer.music.fadeouts == 1
    audio.update(5)
    assert mixer.music.loaded[-1] == WAR_THEME
    state.turn = 7
    audio.follow(state)
    assert audio.at_war and mixer.music.fadeouts == 1
    state.turn = 20
    audio.follow(state)
    assert not audio.at_war and mixer.music.playing  # le morceau finit


def test_a_declared_war_brings_its_theme(mixer):
    """Seule compte une guerre déclarée où est le joueur, pas celles du début de partie."""
    state = SimpleNamespace(current_player=0, turn=6, diplomacy=DiplomacyState())
    audio = Audio()
    audio.update(0.1)

    def after(a, b, status, since):
        relation = state.diplomacy.edit(a, b)
        relation.status, relation.since = status, since
        audio.follow(state)
        return audio.at_war

    assert not after(0, 1, Status.WAR, -1)
    assert not after(1, 2, Status.WAR, 6)  # entre les autres
    assert not after(0, 2, Status.NEUTRAL, 6)
    assert after(2, 0, Status.WAR, 6) and mixer.music.fadeouts == 1
    state.turn = 9
    audio.follow(state)
    assert audio.at_war
    assert not after(2, 0, Status.NEUTRAL, 9)
    after(2, 0, Status.WAR, 9)
    state.turn = 13
    audio.follow(state)
    assert not audio.at_war


def test_no_piece_is_never_tried(mixer, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_module, "list_pieces", lambda folder: {})
    audio = Audio(folder=tmp_path)
    for _ in range(100):
        audio.update(1)
    audio.set_war(True)
    audio.finale(won=True)
    audio.update(10)
    assert audio.title == "" and mixer.music.loaded == []


def test_unreadable_music_is_given_up(mixer, tmp_path):
    def fail(path):
        mixer.music.loaded.append(path)
        raise RuntimeError("absent")

    mixer.music.load = fail
    audio = Audio(folder=tmp_path)
    for _ in range(100):
        audio.update(1)
    assert len(mixer.music.loaded) == len(TITLES) and audio.title == ""
    assert audio.play("click") is False


# --- Sons ---


def test_sounds_are_limited(mixer):
    audio = Audio()
    assert audio.play("step") and not audio.play("step")  # le même, trop tôt
    others = ("gallop", "rattle", "hit", "boom", "death", "arrow")
    assert [audio.play(name) for name in others] == [True] * 4 + [False] * 2  # plus de voie
    assert audio.play("click") and audio.play("found")  # l'interface garde les siennes
    played = 0
    for i in range(200):  # deux secondes de tours d'IA
        mixer.busy.clear()
        audio.update(0.01)
        played += audio.play(("step", "hit", "boom", "gallop")[i % 4])
    assert played <= 21


def test_mute_and_volumes_are_remembered(mixer, tmp_path):
    path = tmp_path / "imperium-novum" / "audio"
    audio = Audio(path)
    assert (audio.music, audio.sounds, audio.muted) == (DEFAULT_MUSIC, DEFAULT_SOUNDS, False)
    audio.set_volumes(music=130, sounds=-5)
    assert mixer.music.volume == 1
    audio.toggle_mute()
    assert mixer.music.volume == 0 and not audio.play("click")
    again = Audio(path)
    assert (again.music, again.sounds, again.muted) == (100, 0, True)
    again.set_volumes(sounds=40)  # toucher un réglage rétablit le son
    assert read_settings(path) == (100, 40, False)
    path.write_text("n'importe quoi", encoding="utf-8")
    assert read_settings(path) == (DEFAULT_MUSIC, DEFAULT_SOUNDS, False)


def test_end_of_the_game_interrupts_the_music(mixer):
    audio = Audio()
    audio.update(0.1)
    audio.finale(won=True)
    assert mixer.music.fadeouts == 1
    audio.update(3)
    assert len(mixer.music.loaded) == 1  # la fanfare dure cinq secondes
    audio.update(4)
    assert len(mixer.music.loaded) == 2


def test_without_a_mixer_everything_is_silent(mixer):
    mixer.get_init = lambda: None
    audio = Audio()
    audio.update(1)
    audio.set_volumes(music=10)
    audio.finale(won=False)
    audio.set_war(True)
    assert not audio.ready and not audio.play("click") and mixer.music.loaded == []


# --- Sons des animations ---


@pytest.fixture
def heard(animator):  # noqa: F811
    """Sons joués : (instant, nom, atténuation)."""
    sounds = []
    animator.on_sound = lambda name, gain: sounds.append((animator.now, name, gain))
    return sounds


def names(heard):
    return [name for _, name, _ in heard]


def test_sounds_wait_for_what_they_accompany(engine, animator, heard):  # noqa: F811
    attacker = spawn(engine, animator, UnitType.ARCHER, 0)
    victim = spawn(engine, animator, UnitType.SOLDIER, 2, owner=1, hp=1)
    engine.attack_unit(attacker, 2)
    assert heard == []
    impact = animator.time_to_hit(victim)
    play_out(animator)
    assert names(heard) == ["arrow", "thunk", "death"]
    assert heard[1][0] == pytest.approx(impact, abs=0.05)
    assert animator.cues == []


def test_each_gait_has_its_sound(engine, animator, heard):  # noqa: F811
    for unit_type, name in ((UnitType.SOLDIER, "step"), (UnitType.CAVALRY, "gallop"),
                            (UnitType.ARTILLERY, "rattle"), (UnitType.PLANE, "flight")):
        unit = spawn(engine, animator, unit_type, 0)
        engine.move_unit(unit, 1)
        play_out(animator)
        assert set(names(heard)) == {name}
        heard.clear()
        engine.remove_unit(unit)
        animator.clear()


def test_fog_hides_sounds(engine, animator, heard):  # noqa: F811
    enemy = spawn(engine, animator, UnitType.SOLDIER, 5, owner=1)
    other = spawn(engine, animator, UnitType.SOLDIER, 7, owner=2)
    show_only(engine, 0, 1)
    engine.move_unit(enemy, 6)
    engine.attack_unit(other, 6)
    engine.remove_unit(enemy)
    engine.spawn_unit(UnitType.SOLDIER, 8, 1)
    animator.update(3)
    assert heard == [] and animator.cues == []


def test_sounds_go_on_without_animations(engine, animator, heard):  # noqa: F811
    animator.set_enabled(False)
    colon = engine.spawn_unit(UnitType.COLON, 0, 0)
    assert not animator.active
    animator.update(0.1)
    engine.move_unit(colon, 1)
    for _ in range(100):
        animator.update(0.02)
    assert engine.found_city(colon)
    animator.update(0.1)
    assert names(heard) == ["recruit", "step", "found"]
