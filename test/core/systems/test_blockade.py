"""Tests du blocus naval : ce qui coupe une liaison, ce qu'il advient des stocks, qui l'apprend."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from core.relations import Status
from core.systems.networks import city_networks
from core.systems.sea_routes import all_sea_routes, cut_routes, sea_routes
from world.construction import Port, Road
from world.unit import UnitType

WIDTH = 9


@pytest.fixture
def engine():
    """Trois lignes de 9 tuiles : ports du joueur en 11 et 15, mer de 12 à 14 (et 21 à 23)."""
    water = {3, 4, 5, 12, 13, 14}
    state = make_state(make_grid_map(WIDTH, 3, water=water), ai_kingdoms=2)
    for center, port in ((10, 11), (16, 15)):
        city = add_city(state, 0, center, [center - 1, center + 1])
        city.name = f"V{center}"
        city.stock.update(wood=10, food=20, gold=20)
        tile = state.map.tiles[port]
        tile.constructions.append(Port(tile))
    return GameEngine(state)


def groups(engine):
    return [[c.center_tile_id for c in n.cities] for n in city_networks(engine.state, 0)]


def news(engine, kingdom_id=0):
    return [text for text, _ in engine.diplomacy.pop_news(kingdom_id) if "locus" in text]


def strait(engine, *boats, owner=1, unit_type=UnitType.BOAT):
    return [engine.spawn_unit(unit_type, t, owner) for t in boats]


def close_detour(engine):
    """Ne laisse que la mer de la ligne du milieu."""
    from world.biome import Biome
    for t in (3, 4, 5):
        engine.state.map.tiles[t].biome = Biome.MOUNTAIN


def test_a_warship_on_the_only_way_cuts_the_link(engine):
    close_detour(engine)
    assert groups(engine) == [[10, 16]]
    [boat] = strait(engine, 13)
    [route] = cut_routes(engine.state)
    assert groups(engine) == [[10], [16]] and sea_routes(engine.state) == []
    assert (route.blockers, route.water) == ((boat,), (12, 13, 14))
    engine.remove_unit(boat)
    assert groups(engine) == [[10, 16]] and cut_routes(engine.state) == []


def test_another_free_way_avoids_the_blockade(engine):
    engine.state.map.tiles[11].neighbors |= {3}  # détour de même longueur par la ligne du haut
    engine.state.map.tiles[3].neighbors |= {11}
    engine.state.map.tiles[5].neighbors |= {15}
    engine.state.map.tiles[15].neighbors |= {5}
    strait(engine, 13)
    [route] = sea_routes(engine.state)
    assert set(route.water) == {3, 4, 5} and groups(engine) == [[10, 16]]
    strait(engine, 4)
    assert groups(engine) == [[10], [16]]


@pytest.mark.parametrize("unit_type", [UnitType.PLANE, UnitType.SOLDIER, UnitType.COLON])
def test_only_warships_blockade(engine, unit_type):
    close_detour(engine)
    [unit] = strait(engine, 13, unit_type=UnitType.PLANE)
    engine.remove_unit(unit)
    unit = strait(engine, 8, unit_type=unit_type)[0]
    engine.state.map.tiles[8].remove_unit(unit)
    unit.tile_id = 13  # en vol, ou embarquée
    engine.state.map.tiles[13].add_unit(unit)
    assert groups(engine) == [[10, 16]]


def test_only_enemies_blockade(engine):
    close_detour(engine)
    strait(engine, 13)
    engine.state.diplomacy.edit(0, 1).status = Status.NEUTRAL
    assert groups(engine) == [[10, 16]]
    engine.state.diplomacy.edit(0, 1).status = Status.WAR
    assert groups(engine) == [[10], [16]]


def test_an_escort_keeps_the_way_open(engine):
    close_detour(engine)
    strait(engine, 13, owner=0)
    [enemy] = strait(engine, 4, owner=1, unit_type=UnitType.PLANE)
    assert not engine.move_unit(enemy, 13)  # une tuile n'accueille qu'une unité
    assert groups(engine) == [[10, 16]]


def test_nothing_is_lost_nor_doubled_when_the_network_splits_and_joins(engine):
    close_detour(engine)
    state = engine.state
    west, east = state.cities
    total = lambda: sum(c.stock["wood"] for c in state.cities)
    [boat] = strait(engine, 13)
    assert total() == 20
    engine.end_turn()  # chaque ville garde sa part, et ce qu'elle produit
    assert (west.stock["wood"], east.stock["wood"]) == (11, 11)
    networks = city_networks(state, 0)
    networks[0].pay({"wood": 11})
    assert not networks[1].cities[0].stock["wood"] < 11 and total() == 11
    engine.remove_unit(boat)
    assert [n["wood"] for n in city_networks(state, 0)] == [11]
    engine.end_turn()
    assert total() == 13


def test_a_road_keeps_cities_linked_and_the_news_says_so(engine):
    close_detour(engine)
    tiles = engine.state.map.tiles
    for t in (10, 19, 20, 21, 22, 23, 24, 25, 16):
        tiles[t].constructions.append(Road(tiles[t]))
    strait(engine, 13)
    assert groups(engine) == [[10, 16]] and cut_routes(engine.state)
    assert news(engine) == ["Blocus : liaison V10 – V16 coupée par un navire de IA 1 (reliées autrement)"]


def test_players_hear_of_the_start_and_the_end_once(engine):
    close_detour(engine)
    [boat] = strait(engine, 13)
    [text] = news(engine)
    assert text.startswith("Blocus : liaison V10 – V16 coupée par un navire de ")
    engine.end_turn()
    assert news(engine) == []
    engine.remove_unit(boat)
    assert news(engine) == ["Blocus levé : liaison V10 – V16 rétablie"]


def test_a_hidden_ship_is_not_named(engine):
    close_detour(engine)
    engine.state.use_fow = True
    for city in engine.state.cities:
        city.tile_ids -= {11, 15}
        city.tile_ids |= {11, 15} & engine.state.map.tiles[city.center_tile_id].neighbors
    strait(engine, 13)
    assert "un navire que vous ne voyez pas" in news(engine)[0]


def test_losing_a_port_is_not_the_end_of_a_blockade(engine):
    close_detour(engine)
    strait(engine, 13)
    news(engine)
    engine.state.cities[1].owner = 2
    engine.end_turn()
    assert news(engine) == [] and engine.state.blockades == {}


def test_the_blocker_is_told_only_if_it_knows_the_link(engine):
    close_detour(engine)
    state = engine.state
    for kingdom in state.kingdoms:
        kingdom.is_ai = False
    state.use_ti = True
    [boat] = strait(engine, 13)
    assert news(engine, 1) == [] and state.blockades == {(11, 15): [0]}
    engine.remove_unit(boat)
    state.kingdom_discovered[1] = -1
    strait(engine, 13)
    assert news(engine, 1)[0].startswith("Votre blocus coupe la liaison V10 – V16")
    assert news(engine, 2) == []


def test_unseen_ships_can_be_ignored(engine):
    close_detour(engine)
    strait(engine, 13)
    assert all_sea_routes(engine.state)[0].blockers
    assert not all_sea_routes(engine.state, lambda tile_id: False)[0].blockers
