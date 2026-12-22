"""Tests unitaires pour core/systems/movement.py"""
import pytest
from world.unit import UNIT_CLASS_MAP, UnitType, Soldier, Cavalry, Archer, Colon, Baby, Boat, Plane
from world.biome import Biome
from world.construction import Farm, Road
from core.systems.movement import Movement
from helpers import make_tile, make_linear_map, MockMap, MockGameState


#  get_movement_cost

class TestGetMovementCost:
    def test_plain_soldier_cost_1(self):
        assert Movement.get_movement_cost(Biome.PLAIN, UnitType.SOLDIER) == 1.0

    def test_forest_soldier_cost_1_5(self):
        assert Movement.get_movement_cost(Biome.FOREST, UnitType.SOLDIER) == 1.5

    def test_mountain_soldier_cost_2(self):
        assert Movement.get_movement_cost(Biome.MOUNTAIN, UnitType.SOLDIER) == 2.0

    def test_water_costs_2(self):
        assert Movement.get_movement_cost(Biome.WATER, UnitType.SOLDIER) == 2.0

    @pytest.mark.parametrize("cls", [c for c in UNIT_CLASS_MAP.values() if c.BASE_ATTACK > 0 and not c.FLY])
    def test_every_army_can_enter_water(self, cls):
        """Une unité trop lente resterait à jamais sur son île."""
        assert Movement.get_movement_cost(Biome.WATER, cls.UNIT_TYPE) <= cls.MAX_DISTANCE

    def test_desert_cost_1_2(self):
        assert Movement.get_movement_cost(Biome.DESERT, UnitType.SOLDIER) == 1.2

    def test_plain_cavalry_faster(self):
        cost = Movement.get_movement_cost(Biome.PLAIN, UnitType.CAVALRY)
        assert cost < 1.0  # La cavalerie est plus rapide en plaine

    def test_forest_cavalry_slower_than_default(self):
        cavalry_cost = Movement.get_movement_cost(Biome.FOREST, UnitType.CAVALRY)
        base_cost = Movement.get_movement_cost(Biome.FOREST, UnitType.SOLDIER)
        assert cavalry_cost > base_cost

    def test_mountain_cavalry_very_expensive(self):
        assert Movement.get_movement_cost(Biome.MOUNTAIN, UnitType.CAVALRY) == 2.5

    def test_colon_mountain_override(self):
        # Le colon traverse la montagne à coût 1 (override)
        assert Movement.get_movement_cost(Biome.MOUNTAIN, UnitType.COLON) == 1

    def test_colon_water_traversable(self):
        # Le colon peut traverser l'eau
        assert Movement.get_movement_cost(Biome.WATER, UnitType.COLON) == 1

    def test_plane_water_cost_1(self):
        assert Movement.get_movement_cost(Biome.WATER, UnitType.PLANE) == 1

    def test_boat_water_cost_1(self):
        assert Movement.get_movement_cost(Biome.WATER, UnitType.BOAT) == 1

    def test_unknown_biome_defaults_to_1(self):
        # Un biome inconnu doit retourner le coût par défaut 1.0
        assert Movement.get_movement_cost(None, UnitType.SOLDIER) == 1.0


#  dijkstra_reachable

class TestDijkstraReachable:
    def test_start_tile_has_cost_0(self):
        map_ = make_linear_map(3)
        distances = Movement.dijkstra_reachable(map_, 0, 5, UnitType.SOLDIER)
        assert distances[0] == 0

    def test_adjacent_tile_cost_1(self):
        map_ = make_linear_map(3)
        distances = Movement.dijkstra_reachable(map_, 0, 5, UnitType.SOLDIER)
        assert distances[1] == pytest.approx(1.0)

    def test_two_hops_cost_2(self):
        map_ = make_linear_map(3)
        distances = Movement.dijkstra_reachable(map_, 0, 5, UnitType.SOLDIER)
        assert distances[2] == pytest.approx(2.0)

    def test_max_movement_limits_reach(self):
        map_ = make_linear_map(10)
        distances = Movement.dijkstra_reachable(map_, 0, 2, UnitType.SOLDIER)
        assert set(distances) == {0, 1, 2}

    def test_land_tile_not_reachable_by_boat(self):
        tiles = {
            0: make_tile(0, biome=Biome.WATER),
            1: make_tile(1, biome=Biome.PLAIN),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        map_ = MockMap(tiles)
        distances = Movement.dijkstra_reachable(map_, 0, 5, UnitType.BOAT)
        assert 1 not in distances

    def test_expensive_terrain_reduces_range(self):
        # 3 tuiles en chaîne : PLAIN → MOUNTAIN → PLAIN
        tiles = {
            0: make_tile(0, biome=Biome.PLAIN),
            1: make_tile(1, biome=Biome.MOUNTAIN),
            2: make_tile(2, biome=Biome.PLAIN),
        }
        for i in range(3):
            if i > 0:
                tiles[i].neighbors.add(i - 1)
            if i < 2:
                tiles[i].neighbors.add(i + 1)
        map_ = MockMap(tiles)
        # MAX_DISTANCE=3 pour un Soldat: coût pour la tuile 2 = 1(PLAIN→MTN) + 2(MTN) = 3
        distances = Movement.dijkstra_reachable(map_, 0, 3.0, UnitType.SOLDIER)
        # Montagne coûte 2.0 → tuile 2 coûte 2.0 + 1.0 = 3.0 (dans les limites)
        assert 1 in distances
        assert 2 in distances


#  get_reachable_tiles

class TestGetReachableTiles:
    def test_already_moved_returns_empty(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        u.has_moved = True
        result = Movement.get_reachable_tiles(mock_game_state, u)
        assert result == set()

    def test_soldier_reaches_3_tiles(self, mock_game_state):
        # Tuile 0, Soldat MAX_DISTANCE=3 → peut aller en 1, 2, 3
        u = Soldier(tile_id=0, owner=0)
        result = Movement.get_reachable_tiles(mock_game_state, u)
        assert 1 in result
        assert 2 in result
        assert 3 in result

    def test_occupied_tile_not_reachable(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        blocker = Soldier(tile_id=2, owner=1)
        mock_game_state.map.tiles[2].add_unit(blocker)
        result = Movement.get_reachable_tiles(mock_game_state, u)
        assert 2 not in result

    def test_start_tile_not_in_reachable(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        result = Movement.get_reachable_tiles(mock_game_state, u)
        assert 0 not in result

    def test_soldier_embarks(self):
        tiles = {
            0: make_tile(0, biome=Biome.PLAIN),
            1: make_tile(1, biome=Biome.WATER),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        state = MockGameState(MockMap(tiles))
        u = Soldier(tile_id=0, owner=0)
        assert Movement.get_reachable_tiles(state, u) == {1}

    def test_colon_can_move_to_water(self):
        """Le Colon a un override de coût pour l'eau → il peut s'y déplacer."""
        tiles = {
            0: make_tile(0, biome=Biome.PLAIN),
            1: make_tile(1, biome=Biome.WATER),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        state = MockGameState(MockMap(tiles))
        u = Colon(tile_id=0, owner=0)
        result = Movement.get_reachable_tiles(state, u)
        assert 1 in result


#  get_attackable_tiles

class TestGetAttackableTiles:
    def test_colon_no_attack_range(self):
        map_ = make_linear_map(3)
        u = Colon(tile_id=0, owner=0)
        result = Movement.get_attackable_tiles(map_, u)
        assert result == set()

    def test_soldier_melee_range_1(self):
        map_ = make_linear_map(3)
        u = Soldier(tile_id=0, owner=0)
        enemy = Soldier(tile_id=1, owner=1)
        map_.tiles[1].add_unit(enemy)
        result = Movement.get_attackable_tiles(map_, u)
        assert 1 in result

    def test_soldier_cannot_reach_2_hops(self):
        map_ = make_linear_map(5)
        u = Soldier(tile_id=0, owner=0)
        enemy = Soldier(tile_id=2, owner=1)
        map_.tiles[2].add_unit(enemy)
        result = Movement.get_attackable_tiles(map_, u)
        assert 2 not in result

    def test_archer_range_2(self):
        map_ = make_linear_map(5)
        u = Archer(tile_id=0, owner=0)
        enemy = Soldier(tile_id=2, owner=1)
        map_.tiles[2].add_unit(enemy)
        result = Movement.get_attackable_tiles(map_, u)
        assert 2 in result

    def test_only_enemy_tiles_returned(self):
        map_ = make_linear_map(5)
        u = Soldier(tile_id=0, owner=0)
        ally = Soldier(tile_id=1, owner=0)  # allié, pas ennemi
        map_.tiles[1].add_unit(ally)
        result = Movement.get_attackable_tiles(map_, u)
        assert 1 not in result

    def test_empty_adjacent_tile_not_attackable(self):
        map_ = make_linear_map(3)
        u = Soldier(tile_id=0, owner=0)
        result = Movement.get_attackable_tiles(map_, u)
        assert result == set()


#  get_tiles_in_range

class TestGetTilesInRange:
    def test_range_1_linear(self):
        map_ = make_linear_map(5)
        result = Movement.get_tiles_in_range(map_, 2, 1)
        assert result == {1, 3}

    def test_range_2_linear(self):
        map_ = make_linear_map(5)
        result = Movement.get_tiles_in_range(map_, 2, 2)
        assert result == {0, 1, 3, 4}

    def test_range_0_empty(self):
        map_ = make_linear_map(5)
        result = Movement.get_tiles_in_range(map_, 2, 0)
        assert result == set()

    def test_start_tile_excluded(self):
        map_ = make_linear_map(5)
        result = Movement.get_tiles_in_range(map_, 2, 1)
        assert 2 not in result


#  execute_move

class TestExecuteMove:
    def test_valid_move_returns_true(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        mock_game_state.map.tiles[0].add_unit(u)
        result = Movement.execute_move(mock_game_state, u, 1)
        assert result is True

    def test_valid_move_updates_tile_id(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        mock_game_state.map.tiles[0].add_unit(u)
        Movement.execute_move(mock_game_state, u, 1)
        assert u.tile_id == 1

    def test_valid_move_transfers_unit_between_tiles(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        mock_game_state.map.tiles[0].add_unit(u)
        Movement.execute_move(mock_game_state, u, 1)
        assert u not in mock_game_state.map.tiles[0].units
        assert u in mock_game_state.map.tiles[1].units

    def test_valid_move_sets_has_moved(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        mock_game_state.map.tiles[0].add_unit(u)
        Movement.execute_move(mock_game_state, u, 1)
        assert u.has_moved is True

    def test_already_moved_returns_false(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        u.has_moved = True
        result = Movement.execute_move(mock_game_state, u, 1)
        assert result is False

    def test_unreachable_tile_returns_false(self, mock_game_state):
        u = Soldier(tile_id=0, owner=0)
        mock_game_state.map.tiles[0].add_unit(u)
        # tuile 4 est à 4 hops mais Soldier a MAX_DISTANCE=3
        result = Movement.execute_move(mock_game_state, u, 4)
        assert result is False


#  calculate_movement_cost_to_tile

class TestCalculateMovementCost:
    def test_adjacent_tile_cost(self):
        map_ = make_linear_map(5)
        u = Soldier(tile_id=0, owner=0)
        cost = Movement.calculate_movement_cost_to_tile(map_, u, 1)
        assert cost == pytest.approx(1.0)

    def test_unreachable_returns_minus_one(self):
        # Un bateau ne va pas sur la terre
        tiles = {
            0: make_tile(0, biome=Biome.WATER),
            1: make_tile(1, biome=Biome.PLAIN),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        map_ = MockMap(tiles)
        u = Boat(tile_id=0, owner=0)
        assert Movement.calculate_movement_cost_to_tile(map_, u, 1) == -1


#  Appels en masse par les IA : pas de sortie de débogage

class TestNoDebugOutput:
    @pytest.mark.parametrize("cls", [Soldier, Archer, Plane])
    def test_queries_are_silent(self, mock_game_state, capsys, cls):
        u = cls(tile_id=0, owner=0)
        Movement.get_reachable_tiles(mock_game_state, u)
        u.get_visibility_mask(mock_game_state.map)
        assert capsys.readouterr().out == ""

    def test_get_reachable_tiles_has_docstring(self):
        assert Movement.get_reachable_tiles.__doc__


#  Affinité terre / eau

def make_chain(*biomes):
    """État dont les tuiles 0 ↔ 1 ↔ … portent les biomes donnés."""
    map_ = make_linear_map(len(biomes))
    for tile_id, biome in enumerate(biomes):
        map_.tiles[tile_id].biome = biome
    return MockGameState(map_)


class TestTerrainAffinity:
    def test_unit_without_water_affinity_cannot_stop_on_water(self, monkeypatch):
        """Même si l'eau a un coût fini pour elle, l'affinité doit la bloquer."""
        monkeypatch.setattr(Soldier, "EMBARKS", False)
        state = make_chain(Biome.PLAIN, Biome.WATER)
        assert Movement.get_reachable_tiles(state, Soldier(tile_id=0)) == set()

    def test_soldier_crosses_a_strait(self):
        state = make_chain(Biome.PLAIN, Biome.WATER, Biome.PLAIN)
        assert Movement.get_reachable_tiles(state, Soldier(tile_id=0)) == {1, 2}

    def test_boat_sails_on_water_only(self):
        state = make_chain(Biome.WATER, Biome.WATER, Biome.PLAIN)
        assert Movement.get_reachable_tiles(state, Boat(tile_id=0)) == {1}

    @pytest.mark.parametrize("land", [b for b in Biome if b != Biome.WATER])
    def test_boat_cannot_cross_land(self, land):
        state = make_chain(Biome.WATER, land, Biome.WATER)
        assert Movement.get_reachable_tiles(state, Boat(tile_id=0)) == set()

    def test_plane_ignores_terrain(self):
        state = make_chain(Biome.PLAIN, Biome.WATER, Biome.MOUNTAIN)
        assert Movement.get_reachable_tiles(state, Plane(tile_id=0)) == {1, 2}


#  Tuiles occupées sur le trajet

class TestOccupiedTilesOnTheWay:
    def test_cannot_cross_enemy(self, mock_game_state):
        mock_game_state.map.tiles[1].add_unit(Soldier(tile_id=1, owner=1))
        u = Soldier(tile_id=0, owner=0)
        assert Movement.get_reachable_tiles(mock_game_state, u) == set()
        assert Movement.calculate_movement_cost_to_tile(mock_game_state.map, u, 2) == -1

    def test_can_cross_ally_but_not_stop_on_it(self, mock_game_state):
        mock_game_state.map.tiles[1].add_unit(Soldier(tile_id=1, owner=0))
        u = Soldier(tile_id=0, owner=0)
        assert Movement.get_reachable_tiles(mock_game_state, u) == {2, 3}

    def test_plane_flies_over_enemy(self, mock_game_state):
        mock_game_state.map.tiles[1].add_unit(Soldier(tile_id=1, owner=1))
        u = Plane(tile_id=0, owner=0)
        assert 2 in Movement.get_reachable_tiles(mock_game_state, u)


#  get_path_to_tile

def make_detour_map():
    """Deux trajets de 0 à 4 : court par la montagne (1), long par la plaine (2, 3)."""
    tiles = {i: make_tile(i) for i in range(5)}
    tiles[1].biome = Biome.MOUNTAIN
    for a, b in [(0, 1), (1, 4), (0, 2), (2, 3), (3, 4)]:
        tiles[a].neighbors.add(b)
        tiles[b].neighbors.add(a)
    return MockMap(tiles)


class TestGetPathToTile:
    def test_prefers_cheapest_path_over_fewest_tiles(self):
        map_ = make_detour_map()
        # Cavalerie : montagne 2.5 + plaine 0.8 = 3.3, contre 3 x 0.8 = 2.4
        u = Cavalry(tile_id=0, owner=0)
        assert Movement.get_path_to_tile(map_, u, 4) == [0, 2, 3, 4]
        assert Movement.calculate_movement_cost_to_tile(map_, u, 4) == pytest.approx(2.4)

    def test_avoids_enemy(self):
        map_ = make_detour_map()
        map_.tiles[2].add_unit(Soldier(tile_id=2, owner=1))
        assert Movement.get_path_to_tile(map_, Cavalry(tile_id=0, owner=0), 4) == [0, 1, 4]

    def test_plane_flies_over_enemy(self):
        map_ = make_detour_map()
        map_.tiles[1].add_unit(Soldier(tile_id=1, owner=1))
        assert Movement.get_path_to_tile(map_, Plane(tile_id=0, owner=0), 4) == [0, 1, 4]

    def test_path_beyond_one_turn(self):
        map_ = make_linear_map(10)
        path = Movement.get_path_to_tile(map_, Soldier(tile_id=0, owner=0), 9)
        assert path == list(range(10))

    def test_no_path_through_land_for_a_boat(self):
        state = make_chain(Biome.WATER, Biome.PLAIN, Biome.WATER)
        assert Movement.get_path_to_tile(state.map, Boat(tile_id=0), 2) == []

    def test_path_to_own_tile(self):
        assert Movement.get_path_to_tile(make_linear_map(3), Soldier(tile_id=1), 1) == [1]

    def test_unit_that_moved_has_no_path(self):
        u = Soldier(tile_id=0)
        u.has_moved = True
        assert Movement.get_path_to_tile(make_linear_map(3), u, 1) == []


#  Routes

class TestRoads:
    def test_road_halves_cost(self):
        tile = make_tile(0, biome=Biome.MOUNTAIN)
        assert Movement.get_tile_cost(tile, UnitType.SOLDIER) == 2.0
        tile.constructions.append(Road(tile))
        assert Movement.get_tile_cost(tile, UnitType.SOLDIER) == 1.0

    def test_other_construction_does_not_change_cost(self):
        tile = make_tile(0)
        tile.constructions.append(Farm(tile))
        assert Movement.get_tile_cost(tile, UnitType.SOLDIER) == 1.0

    def test_roads_extend_reach(self):
        map_ = make_linear_map(10)
        for tile in map_.tiles.values():
            tile.constructions.append(Road(tile))
        u = Soldier(tile_id=0, owner=0)  # 3 points de mouvement, 0.5 par tuile
        assert Movement.get_reachable_tiles(MockGameState(map_), u) == set(range(1, 7))

    def test_path_follows_road(self):
        map_ = make_detour_map()
        u = Soldier(tile_id=0, owner=0)
        # Sans route, les deux trajets coûtent 3 ; la route départage
        for tile_id in (2, 3):
            map_.tiles[tile_id].constructions.append(Road(map_.tiles[tile_id]))
        assert Movement.get_path_to_tile(map_, u, 4) == [0, 2, 3, 4]
