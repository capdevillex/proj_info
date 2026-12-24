"""Tests des ordres de marche et de la répartition des groupes."""
import itertools
import json
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.relations import Status
from core.systems import movement
from core.systems.deployment import assign, finish
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from core.systems.orders import ATTACKED, FOE, HIDDEN, WAR
from core.systems.routes import Pathfinder
from world.biome import Biome
from world.construction import Road
from world.kingdom import Kingdom
from world.unit import UnitType

W = 12


def at(x, y=0):
    return y * W + x


def make_engine(height=5, water=(), humans=1):
    state = make_state(make_grid_map(W, height, water=water))
    for kid in range(1, humans + 2):
        state.add_kingdom(Kingdom(kid, f"R{kid}", (0, 0, 0), is_ai=kid >= humans))
    return GameEngine(state)


def spawn(engine, tile_id, kind=UnitType.SOLDIER, owner=0):
    return engine.spawn_unit(kind, tile_id, owner)


def news(engine, owner=0):
    """Nouvelles des ordres de marche, sans celles de la diplomatie."""
    return [text for text, _ in engine.diplomacy.pop_news(owner) if "en marche" in text]


@pytest.fixture
def open_sea(monkeypatch):
    """Les troupes embarquent pour 2 points, quelle que soit la règle en vigueur."""
    monkeypatch.setitem(Movement.TERRAIN_COSTS, Biome.WATER, 2.0)
    movement._terrain_costs.cache_clear()

    def embark(*units):
        for unit in units:
            unit.water_affinity = True

    yield embark
    movement._terrain_costs.cache_clear()


# --- Une unité ---


def test_unit_walks_on_its_own_until_it_arrives():
    engine = make_engine()
    soldier = spawn(engine, at(0))
    plan = engine.orders.give([soldier], at(8))
    assert plan.turns == 3 and soldier.tile_id == at(3)  # le premier tour se joue tout de suite
    engine.end_turn()
    assert soldier.tile_id == at(3)  # elle avait déjà bougé
    engine.end_turn()
    assert soldier.tile_id == at(6) and engine.orders.is_marching(soldier)
    engine.end_turn()
    assert soldier.tile_id == at(8) and not engine.state.orders
    engine.end_turn()
    assert soldier.tile_id == at(8)


def test_the_player_keeps_the_hand_until_the_end_of_the_turn():
    engine = make_engine()
    soldier = spawn(engine, at(0))
    engine.orders.give([soldier], at(10))
    engine.end_turn()
    assert soldier.can_move()  # rien n'est joué au début du tour
    assert engine.move_unit(soldier, at(3, 2))  # un déplacement à la main annule l'ordre
    assert engine.orders.get(soldier) is None
    engine.end_turn()
    engine.end_turn()
    assert soldier.tile_id == at(3, 2)


def test_cancel_and_replace():
    engine = make_engine()
    soldier = spawn(engine, at(0))
    engine.orders.give([soldier], at(10))
    assert engine.orders.cancel([soldier]) == 1 and engine.orders.cancel([soldier]) == 0
    engine.orders.give([soldier], at(9))
    engine.orders.give([soldier], at(9, 4))
    assert engine.orders.get(soldier).goal == at(9, 4)


def test_order_disappears_with_its_unit():
    engine = make_engine()
    soldier, colon = spawn(engine, at(0)), spawn(engine, at(0, 4), UnitType.COLON)
    engine.orders.give([soldier], at(10))
    engine.orders.give([colon], at(10, 4))
    engine.remove_unit(soldier)
    assert engine.found_city(colon)
    assert not engine.state.orders


@pytest.mark.parametrize("prepare, reason", [
    (lambda e: setattr(e.state, "use_ti", True), "inconnue"),
    (lambda e: spawn(e, at(9), owner=1), "hors de portée"),
    (lambda e: spawn(e, at(9)), "occupée"),
    (lambda e: setattr(e.state.map.tiles[at(9)], "biome", Biome.WATER), "sur l'eau"),
])
def test_refusals_are_explained(prepare, reason):
    engine = make_engine()
    soldier = spawn(engine, at(0))
    soldier.water_affinity = False
    prepare(engine)
    plan = engine.orders.give([soldier], at(9))
    assert reason in plan.error and not engine.state.orders and soldier.tile_id == at(0)


def test_boat_refuses_the_land_and_foreign_units_obey_nobody():
    engine = make_engine(water={at(x) for x in range(12)})
    boat, foe = spawn(engine, at(0), UnitType.BOAT), spawn(engine, at(0, 4), owner=1)
    assert "à terre" in engine.orders.give([boat], at(5, 1)).error
    assert engine.orders.give([boat], at(9)).turns == 3
    assert engine.orders.give([foe], at(5, 4)).error


def test_peaceful_city_center_is_refused_but_crossed():
    engine = make_engine(height=1)
    engine.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    add_city(engine.state, 1, at(4))
    soldier = spawn(engine, at(0))
    assert "ville étrangère" in engine.orders.give([soldier], at(4)).error
    assert not engine.orders.give([soldier], at(7)).error
    assert soldier.tile_id == at(3)


def test_marching_never_attacks_nor_declares_war():
    """Ennemi sur le chemin, puis royaume en paix : l'unité attend sans se battre."""
    engine = make_engine(height=1)
    soldier = spawn(engine, at(0))
    engine.orders.give([soldier], at(8))
    foe = spawn(engine, at(5), owner=1)
    for _ in range(4):
        engine.orders.resume([soldier])
        engine.end_turn()
    assert foe.hp == foe.BASE_HP and soldier.tile_id == at(3)
    assert engine.orders.get(soldier).cut
    texts = news(engine)
    assert sum("chemin coupé" in text for text in texts) == 1  # annoncé une seule fois
    engine.remove_unit(foe)
    engine.end_turn()
    assert soldier.tile_id == at(6) and not engine.orders.get(soldier).cut


def test_intermediate_stops_capture_nothing():
    engine = make_engine(height=1)
    city = add_city(engine.state, 1, at(3))
    soldier = spawn(engine, at(0))
    engine.orders.give([soldier], at(9))
    for _ in range(6):
        engine.end_turn()
    assert soldier.tile_id == at(9) and city.owner == 1
    engine.orders.give([soldier], at(3))
    for _ in range(3):
        engine.end_turn()
    assert soldier.tile_id == at(3) and city.owner == 0  # c'était la destination


# --- Haltes ---


def test_new_enemy_in_sight_halts_once():
    engine = make_engine(height=5)
    soldier = spawn(engine, at(0))
    engine.orders.give([soldier], at(11))
    foe = spawn(engine, at(9, 1), owner=1)
    engine.end_turn()
    engine.end_turn()
    order = engine.orders.get(soldier)
    assert order.halt == FOE and not engine.orders.is_marching(soldier)
    assert ["ennemi en vue" in text for text in news(engine)] == [True]
    engine.end_turn()
    assert soldier.tile_id == at(6) and not news(engine)
    engine.orders.resume([soldier])  # repart aussitôt, et cet ennemi ne l'arrête plus
    assert soldier.tile_id != at(6)
    engine.end_turn()
    assert not news(engine)
    assert foe in engine.state.units


def test_enemies_known_when_the_order_is_given_do_not_halt():
    engine = make_engine()
    soldier = spawn(engine, at(0))
    spawn(engine, at(6, 4), owner=1)
    spawn(engine, at(4, 4), UnitType.COLON, owner=2)
    engine.orders.give([soldier], at(11))
    for _ in range(3):
        engine.end_turn()
    assert not engine.orders.get(soldier) or engine.orders.is_marching(soldier)
    assert not news(engine)


def place(engine, unit, tile_id):
    """Pose une unité ailleurs, sans déplacement."""
    engine.state.map.tiles[unit.tile_id].remove_unit(unit)
    engine.state.map.tiles[tile_id].add_unit(unit)


def test_attacked_unit_halts():
    engine = make_engine()
    soldier, foe = spawn(engine, at(0)), spawn(engine, at(4), owner=1)
    engine.orders.give([soldier], at(11, 4))
    place(engine, foe, min(engine.state.map.tiles[soldier.tile_id].neighbors))
    assert engine.attack_unit(foe, soldier.tile_id)["success"]
    assert engine.orders.get(soldier).halt == ATTACKED
    engine.end_turn()
    assert any("attaque subie" in text for text in news(engine))


def test_attacking_cancels_the_order():
    engine = make_engine()
    soldier, foe = spawn(engine, at(0)), spawn(engine, at(11, 4), owner=1)
    engine.orders.give([soldier], at(11))
    place(engine, foe, min(engine.state.map.tiles[soldier.tile_id].neighbors))
    assert engine.attack_unit(soldier, foe.tile_id)["success"]
    assert engine.orders.get(soldier) is None


@pytest.mark.parametrize("city_at, halts", [(at(8), True), (at(8, 4), False)])
def test_new_war_only_halts_when_it_threatens_the_route(city_at, halts):
    engine = make_engine(height=5)
    engine.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    add_city(engine.state, 1, city_at)
    for x in range(12):  # la route la plus courte passe par la première ligne
        tile = engine.state.map.tiles[at(x)]
        tile.constructions.append(Road(tile))
    archer = spawn(engine, at(0), UnitType.ARCHER)
    archer.max_distance = 1
    engine.orders.give([archer], at(11))
    engine.end_turn()
    assert engine.orders.is_marching(archer)
    engine.state.diplomacy.edit(0, 1).status = Status.WAR
    engine.orders.start_turn(0)
    assert (engine.orders.get(archer).halt == WAR) is halts
    assert any("guerre" in text for text in news(engine)) is halts


def test_hidden_enemy_halts_the_march():
    engine = make_engine(height=1)
    state = engine.state
    soldier = spawn(engine, at(0))
    spawn(engine, at(3), owner=1)
    state.use_fow = True
    state.update_fow()
    engine.orders.give([soldier], at(8))
    assert soldier.tile_id == at(2) and engine.orders.get(soldier).halt == HIDDEN
    assert sum("cachée" in text for text in news(engine)) == 1


# --- Plusieurs joueurs, sauvegarde ---


def test_orders_belong_to_their_player():
    engine = make_engine(humans=2)
    first, second = spawn(engine, at(0)), spawn(engine, at(0, 4), owner=1)
    engine.state.settled_kingdoms = set()
    add_city(engine.state, 0, at(0, 1))
    add_city(engine.state, 1, at(0, 3))
    engine.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    engine.orders.give([first], at(9))
    assert engine.orders.give([second], at(9, 4)).error  # pas à son tour
    engine.end_turn()
    assert engine.state.current_player == 1 and first.tile_id == at(3)
    engine.orders.give([second], at(9, 4))
    engine.end_turn()
    assert engine.state.current_player == 0 and second.tile_id == at(3, 4)
    engine.end_turn()
    assert first.tile_id == at(6) and second.tile_id == at(3, 4)


def test_orders_survive_a_save(tmp_path):
    from core.game_state import GameState
    from core.persistence import load_game, save_game

    state = GameState(80, 60, seed=3, tile_area=35, log=False)
    engine = GameEngine(state)
    engine.setup_start_units()
    colon = state.units[0]
    land = [t for t in state.map.tiles if t != colon.tile_id]
    goal = max(land, key=lambda t: state.map.dist(colon.tile_id, t))
    engine.orders.give([colon], goal)
    engine.orders.get(colon).foes = {4, 2}
    path = tmp_path / "partie.json"
    save_game(state, str(path))
    loaded = GameEngine(load_game(str(path)))
    assert loaded.state.orders == state.orders and loaded.state.orders
    for _ in range(3):
        engine.end_turn()
        loaded.end_turn()
    assert loaded.state.units[0].tile_id == colon.tile_id

    data = json.loads(path.read_text(encoding="utf-8"))
    del data["orders"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert load_game(str(path)).orders == {}


# --- Répartition ---


def test_assignment_is_optimal():
    rng = random.Random(1)
    for _ in range(80):
        rows, columns = rng.randint(1, 5), rng.randint(5, 7)
        costs = [[rng.randint(0, 30) for _ in range(columns)] for _ in range(rows)]
        chosen = assign(costs)
        assert len(set(chosen)) == rows
        best = min(
            sum(line[c] for line, c in zip(costs, picks))
            for picks in itertools.permutations(range(columns), rows)
        )
        assert sum(line[c] for line, c in zip(costs, chosen)) == best


def block(engine, count, kind=UnitType.SOLDIER, height=5):
    """Une troupe serrée au bord gauche."""
    return [spawn(engine, at(i // height, i % height), kind) for i in range(count)]


def play_until_done(engine, limit=25):
    turns = 0
    while engine.state.orders and turns < limit:
        engine.end_turn()
        turns += 1
    return turns


def test_group_gathers_around_the_goal():
    engine = make_engine()
    units = block(engine, 9)
    plan = engine.orders.give(units, at(8, 2))
    assert not plan.left_out and len(plan.routes) == 9
    turns = play_until_done(engine)
    tiles = {u.tile_id for u in units}
    assert len(tiles) == 9 and at(8, 2) in tiles
    # Les neuf places les plus proches : la tuile, ses 4 voisines, puis 4 des 8 suivantes
    assert sorted(engine.state.map.dist(at(8, 2), t) for t in tiles) == [0, 1, 1, 1, 1, 2, 2, 2, 2]
    assert turns == plan.turns  # durée annoncée, départ compris : le premier end_turn ne joue rien


def test_group_crosses_a_corridor_without_jamming():
    walls = {at(x, y) for x in (5, 6) for y in (0, 1, 3, 4)}
    engine = make_engine(water=walls)
    units = block(engine, 10)
    for unit in units:
        unit.water_affinity = False
    before = Movement.TERRAIN_COSTS[Biome.WATER]
    Movement.TERRAIN_COSTS[Biome.WATER] = float("inf")
    movement._terrain_costs.cache_clear()
    try:
        engine.orders.give(units, at(9, 2))
        play_until_done(engine)
    finally:
        Movement.TERRAIN_COSTS[Biome.WATER] = before
        movement._terrain_costs.cache_clear()
    assert not engine.state.orders
    assert all(u.tile_id % W >= 7 for u in units)


def test_result_does_not_depend_on_the_selection_order():
    results = []
    for shuffle in (1, 2):
        engine = make_engine()
        units = block(engine, 7)
        chosen = list(units)
        random.Random(shuffle).shuffle(chosen)
        engine.orders.give(chosen, at(9, 2))
        play_until_done(engine)
        results.append([u.tile_id for u in units])
    assert results[0] == results[1]


def test_nobody_stays_at_sea_when_the_goal_is_ashore(open_sea):
    """Île de quatre tuiles : la mer se traverse, mais on dort à terre, quitte à déborder."""
    island = {at(8, 1), at(8, 2), at(9, 1), at(9, 2)}
    sea = {at(x, y) for x in range(5, 12) for y in range(5)} - island
    engine = make_engine(water=sea)
    units = [*block(engine, 6), spawn(engine, at(5, 4), UnitType.BOAT)]
    open_sea(*units[:-1])
    plan = engine.orders.give(units, at(8, 2))
    assert plan.left_out == [units[-1]]  # un bateau ne débarque pas
    play_until_done(engine)
    ends = [u.tile_id for u in units[:-1]]
    assert not any(engine.state.map.tiles[t].is_water() for t in ends)
    assert set(ends) >= island and len(set(ends)) == 6


def test_narrow_crossing_does_not_jam(open_sea):
    """Une tuile de mer par tour, une seule file : les premières vont au fond et font de la place."""
    engine = make_engine(height=1, water={at(x) for x in range(4, 8)})
    units = [spawn(engine, at(x)) for x in range(4)]
    open_sea(*units)
    engine.orders.give(units, at(8))
    turns = play_until_done(engine)
    assert {u.tile_id for u in units} == {at(x) for x in range(8, 12)}
    assert turns < 15 and not news(engine)


def test_player_is_told_when_their_own_units_block_the_way():
    engine = make_engine(height=1)
    colon = spawn(engine, at(0), UnitType.COLON)
    colon.max_distance = 1
    engine.orders.give([colon], at(5))
    assert colon.tile_id == at(1)
    wall = spawn(engine, at(2))
    engine.end_turn()
    engine.end_turn()
    assert engine.orders.get(colon).stuck == 1 and not news(engine)  # l'attente peut être brève
    engine.end_turn()
    engine.end_turn()
    assert colon.tile_id == at(1) and engine.orders.get(colon).cut
    assert len(news(engine)) == 1
    engine.remove_unit(wall)
    engine.end_turn()
    assert colon.tile_id == at(2) and not engine.orders.get(colon).cut


def test_troops_that_cannot_sail_stay_home(monkeypatch):
    monkeypatch.setitem(Movement.TERRAIN_COSTS, Biome.WATER, float("inf"))
    movement._terrain_costs.cache_clear()
    engine = make_engine(water={at(5, y) for y in range(5)})
    units = [*block(engine, 3), spawn(engine, at(4, 4), UnitType.COLON)]
    for unit in units[:3]:
        unit.water_affinity = False
    plan = engine.orders.give(units, at(8, 2))
    assert plan.left_out == units[:3] and list(plan.routes) == units[3:]
    # Vers l'eau, chacun s'approche selon ce qu'il peut faire
    plan = engine.orders.plan(units, at(5, 2))
    assert not plan.left_out
    movement._terrain_costs.cache_clear()


def test_supplied_places_come_first():
    engine = make_engine(height=5)
    add_city(engine.state, 0, at(3, 2))
    supplied = Logistics.get_supplied_tiles(engine.state, 0)
    units = block(engine, 4)
    plan = engine.orders.plan(units, at(7, 2))
    ends = {route.legs[-1][-1] for route in plan.routes.values()}
    assert at(7, 2) not in supplied and at(7, 2) in ends  # la tuile demandée est toujours servie
    assert ends - {at(7, 2)} <= supplied
    colons = [spawn(engine, at(1, y), UnitType.COLON) for y in range(4)]  # autonomes
    ends = {r.legs[-1][-1] for r in engine.orders.plan(colons, at(7, 2)).routes.values()}
    assert not ends <= supplied | {at(7, 2)}


def test_lost_place_is_replaced():
    engine = make_engine()
    units = block(engine, 3)
    engine.orders.give(units, at(9, 2))
    lost = engine.orders.get(units[0]).target
    intruder = spawn(engine, lost, UnitType.COLON)
    play_until_done(engine)
    tiles = {u.tile_id for u in units}
    assert not engine.state.orders and len(tiles) == 3 and intruder.tile_id == lost
    assert all(engine.state.map.dist(at(9, 2), t) <= 2 for t in tiles)


def test_two_groups_do_not_share_places():
    engine = make_engine()
    units = block(engine, 8)
    engine.orders.give(units[:4], at(8, 2))
    engine.orders.give(units[4:], at(8, 1))
    targets = [order.target for order in engine.state.orders.values()]
    assert len(targets) == len(set(targets)) == 8


@pytest.mark.parametrize("repairing", [False, True])
def test_a_settled_group_does_not_disturb_the_next_one(repairing):
    """Une unité déjà sur place perd son ordre pendant que les autres groupes se réorganisent."""
    engine = make_engine()
    settled, walker = spawn(engine, at(0)), spawn(engine, at(0, 4))
    engine.orders.give([settled], at(8))
    engine.orders.give([walker], at(8, 4))
    engine.end_turn()
    first, second = engine.orders.get(settled), engine.orders.get(walker)
    first.goal = first.target = settled.tile_id  # arrivée, sans que l'horaire le sache
    first.legs = second.legs = ()
    finder = Pathfinder(engine.state, 0)
    finish(engine.orders._rescheduling([settled, walker], finder, repairing))
    assert engine.orders.get(settled) is None
    assert engine.orders.is_marching(walker) and second.legs


def test_group_never_attacks():
    engine = make_engine()
    units = block(engine, 3)
    foe = spawn(engine, at(1, 0), owner=1)
    plan = engine.orders.give(units, foe.tile_id)
    assert "ennemi" in plan.error and foe.hp == foe.BASE_HP
    assert not engine.state.orders and not any(u.has_moved for u in units)
