"""Tests de la lecture de l'état de la recherche (sans dessin)."""
from types import SimpleNamespace

import pytest

from ui.research_panel import (
    CardAction,
    TechState,
    highlighted_links,
    tree_layout,
    estimated_turns,
    missing_prerequisites,
    remaining_science,
    tech_state,
    technology_section,
    turns_label,
)
from world.kingdom import Kingdom
from world.technology import TECH_TREE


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
    assert remaining_science(kingdom, TECH_TREE["tactique"]) == 2200


@pytest.mark.parametrize("points, science, expected", [
    (18, 5, 4), (20, 5, 4), (-3, 5, 1), (18, 0, None),
])
def test_estimated_turns(points, science, expected):
    assert estimated_turns(points, science) == expected


def test_turns_label():
    assert [turns_label(t) for t in (1, 4, None)] == ["1 tour", "4 tours", "sans science"]


def test_tree_layout_follows_longest_path():
    layout = tree_layout(TECH_TREE)
    assert len(set(layout.values())) == len(TECH_TREE)
    for key, tech in TECH_TREE.items():
        parents = [layout[p][0] for p in tech.prerequisites]
        assert layout[key][0] == max(parents, default=-1) + 1
    assert layout["ecriture"] == (0, 3)
    assert layout["philosophie"] == (2, 3)
    assert (1, 3) not in layout.values()


def test_extra_column():
    tree = dict(TECH_TREE, extra=SimpleNamespace(prerequisites=("forge", "tactique")))
    assert tree_layout(tree)["extra"][0] == 3


def test_highlight_transitive_links_in_both_directions():
    assert highlighted_links("monnaie") == {
        ("outillage", "monnaie"), ("monnaie", "logistique"), ("monnaie", "philosophie"),
        ("monnaie", "urbanisme"),
    }
    assert ("forge", "armures") in highlighted_links("tactique")
    assert ("armures", "tactique") in highlighted_links("forge")
    assert not highlighted_links(None)


def test_tooltip_of_a_locked_technology(kingdom):
    state = SimpleNamespace(
        cities=[SimpleNamespace(owner=0, get_constructions=lambda map_: [])],
        kingdoms=[kingdom], player_resources={0: {"gold": 5}}, map=None,
    )
    lines = [text for text, _ in technology_section(state, kingdom, TECH_TREE["tactique"]).lines]
    assert "Requiert Armures (à acquérir)" in lines
    # Écriture (30) + Armures (250) + Tactique (2200) - 12 points acquis, à 2 par tour
    assert "Avec ses prérequis : 1234 tours" in lines
    assert "Cliquer pour l'ajouter à la file, après Armures" in lines


def test_queued_technology_tells_its_rank_and_its_buttons(kingdom):
    state = SimpleNamespace(
        cities=[SimpleNamespace(owner=0, get_constructions=lambda map_: [])],
        kingdoms=[kingdom], player_resources={0: {"gold": 5}}, map=None,
    )
    kingdom.research_queue = ["armures", "tactique"]
    tactics, armour = TECH_TREE["tactique"], TECH_TREE["armures"]
    assert tech_state(kingdom, tactics) is TechState.QUEUED

    def lines(tech, action=None):
        return [text for text, _ in technology_section(state, kingdom, tech, action).lines]

    # Écriture : 18 points à 2 par tour ; Armures : 250 points à 2,5 par tour
    assert "Rang 2, coût 250 : acquise dans 109 tours" in lines(armour)
    assert lines(armour, CardAction.REMOVE) == ["Retirer de la file, avec Tactique"]
    assert lines(tactics, CardAction.EARLIER) == ["Tactique requiert Armures"]
    assert lines(tactics, CardAction.LATER) == ["Elle est déjà la dernière"]
