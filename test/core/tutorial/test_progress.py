"""Progression du tutoriel : objectifs vraiment remplis, d'avance ou dans le désordre."""

import re

import pytest

from core.tutorial import stage
from core.tutorial.goals import _BEFORE_THE_CITY, _CONDITIONS, FACTS, is_reached
from core.tutorial.progress import Tutorial
from core.tutorial.stage import PLAYER, Stage, _POINTERS, capital
from core.tutorial.steps import HINTS, STEPS
from world.unit import UnitType

BUTTONS = {None, "end_turn", "inventory", "research", "diplomacy", "help"}


@pytest.fixture
def tutorial(engine):
    tutorial = Tutorial(engine)
    engine.on_action = tutorial.observe
    return tutorial


def _reach(tutorial, step_id):
    while tutorial.step.id != step_id:
        before = tutorial.index
        tutorial.advance()
        assert tutorial.index > before


def _colon(engine):
    return next(u for u in engine.state.units if u.owner == PLAYER)


def test_steps_only_use_known_words():
    assert len({step.id for step in STEPS}) == len(STEPS)
    known = {*FACTS, *_BEFORE_THE_CITY, *_CONDITIONS}
    for step in STEPS:
        assert {goal for goal, _ in step.goals} <= known, step.id
        assert step.need is None or step.need in Stage._PREPARE, step.id
        assert step.target in {*_POINTERS, *BUTTONS}, step.id
        assert bool(step.panel_text) <= bool(step.panel), step.id
    with pytest.raises(ValueError):
        is_reached("inconnu", None, set())


def test_rule_figures_are_never_written_by_hand():
    for text in [t for s in STEPS for t in (s.text, s.panel_text, *(g[1] for g in s.goals))]:
        digits = re.findall(r"\d+", re.sub(r"\{\w+\}", "", text))
        assert digits in ([], ["1"]), text  # « pour 1 or »


def test_a_step_waits_for_the_real_action(tutorial, engine):
    _reach(tutorial, "ville")
    for _ in range(3):
        tutorial.refresh()
    assert not tutorial.is_done and tutorial.pointer().tiles == (_colon(engine).tile_id,)
    assert engine.found_city(_colon(engine))
    tutorial.refresh()
    assert tutorial.is_done and tutorial.step.id == "ville" and not tutorial.done_before
    assert tutorial.pointer().tiles == ()
    tutorial.advance()
    assert tutorial.step.id == "batiment"


def test_moving_is_seen_through_the_engine(tutorial, engine):
    _reach(tutorial, "deplacement")
    colon = _colon(engine)
    target = tutorial.pointer(colon).tiles[0]
    assert engine.move_unit(colon, target)
    tutorial.refresh()
    assert tutorial.is_done


def test_founding_at_once_skips_the_first_gestures(tutorial, engine):
    engine.found_city(_colon(engine))
    tutorial.advance()
    assert tutorial.step.id == "camera"  # rien ne prouve encore que l'on sait bouger la vue
    tutorial.advance()
    assert tutorial.step.id == "ville" and tutorial.done_before


def test_doing_things_early_is_recognised(tutorial, engine):
    engine.found_city(_colon(engine))
    director = Stage(engine)
    assert director.prepare("building") and director.prepare("warehouse")
    tile_id, cls = stage.suggested_building(engine.state)
    tile = engine.state.map.tiles[tile_id]
    assert engine.build_construction(tile, cls(tile).name, PLAYER)
    engine.end_turn()
    for step_id in ("ville", "batiment"):
        _reach(tutorial, step_id)
        assert tutorial.is_done and tutorial.done_before
    _reach(tutorial, "recherche")
    assert not tutorial.is_done
    tutorial.advance()
    assert tutorial.step.id == "recrutement"  # le tour déjà fini est une simple manipulation


def test_skipping_everything_reaches_the_end(tutorial, engine):
    seen = [tutorial.step.id]
    while not tutorial.is_last:
        tutorial.advance()
        seen.append(tutorial.step.id)
    assert seen == [step.id for step in STEPS]
    tutorial.advance()
    assert tutorial.step.id == "fin"
    assert capital(engine.state)


def test_a_lost_army_does_not_block_the_battle(tutorial, engine):
    _reach(tutorial, "combat")
    for unit in [u for u in engine.state.units if u.owner == PLAYER]:
        engine.remove_unit(unit)
    tutorial.refresh()
    assert tutorial.pointer().tiles and stage.armed_units(engine.state)
    engine.remove_unit(stage.marauder(engine.state))
    tutorial.refresh()
    assert stage.marauder(engine.state)


def test_tired_units_send_to_the_end_of_turn(tutorial, engine):
    _reach(tutorial, "deplacement")
    _colon(engine).has_moved = True
    pointer = tutorial.pointer()
    assert pointer.button == "end_turn" and pointer.hint in HINTS


def test_following_the_arrows_wins_the_battle(tutorial, engine):
    _reach(tutorial, "zone")
    for _ in range(30):
        tutorial.refresh()
        if tutorial.is_done:
            if tutorial.step.id == "combat":
                break
            tutorial.advance()
            continue
        pointer = tutorial.pointer()
        if pointer.button == "end_turn":
            engine.end_turn()
            continue
        unit = next(u for u in stage.armed_units(engine.state) if u.tile_id == pointer.tiles[0])
        target = tutorial.pointer(unit).tiles[0]
        if any(u.owner != PLAYER for u in engine.state.map.tiles[target].units):
            assert engine.attack_unit(unit, target)["defender_killed"]
        else:
            assert engine.move_unit(unit, target)
    assert tutorial.step.id == "combat" and tutorial.is_done


def test_a_gift_or_a_war_ends_the_diplomacy_step(tutorial, engine):
    _reach(tutorial, "diplomatie")
    tutorial.note("diplomacy")
    tutorial.refresh()
    assert not tutorial.is_done
    assert engine.diplomacy.give(PLAYER, stage.city_state(engine.state))
    tutorial.refresh()
    assert tutorial.is_done


def test_spare_colon_can_be_recruited_without_harm(tutorial, engine):
    engine.spawn_unit(UnitType.COLON, _colon(engine).tile_id, PLAYER)
    _reach(tutorial, "fin")
    assert tutorial.is_last
