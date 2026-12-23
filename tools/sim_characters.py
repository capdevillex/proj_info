"""
Ce que valent les personnages : un joueur qui leur confie tout, contre un joueur passif et contre
l'IA « utility » aux mêmes places, sur les mêmes cartes.

    python tools/sim_characters.py --seeds 40 --turns 150 --jobs 4
"""

import argparse
import contextlib
import io
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import GameConfig as gc  # noqa: E402
from core.ai.factory import create_ai, register_controllers  # noqa: E402
from core.characters.model import COMBAT, DEFENSE, EXPLORE  # noqa: E402
from core.characters.service import Characters  # noqa: E402
from core.game_engine import GameEngine  # noqa: E402
from core.game_state import GameState  # noqa: E402
from core.map_size import MapSize  # noqa: E402
from core.new_game import GameSettings, add_kingdoms  # noqa: E402
from core.relations import are_hostile  # noqa: E402
from core.systems.movement import Movement  # noqa: E402
from core.systems.research import Research  # noqa: E402
from core.systems.victory import Victory  # noqa: E402
from world.unit import UnitType  # noqa: E402

# « +colons » : le joueur fonde lui-même jusqu'à CITIES villes, ce qu'un gouverneur ne fait pas
PROFILES = ("passif", "personnages", "passif+colons", "personnages+colons", "utility")
CITIES = 4
MATERIALS = ("gold", "food", "wood", "stone", "iron")


def create(seed: int, profile: str):
    random.seed(seed)
    settings = GameSettings(map_size=MapSize.MEDIUM)
    state = GameState(*settings.map_size.dimensions, seed, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    engine.setup_ruins()
    register_controllers(engine)
    if profile == "utility":
        kingdom = state.kingdoms[0]
        kingdom.is_ai, kingdom.ai_params = True, {"strategy": "utility"}
        state.current_player = -1
        engine.register_ai(create_ai(kingdom, state.rng))
    else:
        colon = next(u for u in state.units if u.owner == 0 and u.unit_type is UnitType.COLON)
        engine.found_city(colon)
    return state, engine


def pick_research(state, engine) -> None:
    kingdom = state.get_kingdom(0)
    available = Research.available(kingdom)
    if kingdom.current_research is None and available:
        engine.start_research(0, min(available, key=lambda t: (t.cost, t.id)).id)


def expand(state, engine) -> None:
    """Achète des colons et les mène fonder au plus près, comme le ferait un joueur pressé."""
    cities = state.get_cities_by_owner(0)
    colons = [u for u in state.units if u.owner == 0 and u.unit_type is UnitType.COLON]
    if len(cities) < CITIES and not colons:
        for city in cities:
            if any(engine.buy_unit(UnitType.COLON, tile, 0) for tile in sorted(city.tile_ids)):
                break
    for colon in colons:
        if engine.found_city(colon):
            continue
        sites = [t for t in state.map.tiles if engine.can_found_city(t)]
        reach = Movement.get_reachable_tiles(state, colon)
        if sites and reach and colon.can_move():
            here = colon.tile_id
            goal = min(sites, key=lambda t: (state.map.dist(here, t), t))
            engine.move_unit(colon, min(reach, key=lambda t: (state.map.dist(t, goal), t)))
            engine.found_city(colon)


def hire(engine, affinity: str):
    characters = engine.characters
    offers = [(c.price, index) for index, c in characters.candidates(0) if c.affinity == affinity]
    for _, index in sorted(offers):
        character = characters.recruit(0, index)
        if character is not None:
            return character
    return None


def delegate(state, engine) -> None:
    """Le joueur confie ce qui n'a pas de chef, sans jamais jouer lui-même."""
    characters = engine.characters
    for city in state.get_cities_by_owner(0):
        if characters.roster.of_city(city.id) is None:
            governor = next((c for c in characters.of(0)
                             if c.post is None and c.affinity == "governor"), None)
            governor = governor or hire(engine, "governor")
            if governor is not None:
                characters.appoint_city(governor.id, city, 0)
    free = [u for u in state.units if u.owner == 0 and u.unit_type is not UnitType.COLON
            and characters.roster.of_unit(u.id) is None]
    army = any(c.units for c in characters.of(0))
    if not free and not army and state.player_resources[0]["gold"] >= 60:
        # De quoi confier un premier groupe à un général, qui recrute ensuite lui-même
        for city in state.get_cities_by_owner(0):
            unit = next(filter(None, (engine.buy_unit(UnitType.SOLDIER, tile, 0)
                                      for tile in sorted(city.tile_ids))), None)
            if unit is not None:
                free.append(unit)
                break
    leaders = [c for c in characters.of(0) if c.city is None]
    explorer = next((c for c in leaders if c.units and c.mission == EXPLORE), None)
    if free and explorer is None and len(free) > 1:
        explorer = hire(engine, "explorer")
        if explorer is not None:
            characters.appoint_group(explorer.id, [free.pop()], 0, EXPLORE)
    for unit in free:
        general = next((c for c in characters.of(0) if c.city is None and c.mission != EXPLORE
                        and c.units and len(c.units) < c.group_size), None)
        if general is None:
            general = next((c for c in characters.of(0)
                            if c.post is None and c.affinity == "general"), None)
            general = general or hire(engine, "general")
        if general is None:
            break
        units = [u for u in state.units if u.id in general.units] + [unit]
        characters.appoint_group(general.id, units, 0, general.mission if general.units else DEFENSE)
    enemies = any(are_hostile(state, 0, c.owner) for c in state.cities if c.owner != 0)
    generals = sorted((c for c in characters.of(0) if c.units and c.mission != EXPLORE),
                      key=lambda c: c.id)
    for index, general in enumerate(generals):
        # Le premier reste en garde ; les autres attaquent l'ennemi déjà en guerre
        mission = COMBAT if enemies and index else DEFENSE
        if general.mission != mission:
            characters.set_mission(general.id, mission, 0)


class Watch:
    """Mesure, sans s'en remettre aux personnages, ce que chacun dépense à son tour."""

    current = None  # mesure de la partie en cours dans ce processus

    def __init__(self):
        self.over_budget = self.wars = 0
        self.playing = False
        Watch.current = self

    def follow(self, engine) -> None:
        declare = engine.diplomacy.declare_war

        def watched(a, b):
            done = declare(a, b)
            if done and self.playing and a == 0:
                self.wars += 1
            return done

        engine.diplomacy.declare_war = watched


_PLAY = Characters._play


def _measured(service, turn, character):
    watch = Watch.current
    stock = service.state.player_resources[character.owner]
    before = {name: stock[name] for name in MATERIALS}
    watch.playing = True
    try:
        _PLAY(service, turn, character)
    finally:
        watch.playing = False
    paid = {name: max(0, before[name] - stock[name]) for name in MATERIALS}
    if (paid["gold"] > character.settings["budget_gold"] + 1e-6
            or sum(paid[n] for n in MATERIALS[1:])
            > character.settings["budget_materials"] + 1e-6):
        watch.over_budget += 1


Characters._play = _measured


def play(job):
    seed, profile, turns = job
    watch = Watch()
    broke = errors = lasted = 0
    with contextlib.redirect_stdout(io.StringIO()) as out:
        state, engine = create(seed, profile)
        watch.follow(engine)
        winner, start = None, time.process_time()
        for _ in range(turns):
            if profile != "utility":
                pick_research(state, engine)
                if profile.endswith("+colons"):
                    expand(state, engine)
                if profile.startswith("personnages"):
                    delegate(state, engine)
            engine.end_turn()
            lasted += 1
            broke += state.player_resources[0]["gold"] < 1
            winner = Victory.check(state)
            if winner is not None or not (state.get_cities_by_owner(0)
                                          or any(u.owner == 0 for u in state.units)):
                break
        errors = out.getvalue().count("[Personnages] Erreur")
    cities = state.get_cities_by_owner(0)
    kingdom = state.get_kingdom(0)
    return profile, seed, {
        "villes": len(cities),
        "population": sum(c.population for c in cities),
        "or": state.player_resources[0]["gold"],
        "technologies": len(kingdom.researched),
        "unités": sum(u.owner == 0 for u in state.units),
        "tuiles": sum(len(c.tile_ids) for c in cities),
        "victoire": int(winner is not None and winner[0] == 0),
        "éliminé": int(not cities),
        "tours tenus": lasted,
        "tours à sec": broke,
        "dépenses hors budget": watch.over_budget,
        "guerres déclarées": watch.wars,
        "erreurs": errors,
        "personnages": len(state.roster.of(0)),
        "soldes": state.roster.salaries(0),
        "secondes": time.process_time() - start,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=40)
    parser.add_argument("--turns", type=int, default=150)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    jobs = [(seed, profile, args.turns) for seed in range(args.seeds) for profile in PROFILES]
    with ProcessPoolExecutor(args.jobs) as pool:
        results = list(pool.map(play, jobs))
    keys = list(results[0][2])
    print(f"{args.seeds} parties de {args.turns} tours au plus par profil (moyennes)")
    print(f"{'':22}" + "".join(f"{name:>20}" for name in PROFILES))
    for key in keys:
        row = []
        for profile in PROFILES:
            values = [r[2][key] for r in results if r[0] == profile]
            total = key in ("victoire", "éliminé", "dépenses hors budget", "guerres déclarées",
                            "erreurs")
            row.append(sum(values) if total else statistics.mean(values))
        print(f"{key:22}" + "".join(f"{value:20.1f}" for value in row))


if __name__ == "__main__":
    main()
