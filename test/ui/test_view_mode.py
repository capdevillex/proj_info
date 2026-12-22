"""Tests des règles de contrôle et de visibilité des modes Joueur et Admin."""
from types import SimpleNamespace

import pytest

from helpers import MockGameState, make_linear_map
from ui.view_mode import (
    ViewMode,
    can_control,
    enemy_kingdom_ids,
    ensure_enemy_kingdom,
    is_tile_known,
    is_tile_visible,
    next_enemy_id,
    visible_tile_ids,
    visible_units,
)
from world.kingdom import Kingdom
from world.unit import Soldier


@pytest.fixture
def fog_state():
    """Tuile 0 visible, tuile 1 découverte sous le brouillard, tuile 2 inconnue."""
    state = MockGameState(make_linear_map(3))
    state.use_ti = state.use_fow = True
    state.discovered = 0b011
    state.visibility = 0b001
    return state


@pytest.fixture
def kingdoms():
    """État minimal gérant des royaumes, avec le seul joueur au départ."""
    state = SimpleNamespace(current_player=0, kingdoms=[Kingdom(0, "Joueur 1", (0, 0, 0))])
    state.add_kingdom = state.kingdoms.append
    return state


class TestControl:
    def test_player_controls_only_own_units(self):
        assert can_control(ViewMode.PLAYER, owner=0, current_player=0)
        assert not can_control(ViewMode.PLAYER, owner=1, current_player=0)

    def test_admin_controls_everyone(self):
        assert all(can_control(ViewMode.ADMIN, owner, 0) for owner in range(4))

    def test_toggle_goes_back_and_forth(self):
        assert ViewMode.PLAYER.toggled() is ViewMode.ADMIN
        assert ViewMode.ADMIN.toggled() is ViewMode.PLAYER


class TestVisibility:
    def test_known_and_visible(self, fog_state):
        assert [is_tile_known(fog_state, i) for i in range(3)] == [True, True, False]
        assert [is_tile_visible(fog_state, i) for i in range(3)] == [True, False, False]
        assert visible_tile_ids(fog_state, {0, 1, 2}) == {0}

    def test_everything_is_visible_without_fog(self, fog_state):
        fog_state.use_ti = fog_state.use_fow = False
        assert visible_tile_ids(fog_state, {0, 1, 2}) == {0, 1, 2}

    def test_enemy_hidden_under_fog(self, fog_state):
        tile = fog_state.map.tiles[1]
        enemy, mine = Soldier(1, owner=1), Soldier(1, owner=0)
        tile.units = [enemy, mine]
        assert visible_units(fog_state, tile) == [mine]
        fog_state.visibility |= 1 << 1
        assert visible_units(fog_state, tile) == [enemy, mine]


class TestEnemyKingdom:
    def test_created_only_when_missing(self, kingdoms):
        assert next_enemy_id(kingdoms, None) is None
        assert ensure_enemy_kingdom(kingdoms) == 1
        assert ensure_enemy_kingdom(kingdoms) == 1
        assert enemy_kingdom_ids(kingdoms) == [1]

    def test_wanted_kingdom_is_kept_if_it_exists(self, kingdoms):
        kingdoms.kingdoms += [Kingdom(2, "A", (0, 0, 0)), Kingdom(5, "B", (0, 0, 0))]
        assert ensure_enemy_kingdom(kingdoms, wanted=5) == 5
        assert ensure_enemy_kingdom(kingdoms, wanted=1) == 2

    def test_cycle(self, kingdoms):
        kingdoms.kingdoms += [Kingdom(2, "A", (0, 0, 0)), Kingdom(5, "B", (0, 0, 0))]
        assert next_enemy_id(kingdoms, 2) == 5
        assert next_enemy_id(kingdoms, 5) == 2
        assert next_enemy_id(kingdoms, 42) == 2
