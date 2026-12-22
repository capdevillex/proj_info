"""Tests de la lecture de l'état de la recherche (sans dessin)."""
from types import SimpleNamespace

import pytest

from ui.research_panel import (
    TechState,
    branch_order,
    estimated_turns,
    missing_prerequisites,
    remaining_science,
    tech_state,
    technology_section,
    turns_label,
)
from world.kingdom import Kingdom
from world.technology import BRANCHES, TECH_TREE


@pytest.fixture
def kingdom():
    return Kingdom(
        0, "Joueur", (0, 0, 0),
        researched={"forge"}, current_research="ecriture", research_progress=12.0,
    )


@pytest.mark.parametrize("tech_id, expected", [
    ("forge", TechState.DONE),
    ("ecriture", TechState.CURRENT),
    ("armures", TechState.AVAILABLE),
    ("tactique", TechState.LOCKED),
])
def test_tech_state(kingdom, tech_id, expected):
    assert tech_state(kingdom, TECH_TREE[tech_id]) is expected


def test_missing_prerequisites_are_transitive():
    kingdom = Kingdom(0, "Joueur", (0, 0, 0), researched={"cartographie"})
    missing = missing_prerequisites(kingdom, TECH_TREE["logistique"])
    assert missing == {"equitation", "monnaie", "outillage"}


def test_progress_counts_for_the_next_research_only(kingdom):
    assert remaining_science(kingdom, TECH_TREE["ecriture"]) == 18
    assert remaining_science(kingdom, TECH_TREE["armures"]) == 238
    assert remaining_science(kingdom, TECH_TREE["tactique"]) == 1600


@pytest.mark.parametrize("points, science, expected", [
    (18, 5, 4), (20, 5, 4), (-3, 5, 1), (18, 0, None),
])
def test_estimated_turns(points, science, expected):
    assert estimated_turns(points, science) == expected


def test_turns_label():
    assert [turns_label(t) for t in (1, 4, None)] == ["1 tour", "4 tours", "sans science"]


@pytest.mark.parametrize("branch", BRANCHES)
def test_branch_order_is_complete_and_follows_prerequisites(branch):
    ids = [tech.id for tech in branch_order(branch)]
    assert sorted(ids) == sorted(t.id for t in TECH_TREE.values() if t.branch == branch)
    for i, tech_id in enumerate(ids):
        for needed in TECH_TREE[tech_id].prerequisites:
            assert TECH_TREE[needed].branch != branch or ids.index(needed) < i


def test_tooltip_of_a_locked_technology(kingdom):
    state = SimpleNamespace(
        cities=[SimpleNamespace(owner=0, get_constructions=lambda map_: [])],
        kingdoms=[kingdom], player_resources={0: {"gold": 5}}, map=None,
    )
    lines = [text for text, _ in technology_section(state, kingdom, TECH_TREE["tactique"]).lines]
    assert "Requiert Armures (à acquérir)" in lines
    # Écriture (30) + Armures (250) + Tactique (1600) - 12 points acquis, à 2 par tour
    assert "Avec ses prérequis : 934 tours" in lines
