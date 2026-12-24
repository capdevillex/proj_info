"""Chapitres du tutoriel : bien formés, toujours les mêmes, et faisables depuis n'importe où."""

import copy
import re
from functools import lru_cache

import pytest

from core.tutorial import chapters
from core.tutorial.goals import _CONDITIONS, FACTS
from core.tutorial.progress import Tutorial
from core.tutorial.stage import _POINTERS, Stage
from core.tutorial.steps import HINTS

NEW = chapters.CHAPTERS[1:]
BUTTONS = {
    None, "end_turn", "inventory", "research", "diplomacy", "help", "characters", "unrest",
    "minimap", "victory",
}
STEPS = [(chapter.id, index) for chapter in NEW for index in range(len(chapter.steps))]


@lru_cache(maxsize=None)
def _created(chapter_id):
    return chapters.get(chapter_id).create()


def _game(chapter_id):
    return copy.deepcopy(_created(chapter_id))


def _summary(state):
    return (
        [(u.unit_type, u.owner, u.tile_id, u.hp) for u in state.units],
        [(c.name, c.owner, c.center_tile_id, dict(c.stock)) for c in state.cities],
        sorted(state.ruins),
    )


@pytest.mark.parametrize("chapter", NEW, ids=lambda c: c.id)
def test_chapter_is_short_and_uses_known_words(chapter):
    assert 5 <= len(chapter.steps) <= 8
    assert len({step.id for step in chapter.steps}) == len(chapter.steps)
    for step in chapter.steps:
        assert {goal for goal, _ in step.goals} <= {*FACTS, *_CONDITIONS, *chapter.goals}, step.id
        assert step.need is None or step.need in {*Stage._PREPARE, *chapter.needs}, step.id
        assert step.target in {*_POINTERS, *chapter.pointers, *BUTTONS}, step.id
        assert bool(step.panel_text) <= bool(step.panel), step.id
        for text in (step.text, step.panel_text, *(label for _, label in step.goals)):
            assert not re.findall(r"\d+", re.sub(r"\{\w+\}", "", text)), text
    assert not chapter.steps[-1].goals
    assert set(HINTS) >= {"deselect", "spent", "halted"}


@pytest.mark.parametrize("chapter", NEW, ids=lambda c: c.id)
def test_chapter_game_is_always_the_same(chapter):
    assert _summary(chapter.create().state) == _summary(_created(chapter.id).state)


@pytest.mark.parametrize("chapter_id, index", STEPS, ids=[f"{c}-{i}" for c, i in STEPS])
def test_a_chapter_can_be_resumed_at_any_step(chapter_id, index):
    chapter, engine = chapters.get(chapter_id), _game(chapter_id)
    tutorial = Tutorial(engine, chapter, index)
    assert tutorial.index == index and not tutorial.is_done
    before = _summary(engine.state)
    for _ in range(3):  # relire l'étape ne rajoute rien
        tutorial.refresh()
    assert tutorial.index == index and _summary(engine.state) == before


@pytest.mark.parametrize("chapter", NEW, ids=lambda c: c.id)
def test_skipping_every_step_reaches_the_end(chapter):
    tutorial = Tutorial(_game(chapter.id), chapter)
    seen = [tutorial.step.id]
    while not tutorial.is_last:
        tutorial.advance()
        tutorial.refresh()
        seen.append(tutorial.step.id)
    assert seen == [step.id for step in chapter.steps]
