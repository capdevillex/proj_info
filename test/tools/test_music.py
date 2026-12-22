"""Partitions et fichiers de la musique du jeu (tools/music, audio/)."""

import pytest

from tools.build_audio import MUSIC, SOUNDS
from tools.music import check
from tools.music.pieces import PIECES
from tools.music.score import Score
from tools.music.theory import chord, lead_voices, pitch, pitch_name

SCORES = [compose() for compose in PIECES]


@pytest.mark.parametrize("score", SCORES, ids=lambda score: score.name)
def test_piece_is_long_enough_and_clean(score):
    assert 120 < score.duration < 240
    assert check.problems(score) == []


def test_files_are_ogg():
    """Les morceaux restent hors du dépôt : il peut n'y en avoir aucun, ou d'autres que ceux-ci."""
    files = [*SOUNDS.iterdir(), *MUSIC.glob("*.ogg")]
    assert len(files) >= 40
    assert all(path.read_bytes()[:4] == b"OggS" for path in files)


def test_same_score_twice():
    first, second = PIECES[0](), PIECES[0]()
    assert {n: p.notes for n, p in first.parts.items()} == {
        n: p.notes for n, p in second.parts.items()}


def test_wrong_bar_is_refused():
    section = Score("essai", "Essai", 60, 4).section("a", "C | G", 60)
    with pytest.raises(ValueError, match="mesure 2"):
        section.theme("flute", "C5:4 | D5:3")


def test_check_finds_an_unresolved_note_and_a_wrong_range():
    score = Score("essai", "Essai", 60, 4)
    score.section("a", "C", 60).theme("flute", "F#5:2 C5")
    score.section("b", "C", 60).theme("flute", "C3:4")
    problems = check.problems(score)
    assert any("F#5 sur C" in problem for problem in problems)
    assert any("C3" in problem for problem in problems)


def test_chords_and_names():
    assert chord("Dm/F") == ("Dm/F", (2, 5, 9), 5)
    assert pitch("A4") == 69 and pitch_name(70) == "Bb4"
    voicings = lead_voices([chord("C"), chord("F"), chord("C")], [(55, 62), (60, 67), (64, 72)])
    assert all(a < b < c for a, b, c in voicings)
