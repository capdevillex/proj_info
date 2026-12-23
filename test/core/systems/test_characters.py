"""Les personnages en jeu : recrutement, nomination, et conduite d'une ville ou d'un groupe."""
import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.characters.model import (
    EXPLORE, FORBIDDEN, LIMITS, PROPOSE, Character,
)
from core.game_engine import GameEngine
from core.game_state import GameState
from core.persistence import load_game, save_game, serialize
from core.relations import Status
from world.resources import Resource
from world.unit import UnitType

WIDTH = 16


def make_engine(*, war: bool = True):
    """Grille 16 x 6 ; ville du joueur à gauche, ville d'une IA à droite, tout est découvert."""
    state = make_state(make_grid_map(WIDTH, 6), ai_kingdoms=1)
    if not war:
        state.diplomacy.default = Status.NEUTRAL
    home = WIDTH * 2 + 2
    add_city(state, 0, home, [home - 1, home + 1, home - WIDTH, home + WIDTH])
    far = WIDTH * 2 + 13
    add_city(state, 1, far, [far - 1, far + 1])
    for tile_id in (home - 1, home + 1):
        state.map.tiles[tile_id].resource = Resource.FOOD2
    engine = GameEngine(state)
    state.discovered = (1 << len(state.map.tiles)) - 1
    stock = state.player_resources[0]
    stock.update(gold=80, wood=15, stone=10, iron=10, food=10)
    return engine


def add(engine, role: str, **values) -> Character:
    roster = engine.state.roster
    base = dict(id=roster.next_id, owner=0, name=f"Test {roster.next_id}", gender="f", age=30,
                seed=1, affinity=role, capacity=3, reactivity=3,
                trait={"governor": "agronome", "general": "intendant",
                       "explorer": "survivant"}[role])
    character = Character(**{**base, **values})
    roster.characters[character.id] = character
    roster.next_id += 1
    return character


def home_of(engine):
    return engine.state.cities[0]


def play(engine, turns: int = 1):
    for _ in range(turns):
        engine.characters.end_turn(0)
        for unit in engine.state.units:
            unit.reset_turn()
        engine.state.turn += 1
        engine._settle_occupations(0)  # les villes occupées depuis un tour sont prises


def gold(engine):
    return engine.state.player_resources[0]["gold"]


# ---------- Recrutement et nomination ----------


def test_recruiting_costs_its_price_and_removes_the_candidate():
    engine = make_engine()
    index, candidate = engine.characters.candidates(0)[0]
    character = engine.characters.recruit(0, index)
    assert character.name == candidate.name and gold(engine) == 80 - candidate.price
    assert engine.characters.of(0) == [character]
    assert index not in dict(engine.characters.candidates(0))
    assert "ne se présente plus" in engine.characters.recruit_error(0, index)


def test_refused_without_gold_or_city():
    engine = make_engine()
    index, candidate = engine.characters.candidates(0)[0]
    engine.state.player_resources[0]["gold"] = 0
    assert "Il faut" in engine.characters.recruit_error(0, index)
    assert engine.characters.recruit(0, index) is None
    assert engine.characters.recruit_error(1, index) is not None  # pas les IA


def test_one_per_city_and_one_per_group():
    engine = make_engine()
    first, second = add(engine, "governor"), add(engine, "governor")
    city = home_of(engine)
    assert engine.characters.appoint_city(first.id, city, 0)
    assert engine.characters.appoint_city(second.id, city, 0)
    assert first.city is None and second.city == city.id
    units = [engine.spawn_unit(UnitType.SOLDIER, t, 0) for t in (3, 4)]
    a, b = add(engine, "general"), add(engine, "general")
    assert engine.characters.appoint_group(a.id, units, 0)
    assert engine.characters.appoint_group(b.id, units[:1], 0)
    assert a.units == [units[1].id] and b.units == [units[0].id]
    assert not engine.characters.appoint_city(a.id, engine.state.cities[1], 0)


def test_a_group_has_a_size_limit():
    engine = make_engine()
    chief = add(engine, "general", capacity=1)
    units = [engine.spawn_unit(UnitType.SOLDIER, t, 0) for t in range(5)]
    assert "4 unités au plus" in engine.characters.appoint_group_error(chief.id, units, 0)


# ---------- Gouverneur ----------


def test_the_governor_builds_within_budget_and_reserves():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    governor.settings.update(recruit=FORBIDDEN, land="never", roads="none")
    play(engine)
    built = [c.name for t in engine.state.map.tiles.values() for c in t.constructions]
    assert "Ferme" in built
    for line in governor.reports:
        assert line[1] != "proposal"
    spent = governor.spent
    assert spent.get("gold", 0) <= governor.settings["budget_gold"]


def test_reserves_block_and_are_reported():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    governor.settings.update(reserve_wood=100, reserve_gold=1000, land="balance")
    before = dict(engine.state.player_resources[0])
    play(engine)
    after = dict(engine.state.player_resources[0])
    assert after["wood"] == before["wood"]
    assert after["gold"] == before["gold"] - governor.salary
    assert any(line[1] == "blocked" for line in governor.reports)


def test_no_spending_at_all_under_the_emergency_order():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    engine.characters.emergency(0, "no_spend")
    before = dict(engine.state.player_resources[0])
    play(engine)
    after = dict(engine.state.player_resources[0])
    assert after == {**before, "gold": before["gold"] - governor.salary}
    engine.characters.emergency(0, None)
    play(engine)
    assert engine.state.player_resources[0]["wood"] < before["wood"]


def test_garrison_follows_the_recruit_mode():
    for mode, limit, expected in ((FORBIDDEN, 3, 0), (LIMITS, 0, 0), (LIMITS, 2, 2)):
        engine = make_engine(war=False)
        governor = add(engine, "governor")
        engine.characters.appoint_city(governor.id, home_of(engine), 0)
        governor.settings.update(recruit=mode, limit_size=limit, garrison=2, budget_gold=100,
                                 budget_materials=100, reserve_gold=0)
        for tile_id in (WIDTH + 2, WIDTH * 3 + 2):  # de quoi payer la solde et l'entretien
            engine.state.map.tiles[tile_id].resource = Resource.GOLD3
        home_of(engine).calculate_production(engine.state.map)
        engine.state.player_resources[0].update(gold=100, iron=20, wood=40)
        play(engine, 3)
        assert len([u for u in engine.state.units if u.owner == 0]) == expected, (mode, limit)
        assert len(governor.units) == expected


def test_propose_only_does_nothing_until_accepted():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    engine.characters.set_setting(governor.id, "activity", PROPOSE, 0)
    before = dict(engine.state.player_resources[0])
    play(engine)
    assert governor.proposals
    assert dict(engine.state.player_resources[0])["wood"] == before["wood"]
    count = len(governor.proposals)
    assert engine.characters.accept(governor.id, 0, 0)
    assert len(governor.proposals) == count - 1
    assert dict(engine.state.player_resources[0]) != before


def test_paused_means_neither_paid_nor_acting():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    engine.characters.set_setting(governor.id, "activity", "pause", 0)
    before = dict(engine.state.player_resources[0])
    play(engine)
    assert dict(engine.state.player_resources[0]) == before


def test_unpaid_salary_stops_him_without_debt():
    engine = make_engine()
    governor = add(engine, "governor")
    engine.characters.appoint_city(governor.id, home_of(engine), 0)
    engine.state.player_resources[0]["gold"] = 0
    play(engine)
    assert gold(engine) == 0 and "impayée" in governor.reports[0][2]


# ---------- Mort et survie ----------


@pytest.mark.parametrize("roll, alive", [(0.0, False), (0.99, True)])
def test_a_captured_city_may_kill_its_governor(monkeypatch, roll, alive):
    engine = make_engine()
    governor = add(engine, "governor")
    city = home_of(engine)
    engine.characters.appoint_city(governor.id, city, 0)
    monkeypatch.setattr(engine.state.rng, "random", lambda: roll)
    engine.capture_city(city, 1)
    assert (governor.id in engine.state.roster.characters) is alive
    assert governor.city is None


# ---------- Déterminisme ----------


def real_game() -> GameEngine:
    """Petite partie réelle : un joueur avec sa ville, un gouverneur et un explorateur."""
    state = GameState(80, 60, seed=3, tile_area=35, log=False)
    engine = GameEngine(state)
    engine.setup_start_units()
    assert engine.found_city(state.units[0])
    state.player_resources[0].update(gold=90, wood=15, stone=10, iron=10)
    center = state.cities[0].center_tile_id
    free = next(t for t in state.map.tiles.values()
                if t.id != center and not t.is_water() and not t.has_units()
                and state.map.dist(center, t.id) == 1)
    for role in ("governor", "explorer"):
        index = next(i for i, c in engine.characters.candidates(0) if c.affinity == role)
        chosen = engine.characters.recruit(0, index)
        if role == "governor":
            engine.characters.appoint_city(chosen.id, state.cities[0], 0)
        else:
            unit = engine.spawn_unit(UnitType.CAVALRY, free.id, 0)
            engine.characters.appoint_group(chosen.id, [unit], 0)
    return engine


def test_a_reloaded_game_takes_the_same_decisions(tmp_path):
    engine = real_game()
    for _ in range(4):
        engine.end_turn()
    path = str(tmp_path / "partie.json")
    save_game(engine.state, path)
    for _ in range(6):
        engine.end_turn()
    first = serialize(engine.state)

    again = GameEngine(load_game(path))
    assert again.state.roster.characters
    for _ in range(6):
        again.end_turn()
    second = serialize(again.state)
    for key in ("characters", "units", "cities", "constructions", "resources"):
        assert second[key] == first[key], key


def test_old_saves_have_no_character(tmp_path):
    state = real_game().state
    path = str(tmp_path / "partie.json")
    data = save_game(state, path)
    del data["characters"]
    (tmp_path / "partie.json").write_text(__import__("json").dumps(data), encoding="utf-8")
    assert load_game(path).roster.characters == {}
