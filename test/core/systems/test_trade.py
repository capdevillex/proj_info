"""Tests des marchands, qui équilibrent les réseaux de villes d'un royaume."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.persistence import load_game, save_game
from world.construction import Road
from world.unit import UnitType

LENGTH = 13


def make_game(water=()):
    """Deux villes du joueur aux deux bouts d'un couloir ; la première a trop de bois."""
    engine = GameEngine(make_state(make_grid_map(LENGTH, 1, water=water), ai_kingdoms=1))
    west = add_city(engine.state, 0, 0, [1])
    east = add_city(engine.state, 0, LENGTH - 1, [LENGTH - 2])
    west.stock["wood"] = 20
    return engine, west, east


def trade(engine, turns):
    for _ in range(turns):
        engine.trade.update(engine.state)
        for unit in engine.state.units:
            unit.reset_turn()


def test_balances_two_cities():
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 1)
    assert merchant.cargo == {"wood": 10} and west.stock["wood"] == 10
    trade(engine, 5)
    assert merchant.cargo == {} and east.stock["wood"] == 10


def test_stays_idle_once_balanced():
    engine, west, east = make_game()
    west.stock["wood"] = east.stock["wood"] = 12
    merchant = engine.spawn_unit(UnitType.MERCHANT, 5, 0)
    trade(engine, 3)
    assert merchant.tile_id == 5 and merchant.cargo == {}


def test_two_merchants_do_not_carry_the_same_surplus():
    engine, west, east = make_game()
    for tile_id in (1, 2):
        engine.spawn_unit(UnitType.MERCHANT, tile_id, 0)
    trade(engine, 8)
    assert (west.stock["wood"], east.stock["wood"]) == (10, 10)


def test_load_is_limited(monkeypatch):
    monkeypatch.setattr(gc, "MERCHANT_CAPACITY", 6)
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 1)
    assert sum(merchant.cargo.values()) == 6


def test_crosses_the_sea():
    engine, west, east = make_game(water=range(4, 9))
    engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 8)
    assert east.stock["wood"] == 10


def test_never_blocks_a_city_center():
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 5, 0)
    for _ in range(8):
        trade(engine, 1)
        assert merchant.tile_id not in (0, LENGTH - 1)


def test_enters_a_territory_from_beside_the_center():
    """Coincé entre le centre, interdit, et des tuiles plus lointaines, il ne livrait jamais."""
    engine = GameEngine(make_state(make_grid_map(3, 3), ai_kingdoms=1))
    city = add_city(engine.state, 0, 4, [3])
    merchant = engine.spawn_unit(UnitType.MERCHANT, 5, 0)  # de l'autre côté du centre
    merchant.cargo, merchant.target_id = {"wood": 7}, city.id
    trade(engine, 3)
    assert merchant.cargo == {} and city.stock["wood"] == 7


def test_delivers_elsewhere_when_the_destination_is_lost():
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 1)
    engine.capture_city(east, 1)
    trade(engine, 4)
    assert merchant.cargo == {} and west.stock["wood"] == 20 and east.stock["wood"] == 0


def test_a_merchant_moved_by_hand_does_not_move_again():
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 4, 0)
    assert engine.move_unit(merchant, 6)
    engine.trade.update(engine.state)
    assert merchant.tile_id == 6


def test_never_serves_another_kingdom():
    engine, west, east = make_game()
    engine.capture_city(east, 1)
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 5)
    assert merchant.cargo == {} and east.stock["wood"] == 0


def pave(engine, tile_ids):
    for tile_id in tile_ids:
        tile = engine.state.map.tiles[tile_id]
        tile.constructions.append(Road(tile))


def test_is_useless_within_a_single_network():
    engine, west, east = make_game()
    pave(engine, range(1, LENGTH - 1))
    merchant = engine.spawn_unit(UnitType.MERCHANT, 5, 0)
    trade(engine, 3)
    assert merchant.tile_id == 5 and merchant.cargo == {}


def test_balances_networks_rather_than_cities():
    engine, west, east = make_game()
    middle = add_city(engine.state, 0, 4, [3])
    pave(engine, range(1, 4))
    engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 8)
    # Un tiers de la capacité du royaume est à l'est, le reste est commun aux deux autres
    assert east.stock["wood"] == 6 and west.stock["wood"] + middle.stock["wood"] == 14


def test_never_carries_gold():
    engine, west, east = make_game()
    west.stock.update(wood=0, gold=100)
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    trade(engine, 3)
    assert merchant.cargo == {} and east.stock["gold"] == 0


@pytest.mark.parametrize("linked", [False, True])
def test_gold_loaded_in_an_old_save_is_delivered(linked):
    engine, west, east = make_game()
    if linked:  # la livraison a lieu même si la route a rendu le marchand inutile
        pave(engine, range(1, LENGTH - 1))
    merchant = engine.spawn_unit(UnitType.MERCHANT, 1, 0)
    merchant.cargo, merchant.source_id, merchant.target_id = {"gold": 12, "wood": 3}, west.id, east.id
    west.stock["wood"] = 0
    trade(engine, 6)
    assert merchant.cargo == {}
    assert engine.state.player_resources[0]["gold"] == 12
    assert engine.state.player_resources[0]["wood"] == 3


def test_plays_at_the_end_of_the_round_without_attrition():
    engine, west, east = make_game()
    merchant = engine.spawn_unit(UnitType.MERCHANT, 6, 0)
    for _ in range(12):
        engine.end_turn()
    assert merchant.hp == merchant.BASE_HP and east.stock["wood"] > 12  # plus que sa production


def test_is_saved_with_its_cargo(tmp_path):
    from core.game_state import GameState

    state = GameState(60, 40, 7, tile_area=35, log=False)
    engine = GameEngine(state)
    tile = next(t for t in state.map.tiles.values() if not t.is_water())
    merchant = engine.spawn_unit(UnitType.MERCHANT, tile.id, 0)
    merchant.cargo, merchant.source_id, merchant.target_id = {"iron": 4}, 1, 2
    save_game(state, str(tmp_path / "p.json"))
    [loaded] = load_game(str(tmp_path / "p.json")).units
    assert vars(loaded) == vars(merchant)
