"""Tests des zones de contrôle des unités et des forts."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.relations import Status
from core.systems.control_zone import ControlZone
from core.systems.movement import Movement
from world.biome import Biome
from world.construction import Fort
from world.unit import UnitType

W, H = 9, 5  # la tuile (x, y) a pour numéro y * W + x


def at(x, y=2):
    return y * W + x


def make_engine(water=(), size=(W, H)):
    return GameEngine(make_state(make_grid_map(*size, water=water), ai_kingdoms=2))


def add_fort(engine, tile_id, owner=1):
    tile = engine.state.map.tiles[tile_id]
    tile.constructions.append(Fort(tile))
    return add_city(engine.state, owner, tile_id)


def reach(engine, unit):
    return Movement.get_reachable_tiles(engine.state, unit)


@pytest.fixture
def engine():
    return make_engine()


# --- Unités ---


def test_unit_stops_next_to_an_enemy(engine):
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=1)
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0, 1), owner=0)
    tiles = reach(engine, knight)
    assert at(4, 1) in tiles  # au contact, d'où elle peut attaquer
    assert at(5, 1) not in tiles
    assert engine.move_unit(knight, at(4, 1))
    assert engine.attack_unit(knight, at(4))["success"]


def test_unit_leaves_a_zone_freely_the_next_turn(engine):
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=1)
    engine.spawn_unit(UnitType.SOLDIER, at(4, 0), owner=1)
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(4, 1), owner=0)
    tiles = reach(engine, soldier)
    assert {at(3, 1), at(5, 1), at(2, 1), at(6, 1)} <= tiles


def test_no_zone_between_units_of_the_same_kingdom(engine):
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=0)
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(3, 1), owner=0)
    assert at(5, 1) in reach(engine, soldier)


@pytest.mark.parametrize("unit_type", [UnitType.COLON, UnitType.PLANE])
def test_colons_and_planes_control_nothing(engine, unit_type):
    engine.spawn_unit(unit_type, at(4), owner=1)
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(3, 1), owner=0)
    assert at(5, 1) in reach(engine, soldier)


def test_plane_flies_over_zones(engine):
    alone = make_engine()
    plane = engine.spawn_unit(UnitType.PLANE, at(0), owner=0)
    free = reach(alone, alone.spawn_unit(UnitType.PLANE, at(0), owner=0))
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=1)
    add_fort(engine, at(2))
    assert reach(engine, plane) == free - {at(4)}


def test_land_and_water_do_not_control_each_other():
    engine = make_engine(water=[at(x, y) for x in range(W) for y in (0, 1)])
    boat = engine.spawn_unit(UnitType.BOAT, at(3, 1), owner=0)
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(3), owner=0)
    foe = engine.spawn_unit(UnitType.SOLDIER, at(4), owner=1)
    assert at(5, 1) in reach(engine, boat)
    engine.remove_unit(foe)
    engine.spawn_unit(UnitType.BOAT, at(4, 1), owner=1)
    assert at(5) in reach(engine, soldier)
    assert at(6, 0) not in reach(engine, boat)  # le bateau, lui, arrête les bateaux


# --- Forts ---


def test_empty_fort_stops_then_bars_the_way_round(engine):
    add_fort(engine, at(4))
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(3, 1), owner=0)
    assert {at(4, 1), at(3)} <= reach(engine, soldier)
    assert at(5, 1) not in reach(engine, soldier)
    engine.move_unit(soldier, at(4, 1))
    soldier.reset_turn()
    # Dans cette grille les voisines d'un fort ne se touchent pas : on l'essaie avec un lien
    tiles = engine.state.map.tiles
    tiles[at(4, 1)].neighbors.add(at(5))
    tiles[at(5)].neighbors.add(at(4, 1))
    del tiles[at(5, 1)]  # sinon on passerait par elle, hors de la zone
    for tile in tiles.values():
        tile.neighbors.discard(at(5, 1))
    assert at(5) not in reach(engine, soldier)
    assert {at(4), at(3, 1), at(4, 0)} <= reach(engine, soldier)


def ring_around_fort():
    """Fort 0 entouré de quatre tuiles qui se suivent (1 à 4), et d'une dehors (5) près de 1."""
    engine = make_engine(size=(6, 1))
    tiles = engine.state.map.tiles
    links = [(0, 1), (0, 2), (0, 3), (0, 4), (1, 2), (2, 3), (3, 4), (4, 1), (1, 5)]
    for tile in tiles.values():
        tile.neighbors.clear()
    for a, b in links:
        tiles[a].neighbors.add(b)
        tiles[b].neighbors.add(a)
    add_fort(engine, 0)
    return engine


def test_fort_can_be_entered_and_is_then_neutralised():
    engine = ring_around_fort()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
    assert reach(engine, soldier) == {0, 5}
    friend = engine.spawn_unit(UnitType.SOLDIER, 0, owner=0)
    assert reach(engine, soldier) == {2, 3, 4, 5}
    engine.remove_unit(friend)
    # Un tiers en guerre avec le fort le neutralise aussi, mais contrôle lui-même les abords
    engine.spawn_unit(UnitType.SOLDIER, 0, owner=2)
    assert reach(engine, soldier) == {2, 4, 5}


def test_fort_can_be_bypassed_by_leaving_its_zone():
    engine = ring_around_fort()
    tiles = engine.state.map.tiles
    tiles[5].neighbors.add(2)
    tiles[2].neighbors.add(5)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
    assert reach(engine, soldier) == {0, 2, 5}
    announced = []
    engine.on_action = announced.append
    assert engine.move_unit(soldier, 2)
    assert announced[-1].path == (1, 5, 2)


def test_nobody_is_trapped_by_a_garrisoned_fort():
    engine = ring_around_fort()
    engine.spawn_unit(UnitType.SOLDIER, 0, owner=1)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 3, owner=0)
    assert reach(engine, soldier) == {2, 4}  # sans autre issue, il longe le fort
    colon = engine.spawn_unit(UnitType.COLON, 1, owner=0)
    assert reach(engine, colon) == {2, 4, 5}


def test_fort_serves_the_owner_of_the_territory():
    engine = ring_around_fort()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 1, owner=1)
    assert {2, 3, 4} <= reach(engine, soldier)
    engine.state.cities[0].owner = 0
    assert reach(engine, soldier) == {0, 5}
    engine.state.cities.clear()  # sans territoire, le fort n'est à personne
    assert {2, 3, 4} <= reach(engine, soldier)


def test_rules_can_be_switched_off(monkeypatch):
    engine = ring_around_fort()
    soldier = engine.spawn_unit(UnitType.SOLDIER, 1, owner=0)
    monkeypatch.setattr(gc, "FORT_CONTROL_ZONE", False)
    assert {2, 3, 4} <= reach(engine, soldier)


# --- Brouillard ---


def hide_everything_but_own_vision(engine):
    engine.state.use_fow = engine.state.use_ti = True
    engine.state.discovered = (1 << W * H) - 1
    engine.state.update_fow()


def test_hidden_enemy_is_not_betrayed_but_stops_the_unit(engine):
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=0)
    hide_everything_but_own_vision(engine)
    expected = reach(engine, knight)
    engine.spawn_unit(UnitType.SOLDIER, at(4, 1), owner=1)
    assert reach(engine, knight) == expected
    announced = []
    engine.on_action = announced.append
    assert engine.move_unit(knight, at(6))
    assert knight.tile_id == at(4) and knight.has_moved
    assert announced[-1].path == tuple(at(x) for x in range(5))
    assert engine.state.visibility >> at(4, 1) & 1  # il voit désormais qui l'a arrêté


def test_move_towards_a_hidden_unit_ends_beside_it(engine):
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=0)
    engine.spawn_unit(UnitType.COLON, at(4), owner=1)
    hide_everything_but_own_vision(engine)
    assert at(4) in reach(engine, knight)
    assert engine.move_unit(knight, at(4))
    assert knight.tile_id == at(3)


def test_undiscovered_fort_is_not_betrayed(engine):
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=0)
    add_fort(engine, at(4, 1))
    hide_everything_but_own_vision(engine)
    engine.state.discovered = engine.state.visibility
    zone = ControlZone(engine.state, 0)
    assert not zone.forts
    engine.state.discovered |= 1 << at(4, 1)  # une carte achetée n'en montre que le terrain
    assert not ControlZone(engine.state, 0).forts
    engine.remember(0, 1 << at(4, 1))  # vu une fois, puis retenu
    assert ControlZone(engine.state, 0).forts == {at(4, 1): 1}
    assert at(6) not in reach(engine, knight)


def test_ai_kingdoms_follow_the_same_fog(engine):
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=1)
    engine.spawn_unit(UnitType.SOLDIER, at(4, 1), owner=2)
    assert at(6) in reach(engine, knight)
    assert engine.move_unit(knight, at(6))
    assert knight.tile_id == at(4)


# --- Relations entre royaumes ---


def set_status(engine, a, b, status, since=0):
    relation = engine.state.diplomacy.edit(a, b)
    relation.status, relation.since = status, since


@pytest.mark.parametrize("status", [Status.NEUTRAL, Status.ALLIANCE])
def test_no_zone_between_kingdoms_at_peace(engine, status):
    """Ni unité ni fort n'arrête un royaume ami, qui les traverse sans s'y arrêter."""
    add_fort(engine, at(3))
    engine.spawn_unit(UnitType.SOLDIER, at(2), owner=1)
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=0)
    at_war = reach(engine, knight)
    set_status(engine, 0, 1, status)
    zone = ControlZone(engine.state, 0)
    assert not zone.tiles_held_by_units() and not zone.tiles_held_by_forts() and not zone.fort_rings()
    at_peace = reach(engine, knight)
    assert at_war < at_peace and at(5) in at_peace
    assert not {at(2), at(3)} & at_peace  # une unité et un centre de ville
    assert engine.move_unit(knight, at(5)) and knight.tile_id == at(5)


def test_a_third_kingdom_at_war_keeps_its_zone(engine):
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=2)
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0, 1), owner=0)
    set_status(engine, 0, 1, Status.NEUTRAL)
    set_status(engine, 1, 2, Status.NEUTRAL)
    assert at(5, 1) not in reach(engine, knight)


def test_zones_follow_war_and_peace_at_once(engine):
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=1)
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0, 1), owner=0)
    at_war = reach(engine, knight)
    set_status(engine, 0, 1, Status.NEUTRAL)
    assert at(5, 1) in reach(engine, knight)
    set_status(engine, 0, 1, Status.WAR, since=engine.state.turn)
    assert reach(engine, knight) == at_war
    assert engine.move_unit(knight, at(4, 1)) and knight.tile_id == at(4, 1)


def test_peaceful_garrison_does_not_neutralise_a_fort(engine):
    """Seul un ennemi du royaume qui tient le fort le neutralise."""
    add_fort(engine, at(4))
    engine.state.cities[0].center_tile_id = at(4, 0)
    engine.spawn_unit(UnitType.SOLDIER, at(4), owner=2)
    assert not ControlZone(engine.state, 0).forts
    set_status(engine, 1, 2, Status.ALLIANCE)
    assert ControlZone(engine.state, 0).forts == {at(4): 1}


def test_hidden_neighbours_at_peace_are_not_betrayed(engine):
    """Ni l'unité ni la ville cachées d'un royaume ami ne se devinent aux tuiles accessibles."""
    knight = engine.spawn_unit(UnitType.CAVALRY, at(0), owner=0)
    set_status(engine, 0, 1, Status.NEUTRAL)
    hide_everything_but_own_vision(engine)
    engine.state.discovered = engine.state.visibility | 1 << at(5)
    expected = reach(engine, knight)
    engine.spawn_unit(UnitType.SOLDIER, at(5), owner=1)
    assert at(5) in expected and reach(engine, knight) == expected
    assert engine.move_unit(knight, at(5)) and knight.tile_id == at(4)

    engine.state.use_ti = False
    plane = engine.spawn_unit(UnitType.PLANE, at(0, 1), owner=2)
    engine.state.kingdom_discovered[2] = 0
    set_status(engine, 1, 2, Status.NEUTRAL)
    before = reach(engine, plane)
    add_city(engine.state, 1, at(8, 1))
    assert at(8, 1) in before and reach(engine, plane) == before


def test_plane_lands_beside_what_the_fog_hid(engine):
    plane = engine.spawn_unit(UnitType.PLANE, at(0), owner=0)
    hide_everything_but_own_vision(engine)
    expected = reach(engine, plane)
    engine.spawn_unit(UnitType.SOLDIER, at(7), owner=1)
    assert at(7) in expected and reach(engine, plane) == expected
    assert engine.move_unit(plane, at(7)) and plane.tile_id == at(6)


def test_turning_back_on_a_hidden_obstacle_costs_the_move(engine):
    """Derrière une unité amie, un ennemi caché renvoie au départ : on ne le sonde pas pour rien."""
    set_status(engine, 0, 2, Status.NEUTRAL)
    for y in (1, 3):  # un couloir : seule la tuile de l'ami mène plus loin
        for x in range(W):
            engine.state.map.tiles[at(x, y)].biome = Biome.WATER
    engine.spawn_unit(UnitType.SOLDIER, at(1), owner=2)
    soldier = engine.spawn_unit(UnitType.SOLDIER, at(0), owner=0)
    engine.spawn_unit(UnitType.COLON, at(2), owner=1)
    hide_everything_but_own_vision(engine)
    engine.state.visibility = 1 << at(0) | 1 << at(1)
    announced = []
    engine.on_action = announced.append
    assert at(2) in reach(engine, soldier)
    assert engine.move_unit(soldier, at(2))
    assert soldier.tile_id == at(0) and soldier.has_moved and not announced
