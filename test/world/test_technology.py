"""Tests unitaires pour world/technology.py"""
import re
from pathlib import Path

import pytest

from helpers import MockGameState, MockMap
from world.kingdom import Kingdom
from world.technology import BRANCHES, TECH_TREE, kingdom_effect, sum_effects

ALL = TECH_TREE.values()


class TestTree:
    def test_ids_and_branches(self):
        assert all(key == tech.id for key, tech in TECH_TREE.items())
        assert all(tech.branch in BRANCHES for tech in ALL)

    def test_whole_tree_is_reachable(self):
        """Prérequis existants et sans cycle : on peut tout rechercher."""
        researched = set()
        while True:
            new = {t.id for t in ALL if researched.issuperset(t.prerequisites)} - researched
            if not new:
                break
            researched |= new
        assert researched == set(TECH_TREE)

    def test_cost_increases_along_prerequisites(self):
        for tech in ALL:
            assert all(TECH_TREE[p].cost < tech.cost for p in tech.prerequisites)

    @pytest.mark.parametrize("key", sorted({key for tech in ALL for key in tech.effects}))
    def test_every_effect_is_read_by_the_game(self, key):
        """Garde-fou : une clé doit apparaître ailleurs que dans la définition de l'arbre."""
        sources = [
            path.read_text(encoding="utf-8")
            for folder in ("core", "world")
            for path in Path(folder).rglob("*.py")
            if path.name != "technology.py"
        ]
        assert any(re.search(f'"{key}"', source) for source in sources)


class TestEffects:
    def test_bonuses_add_up_to_default(self):
        assert sum_effects(set(), "science_bonus", 1.0) == 1.0
        assert sum_effects({"ecriture", "philosophie"}, "science_bonus", 1.0) == 1.75

    def test_unknown_technology_is_ignored(self):
        assert sum_effects({"disparue"}, "science_bonus", 1.0) == 1.0

    def test_state_without_kingdoms(self):
        assert kingdom_effect(MockGameState(MockMap()), 0, "science_bonus", 1.0) == 1.0

    def test_only_concerns_the_right_kingdom(self):
        state = MockGameState(MockMap())
        state.kingdoms = [Kingdom(0, "A", (0, 0, 0), researched={"ecriture"})]
        assert kingdom_effect(state, 0, "science_bonus", 1.0) == 1.25
        assert kingdom_effect(state, 1, "science_bonus", 1.0) == 1.0
