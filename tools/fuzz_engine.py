"""
Explorateur du moteur : des actions au hasard, légales ou non, et des invariants après chaque tour.

    python tools/fuzz_engine.py --seeds 0-199 --turns 60 --jobs 5

Tout le hasard vient de la seed : une panne se rejoue avec la même commande. Les personnages, les
ports, les technologies et les armées sont donnés d'office pour atteindre vite les règles de fin
de partie. Rien n'est écrit hors d'un dossier temporaire.
"""

import argparse
import contextlib
import io
import json
import os
import random
import sys
import tempfile
import traceback
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import GameConfig as gc
from core.ai.factory import register_controllers
from core.characters.model import MISSIONS, PRESETS
from core.characters.service import EMERGENCIES
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import Difficulty, GameSettings, add_kingdoms
from core.persistence import load_game, save_game, serialize
from core.relations import Proposal, Status
from core.systems import diplomacy as rules
from core.systems.movement import Movement
from core.systems.networks import all_networks, city_networks
from core.treasury import RESOURCES
from world.biome import Biome
from world.city import City
from world.construction import CONSTRUCTION_CLASSES
from world.technology import TECH_TREE
from world.unit import Unit, UnitType

# Traces que le moteur écrit quand il avale une exception
_SWALLOWED = ("Traceback", "Erreur pendant le tour", "Abonné aux actions en erreur")
_KINDS = (rules.PEACE, rules.ALLIANCE, rules.TRADE, rules.EXCHANGE, rules.MAP, rules.VISION)


class Failure(Exception):
    """Invariant rompu ou exception, avec de quoi la rejouer."""


def new_game(rng: random.Random, seed: int) -> GameEngine:
    """Partie aux réglages tirés au hasard."""
    Unit._unit_counter = City._next_id = 0
    settings = GameSettings(
        humans=rng.choice((1, 1, 2, 3)), ai_kingdoms=rng.randint(0, 3),
        city_states=rng.randint(0, 2), seed=seed % 1000,
        difficulty=rng.choice(list(Difficulty)), map_size=MapSize.MEDIUM,
    )
    state = GameState(*settings.map_size.dimensions, settings.seed, tile_area=gc.TILE_AVG_AREA,
                      log=False)
    add_kingdoms(state, settings)
    state.use_fow = state.use_ti = rng.random() < 0.8
    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    engine.setup_ruins()
    register_controllers(engine)
    state.update_fow()
    return engine


# ---------- Coups de pouce ----------


def _befriend(engine, rng, player) -> None:
    """Conclut d'office une alliance, ou un commerce, qu'il faudrait des tours pour obtenir."""
    state = engine.state
    others = [k.kingdom_id for k in state.kingdoms
              if k.kingdom_id != player and not k.is_city_state]
    if not others:
        return
    other = rng.choice(others)
    state.diplomacy.met.setdefault(player, set()).add(other)
    state.diplomacy.met.setdefault(other, set()).add(player)
    relation = state.diplomacy.edit(player, other)
    relation.status, relation.since = rng.choice((Status.ALLIANCE, Status.NEUTRAL)), state.turn
    relation.trade = rng.random() < 0.5


def _muster(engine, rng, player, city) -> None:
    """Trois soldats côte à côte, et la technologie pour les réunir."""
    state = engine.state
    state.get_kingdom(player).researched.add("phalanx")
    for tile_id in sorted(city.tile_ids):
        free = [n for n in sorted({tile_id, *state.map.tiles[tile_id].neighbors})
                if not state.map.tiles[n].has_units() and not state.map.tiles[n].is_water()]
        if len(free) >= 3 and tile_id in free:
            group = [tile_id] + [n for n in free if n != tile_id][:2]
            soldiers = [engine.spawn_unit(UnitType.SOLDIER, t, player) for t in group]
            engine.form_phalanx(soldiers, player, soldiers[0])
            return


def enrich(engine: GameEngine, rng: random.Random, player: int) -> None:
    """Donne au joueur de quoi atteindre les règles que peu de tours n'atteindraient pas."""
    state = engine.state
    cities = state.get_cities_by_owner(player)
    if not cities:
        return
    roll = rng.random()
    if roll < 0.3:
        city = rng.choice(cities)
        for name in RESOURCES:
            city.stock[name] += rng.randint(20, 200)
    elif roll < 0.4:
        state.get_kingdom(player).researched.add(rng.choice(sorted(TECH_TREE)))
    elif roll < 0.55:
        tiles = [t for c in cities for t in c.tile_ids if not state.map.tiles[t].has_units()]
        if tiles:
            engine.spawn_unit(rng.choice((UnitType.SOLDIER, UnitType.ARCHER, UnitType.CAVALRY,
                                          UnitType.ARTILLERY)), rng.choice(sorted(tiles)), player)
    elif roll < 0.6:  # un ennemi surgit chez lui
        others = [k.kingdom_id for k in state.kingdoms if k.kingdom_id != player]
        city = rng.choice(cities)
        near = [n for n in state.map.tiles[city.center_tile_id].neighbors
                if not state.map.tiles[n].has_units() and not state.map.tiles[n].is_water()]
        if others and near:
            engine.spawn_unit(UnitType.SOLDIER, rng.choice(sorted(near)), rng.choice(others))
    elif roll < 0.63:
        _muster(engine, rng, player, rng.choice(cities))
    elif roll < 0.66:
        _befriend(engine, rng, player)


# ---------- Actions au hasard ----------


def _some_tile(engine, rng, around=None) -> int:
    """Une tuile, le plus souvent proche de `around`."""
    tiles = engine.state.map.tiles
    if around is None or rng.random() < 0.2:
        return rng.randrange(max(tiles) + 2)  # y compris une tuile qui n'existe pas
    tile_id = around
    for _ in range(rng.randint(0, 3)):
        tile_id = rng.choice(sorted(tiles[tile_id].neighbors) or [tile_id])
    return tile_id


def act(engine: GameEngine, rng: random.Random, player: int, journal: list) -> None:
    """Une action du joueur courant ; le moteur peut la refuser, jamais s'y perdre."""
    state = engine.state
    units = [u for u in state.units if u.owner == player]
    cities = state.get_cities_by_owner(player)
    others = [k.kingdom_id for k in state.kingdoms if k.kingdom_id != player]
    unit = rng.choice(units) if units else None
    city = rng.choice(state.cities) if state.cities and rng.random() < 0.1 else (
        rng.choice(cities) if cities else None)
    other = rng.choice(others) if others else None
    here = unit.tile_id if unit else (city.center_tile_id if city else None)
    mine = engine.characters.of(player)
    character = rng.choice(mine) if mine else None
    name = rng.choice(_ACTIONS)
    journal.append((state.turn, player, name))
    if name == "move" and unit and unit.can_move():
        reachable = sorted(Movement.get_reachable_tiles(state, unit))
        if reachable and rng.random() < 0.85:
            engine.move_unit(unit, rng.choice(reachable))
        else:
            engine.move_unit(unit, _some_tile(engine, rng, here))
    elif name == "attack" and unit:
        targets = sorted(
            t for t in Movement.get_attackable_tiles(state.map, unit)
            if state.map.tiles[t].has_units() and state.map.tiles[t].units[0].owner != player
        )
        engine.attack_unit(unit, rng.choice(targets) if targets else _some_tile(engine, rng, here))
    elif name == "buy_unit":
        tile = rng.choice(sorted(city.tile_ids)) if city and rng.random() < 0.8 else _some_tile(engine, rng, here)
        engine.buy_unit(rng.choice(list(UnitType)), tile, player)
    elif name == "buy_tile" and city:
        border = sorted({n for t in city.tile_ids for n in state.map.tiles[t].neighbors} - city.tile_ids)
        engine.buy_tile(rng.choice(border) if border else here, city, player)
    elif name == "build":
        tile = state.map.tiles.get(
            rng.choice(sorted(city.tile_ids)) if city and rng.random() < 0.8 else _some_tile(engine, rng, here))
        if tile:
            engine.build_construction(tile, rng.choice(sorted(CONSTRUCTION_CLASSES)), player)
    elif name == "found" and units:
        colons = [u for u in units if u.unit_type is UnitType.COLON]
        engine.found_city(rng.choice(colons) if colons else unit)
    elif name == "warehouse" and city:
        rng.choice((lambda: engine.upgrade_warehouse(city, player),
                    lambda: engine.upgrade_all_warehouses(player)))()
    elif name == "reserve" and city:
        resource = rng.choice(RESOURCES)
        engine.set_reserve(city, resource, rng.randint(0, 80), player)
        engine.set_all_reserves(resource, rng.random(), player)
    elif name == "appease" and city:
        engine.appease_city(city, player)
    elif name == "disband" and units:
        engine.disband_units(rng.sample(units, rng.randint(1, min(3, len(units)))), player)
    elif name == "phalanx" and units:
        soldiers = [u for u in units if u.unit_type is UnitType.SOLDIER]
        if soldiers:
            engine.form_phalanx([rng.choice(soldiers)] if rng.random() < 0.7
                                else rng.sample(soldiers, min(3, len(soldiers))), player)
    elif name == "research":
        tech = rng.choice(sorted(TECH_TREE))
        rng.choice((engine.start_research, engine.queue_research, engine.unqueue_research,
                    lambda k, t: engine.move_research(k, t, rng.choice((-1, 1)))))(player, tech)
    elif name == "war" and other is not None:
        engine.diplomacy.declare_war(player, other)
    elif name == "diplomacy" and other is not None:
        engine.diplomacy.propose(Proposal(
            rng.choice(_KINDS), player, other, state.turn, rng.choice((0, 0, 20, 100)),
            rng.choice(("wood", "stone", "iron", "food")), rng.random() < 0.5))
    elif name == "answer":
        offers = engine.diplomacy.received(player)
        if offers:
            engine.diplomacy.answer(rng.choice(offers), rng.random() < 0.6)
    elif name == "break" and other is not None:
        rng.choice((engine.diplomacy.break_alliance, engine.diplomacy.end_trade,
                    engine.diplomacy.give))(player, other)
    elif name == "march" and units:
        group = rng.sample(units, rng.randint(1, min(4, len(units))))
        engine.orders.give(group, _some_tile(engine, rng, here) if rng.random() < 0.5
                           else rng.choice(sorted(state.map.tiles)))
    elif name == "order" and units:
        rng.choice((engine.orders.cancel, engine.orders.resume))([unit])
    elif name == "recruit":
        engine.characters.recruit(player, rng.randrange(6))
    elif name == "appoint" and character:
        if city and rng.random() < 0.5:
            engine.characters.appoint_city(character.id, city, player)
        elif units:
            engine.characters.appoint_group(
                character.id, rng.sample(units, rng.randint(1, min(5, len(units)))), player)
    elif name == "character" and character:
        owner = player if rng.random() < 0.9 else other
        rng.choice((
            lambda: engine.characters.dismiss(character.id, owner),
            lambda: engine.characters.relieve(character.id, owner),
            lambda: engine.characters.apply_preset(character.id, rng.choice(sorted(PRESETS)), owner),
            lambda: engine.characters.set_setting(character.id, "activity", rng.choice(("act", "propose")), owner),
            lambda: engine.characters.set_mission(character.id, rng.choice(sorted(MISSIONS)), owner),
            lambda: engine.characters.set_target(character.id, rng.choice(sorted(state.map.tiles)), owner),
            lambda: engine.characters.clear_target(character.id, owner),
            lambda: engine.characters.accept(character.id, rng.randrange(3), owner),
            lambda: engine.characters.reject(character.id, rng.randrange(3), owner),
            lambda: engine.characters.remove_units(units[:2], owner),
        ))()
    elif name == "emergency":
        engine.characters.emergency(player, rng.choice((None, *EMERGENCIES)))


_ACTIONS = (
    "move", "move", "move", "move", "attack", "attack", "buy_unit", "buy_unit", "buy_tile", "build",
    "build", "found", "found", "warehouse", "reserve", "appease", "disband", "phalanx", "research",
    "war", "diplomacy", "answer", "break", "march", "march", "order", "recruit", "appoint", "appoint",
    "character", "character", "emergency",
)


# ---------- Invariants ----------


def broken(engine: GameEngine, after_round: bool = False) -> list:
    """Invariants rompus, en clair."""
    state, problems = engine.state, []
    kingdoms = {k.kingdom_id for k in state.kingdoms}

    def check(condition, text):
        if not condition:
            problems.append(text)

    ids = [u.id for u in state.units]
    check(len(ids) == len(set(ids)), "deux unités de même numéro")
    listed = {u.id: u for u in state.units}
    for unit in state.units:
        tile = state.map.tiles.get(unit.tile_id)
        check(tile is not None and unit in tile.units, f"unité {unit.id} absente de sa tuile")
        check(unit.hp > 0, f"unité {unit.id} morte encore là ({unit.hp} PV)")
        check(unit.owner in kingdoms, f"unité {unit.id} d'un royaume inconnu")
        check(not unit.is_boat or (tile and tile.biome == Biome.WATER), f"bateau {unit.id} à terre")
    for tile in state.map.tiles.values():
        check(len(tile.units) <= 1, f"{len(tile.units)} unités sur la tuile {tile.id}")
        for unit in tile.units:
            check(listed.get(unit.id) is unit, f"unité morte {unit.id} sur la tuile {tile.id}")

    city_ids = [c.id for c in state.cities]
    check(len(city_ids) == len(set(city_ids)), "deux villes de même numéro")
    taken = {}
    for city in state.cities:
        check(city.owner in kingdoms, f"{city.name} d'un royaume inconnu")
        check(city.center_tile_id in city.tile_ids, f"{city.name} ne tient pas son centre")
        check(city.population >= 1, f"{city.name} sans habitant")
        for tile_id in city.tile_ids:
            check(taken.setdefault(tile_id, city.id) == city.id, f"tuile {tile_id} à deux villes")
            check(not state.map.tiles[tile_id].is_water(), f"{city.name} possède de l'eau")
        for name, amount in city.stock.items():
            check(amount >= -1e-6, f"{city.name} : stock de {name} négatif ({amount})")
        if city.occupation is not None:
            check(city.occupation.kingdom != city.owner, f"{city.name} occupée par les siens")
    for kid, resources in state.player_resources.items():
        for name in RESOURCES:
            check(resources.get(name, 0) >= -1e-6, f"royaume {kid} : {name} négatif")
    if after_round:
        for network in all_networks(state):
            for name in RESOURCES:
                check(network[name] <= network.capacity(name) + 1e-6,
                      f"royaume {network.cities[0].owner} : {name} au-dessus du plafond "
                      f"({network[name]} > {network.capacity(name)})")

    led = {}
    for character in state.roster.characters.values():
        for uid in character.units:
            check(uid in listed, f"{character.name} commande l'unité disparue {uid}")
            check(uid not in listed or listed[uid].owner == character.owner,
                  f"{character.name} commande une unité étrangère")
            check(led.setdefault(uid, character.id) == character.id, f"unité {uid} à deux chefs")
        check(set(character.recruits) <= set(character.units), f"{character.name} : recrues égarées")
        if character.city is not None:
            city = state.get_city_by_id(character.city)
            check(city is not None and city.owner == character.owner,
                  f"{character.name} gouverne une ville perdue")
    for uid in state.orders:
        check(uid in listed, f"ordre de marche pour l'unité disparue {uid}")
    for kid, entries in state.journal.entries.items():
        check(kid in state.human_ids, f"journal pour le royaume {kid}, qui n'est pas humain")
    return problems


# ---------- Partie ----------


def _normal(state) -> dict:
    return json.loads(json.dumps(serialize(state)))


def reload(engine: GameEngine, folder: str) -> GameEngine:
    """Sauvegarde, relit et vérifie que rien n'a changé."""
    path = os.path.join(folder, "partie.json")
    save_game(engine.state, path)
    before, ids = _normal(engine.state), (Unit._unit_counter, City._next_id)
    loaded = GameEngine(load_game(path))
    register_controllers(loaded)
    after = _normal(loaded.state)
    changed = [key for key in before if before[key] != after.get(key)]
    if changed:
        raise Failure(f"rechargement différent : {changed}")
    Unit._unit_counter, City._next_id = ids
    loaded._eliminated = engine._eliminated
    return loaded


def explore(seed: int, turns: int, actions: int = 25) -> None:
    """Joue une partie au hasard.

    Raises:
        Failure: exception ou invariant rompu, avec la seed, le tour et les dernières actions.
    """
    rng = random.Random(f"exploration/{seed}")
    journal, output = [], io.StringIO()

    def fail(reason):
        tail = "\n".join(map(str, journal[-8:]))
        raise Failure(f"seed {seed}, tour {engine.state.turn} : {reason}\n{tail}")

    def verify(after_round=False):
        text = output.getvalue()
        if any(mark in text for mark in _SWALLOWED):
            fail("exception avalée par le moteur\n" + text[text.find("Traceback") - 200:][-3000:])
        output.seek(0)
        output.truncate()
        problems = broken(engine, after_round)
        if problems:
            fail(f"{problems[:5]}")

    engine = None
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(output), \
            contextlib.redirect_stderr(output):
        try:
            engine = new_game(rng, seed)
            for _ in range(turns):
                player = engine.state.current_player
                enrich(engine, rng, player)
                for _ in range(rng.randint(actions // 2, actions)):
                    act(engine, rng, player, journal)
                    verify()
                engine.take_losses(player)
                engine.diplomacy.pop_news(player)
                if engine.game_over_pending:
                    engine.continue_after_end()
                engine.end_turn()
                # le plafond ne se juge qu'à la clôture du round, quand le premier joueur reprend
                verify(after_round=engine.state.current_player == min(engine.state.human_ids)
                       and engine.state.turn > 0)
                if rng.random() < 0.08:
                    engine = reload(engine, folder)
        except Failure as failure:
            if str(failure).startswith("seed"):
                raise
            fail(str(failure))
        except Exception:
            tail = "\n".join(map(str, journal[-8:]))
            turn = engine.state.turn if engine else "?"
            raise Failure(f"seed {seed}, tour {turn} : {traceback.format_exc()}\n{tail}") from None


def _job(job):
    seed, turns = job
    try:
        explore(seed, turns)
    except Failure as failure:
        return seed, str(failure)
    return seed, None


def seed_range(text: str) -> range:
    first, _, last = text.partition("-")
    return range(int(first), int(last or first) + 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--seeds", type=seed_range, default=range(20), help="« 7 » ou « 0-99 »")
    parser.add_argument("--turns", type=int, default=60)
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    failures = 0
    with Pool(args.jobs) as pool:
        for seed, failure in pool.imap_unordered(_job, [(s, args.turns) for s in args.seeds]):
            if failure:
                failures += 1
                print(f"ÉCHEC {failure[:4000]}\n", flush=True)
            else:
                print(f"ok {seed}", flush=True)
    print(f"{len(args.seeds)} parties de {args.turns} tours, {failures} en échec")
    sys.exit(failures > 0)


if __name__ == "__main__":
    main()
