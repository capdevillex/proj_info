"""
Mesure de l'agressivité des IA : guerres, conquêtes et sort d'un joueur qui ne les attaque pas.

Trois modes, sur les royaumes IA du jeu, à graines égales :
    ia      quatre royaumes IA entre eux jusqu'à la victoire
    passif  un joueur qui fonde sa ville et cherche, sans lever de troupes, contre deux IA
    defense un joueur qui fonde trois villes, les garde et riposte, sans jamais attaquer

    python tools/ai_wars.py ia --map large --seeds 0-99 --jobs 5
    python tools/ai_wars.py passif --difficulty advanced --seeds 0-99

Une ligne JSON par partie (préfixe « PARTIE »), puis le résumé. --set NOM=valeur remplace
une constante de config.py le temps de la mesure ; --resume relit des lignes déjà obtenues.
"""

import argparse
import contextlib
import io
import json
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import GameConfig as gc  # noqa: E402
from core.ai.factory import register_controllers  # noqa: E402
from core.game_engine import GameEngine  # noqa: E402
from core.game_state import GameState  # noqa: E402
from core.map_size import MapSize  # noqa: E402
from core.new_game import Difficulty, GameSettings, add_kingdoms  # noqa: E402
from core.placement import hop_distances  # noqa: E402
from core.relations import Status, are_hostile  # noqa: E402
from core.systems.movement import Movement  # noqa: E402
from core.systems.research import Research  # noqa: E402
from world.city import City  # noqa: E402
from world.unit import Unit, UnitType  # noqa: E402

DEFENDER_CITIES = 3
DEFENDER_UNITS_PER_CITY = 2
DEFENDER_RESERVE = 30  # or gardé après une recrue
MODES = ("ia", "passif", "defense")


def create(seed: int, mode: str, map_size: MapSize, difficulty: Difficulty):
    random.seed(seed)
    Unit._unit_counter = 0
    City._next_id = 0
    settings = GameSettings(
        map_size=map_size, difficulty=difficulty, ai_kingdoms=3 if mode == "ia" else 2,
        city_states=min(gc.CITY_STATE_COUNT, map_size.max_city_states),
    )
    state = GameState(*map_size.dimensions, seed, tile_area=gc.TILE_AVG_AREA, log=False)
    add_kingdoms(state, settings)
    if mode == "ia":
        # Les quatre caractères tournent sur les quatre départs
        identities = gc.AI_KINGDOMS
        for kingdom in state.kingdoms:
            params = dict(identities[(kingdom.kingdom_id + seed) % len(identities)][2])
            params["strategy"] = difficulty.value
            if difficulty is not Difficulty.HARD:
                params.pop("profile", None)
            kingdom.is_ai, kingdom.ai_params = True, params
    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    engine.setup_ruins()
    register_controllers(engine)
    if mode == "ia":
        state.current_player = -1
    else:
        engine.found_city(next(u for u in state.units if u.owner == 0 and u.unit_type is UnitType.COLON))
    return state, engine


# ---------- Joueurs tenus par le banc d'essai ----------


def play_human(state, engine, mode: str) -> None:
    kingdom = state.get_kingdom(0)
    available = Research.available(kingdom)
    if kingdom.current_research is None and available:
        engine.start_research(0, min(available, key=lambda t: (t.cost, t.id)).id)
    if mode != "defense":
        return
    for proposal in list(state.diplomacy.proposals):
        if proposal.receiver == 0 and proposal.kind == "peace":
            engine.diplomacy.answer(proposal, True)
    expand(state, engine)
    guard(state, engine)


def expand(state, engine) -> None:
    cities = state.get_cities_by_owner(0)
    colons = [u for u in state.units if u.owner == 0 and u.unit_type is UnitType.COLON]
    if len(cities) < DEFENDER_CITIES and not colons:
        for city in cities:
            if any(engine.buy_unit(UnitType.COLON, tile, 0) for tile in sorted(city.tile_ids)):
                break
    for colon in colons:
        if engine.found_city(colon):
            continue
        sites = [t for t in state.map.tiles if engine.can_found_city(t)]
        reach = Movement.get_reachable_tiles(state, colon)
        if sites and reach and colon.can_move():
            goal = min(sites, key=lambda t: (state.map.dist(colon.tile_id, t), t))
            engine.move_unit(colon, min(reach, key=lambda t: (state.map.dist(t, goal), t)))
            engine.found_city(colon)


def guard(state, engine) -> None:
    """Une unité par centre, une autre à côté ; des forts en temps de guerre ; riposte sur place."""
    cities = state.get_cities_by_owner(0)
    army = [u for u in state.units if u.owner == 0 and u.unit_type is not UnitType.COLON]
    at_war = any(are_hostile(state, 0, k.kingdom_id) for k in state.kingdoms
                 if k.kingdom_id and not k.is_city_state)
    for city in cities:
        center = city.center_tile_id
        if at_war and state.map.tiles[center].units and state.map.tiles[center].building is None:
            engine.build_construction(state.map.tiles[center], "Fort", 0)
    for city in sorted(cities, key=lambda c: (bool(state.map.tiles[c.center_tile_id].units), c.id)):
        if len(army) >= DEFENDER_UNITS_PER_CITY * len(cities):
            break
        if state.player_resources[0]["gold"] < DEFENDER_RESERVE + engine.unit_cost(UnitType.SOLDIER)["gold"]:
            break
        tiles = [city.center_tile_id] + sorted(city.tile_ids)
        kind = UnitType.ARCHER if len(army) % 2 else UnitType.SOLDIER
        unit = next(filter(None, (engine.buy_unit(kind, t, 0) for t in tiles
                                  if not state.map.tiles[t].units)), None)
        if unit is None:
            break
        army.append(unit)
    for unit in army:
        if not unit.unit_can_attack():
            continue
        zone = Movement.get_tiles_in_range(state.map, unit.tile_id, unit.ATTACK_RANGE)
        targets = sorted(
            (u.hp, u.tile_id) for u in state.units
            if u.owner != 0 and u.tile_id in zone and are_hostile(state, 0, u.owner)
        )
        if targets:
            engine.attack_unit(unit, targets[0][1])


# ---------- Observation ----------


class Watch:
    """Note guerres, paix et villes prises, sans rien changer à la partie."""

    def __init__(self, state, engine):
        self.state = state
        self.wars, self.open, self.captures, self.city_state_wars = [], {}, [], 0
        diplomacy = engine.diplomacy
        declare, set_status, capture = diplomacy.declare_war, diplomacy._set_status, engine.capture_city

        def declared(a, b):
            ratio, gap = self.strength(a) / max(1.0, self.strength(b)), self.gap(a, b)
            done = declare(a, b)
            if done:
                if self.major(a) and self.major(b):
                    war = {"tour": state.turn, "a": a, "b": b, "rapport": round(ratio, 2), "trajet": gap,
                           "prises": 0, "pertes": 0, "paix": None}
                    self.wars.append(war)
                    self.open[frozenset((a, b))] = war
                else:
                    self.city_state_wars += 1
            return done

        def changed(a, b, status, *args):
            war = self.open.pop(frozenset((a, b)), None) if status is Status.TRUCE else None
            if war:
                war["paix"] = state.turn
            return set_status(a, b, status, *args)

        def captured(city, new_owner):
            old = city.owner
            war = self.open.get(frozenset((old, new_owner)))
            if war:
                war["prises" if new_owner == war["a"] else "pertes"] += 1
            self.captures.append((state.turn, old, new_owner))
            return capture(city, new_owner)

        diplomacy.declare_war, diplomacy._set_status, engine.capture_city = declared, changed, captured

    def major(self, k):
        return not self.state.get_kingdom(k).is_city_state

    def strength(self, k):
        return sum((u.BASE_ATTACK + u.BASE_DEFENSE) * u.hp / u.BASE_HP
                   for u in self.state.units if u.owner == k and u.BASE_ATTACK > 0)

    def gap(self, a, b):
        """Nombre de tuiles entre les villes les plus proches des deux royaumes."""
        mine = [c.center_tile_id for c in self.state.get_cities_by_owner(a)]
        theirs = [c.center_tile_id for c in self.state.get_cities_by_owner(b)]
        if not mine or not theirs:
            return None
        hops = hop_distances(self.state.map, mine)
        return min((hops[t] for t in theirs if t in hops), default=None)


def play(job):
    seed, mode, map_name, difficulty, turns, overrides = job
    for name, value in overrides.items():
        setattr(gc, name, value)
    map_size, difficulty = MapSize(map_name), Difficulty(difficulty)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        state, engine = create(seed, mode, map_size, difficulty)
        watch = Watch(state, engine)
        majors = [k.kingdom_id for k in state.kingdoms if not k.is_city_state]
        broke = kingdom_turns = 0
        start = time.process_time()
        while state.turn < turns:
            if mode != "ia":
                state.current_player = 0
                play_human(state, engine, mode)
            engine.end_turn()
            for k in majors:
                if state.get_cities_by_owner(k):
                    kingdom_turns += 1
                    broke += state.player_resources[k]["gold"] < 1
            if state.winner is not None:
                break
            if mode != "ia" and not state.get_cities_by_owner(0) and not any(
                    u.owner == 0 and u.unit_type is UnitType.COLON for u in state.units):
                break
        seconds = time.process_time() - start
    result = {
        "seed": seed, "tours": state.turn, "fin": state.victory_type if state.winner is not None else None,
        "vainqueur": state.winner, "guerres": watch.wars, "guerres_cites": watch.city_state_wars,
        "prises": len(watch.captures),
        "elimines": sum(not state.get_cities_by_owner(k) for k in majors),
        "faillite": broke / max(1, kingdom_turns), "ms_tour": 1000 * seconds / max(1, state.turn),
        "erreurs": err.getvalue().count("Traceback"),
    }
    if mode != "ia":
        result["attaque"] = next((w["tour"] for w in watch.wars if w["b"] == 0), None)
        result["ville_perdue"] = next((t for t, old, _ in watch.captures if old == 0), None)
        result["elimine"] = None if state.get_cities_by_owner(0) else state.turn
    return result


def summary(games, mode: str) -> str:
    n = len(games)
    wars = [w for g in games for w in g["guerres"]]

    def mean(values):
        values = [v for v in values if v is not None]
        return statistics.mean(values) if values else float("nan")

    def median(values):
        values = [v for v in values if v is not None]
        return statistics.median(values) if values else float("nan")

    first = [g["guerres"][0]["tour"] for g in games if g["guerres"]]
    lines = [
        f"{n} parties ; erreurs {sum(g['erreurs'] for g in games)}",
        f"guerres/partie {len(wars) / n:.2f} (cités-états {mean(g['guerres_cites'] for g in games):.2f}) ; "
        f"1re guerre : tour médian {median(first):.0f}, {len(first) / n:.0%} des parties",
        f"villes prises/partie {mean(g['prises'] for g in games):.2f} ; "
        f"royaumes éliminés {mean(g['elimines'] for g in games):.2f} ; "
        f"durée {mean(g['tours'] for g in games):.0f} tours ; faillite "
        f"{mean(g['faillite'] for g in games):.1%} ; {mean(g['ms_tour'] for g in games):.0f} ms/tour",
    ]
    if wars:
        lines.append(
            f"guerres : {sum(w['prises'] > 0 for w in wars) / len(wars):.0%} prennent une ville, "
            f"{sum(w['pertes'] > w['prises'] for w in wars) / len(wars):.0%} tournent mal, "
            f"{sum(w['paix'] is not None for w in wars) / len(wars):.0%} finissent par la paix ; "
            f"rapport de force médian {median(w['rapport'] for w in wars):.2f} "
            f"({sum(w['rapport'] < 1 for w in wars) / len(wars):.0%} en infériorité) ; "
            f"trajet médian {median(w['trajet'] for w in wars):.0f} tuiles"
        )
    if mode == "ia":
        ends = [g["fin"] for g in games]
        lines.append("victoires domination/technologie/richesse/aucune : " + "/".join(
            f"{ends.count(kind) / n:.0%}" for kind in ("domination", "technology", "wealth", None)))
    else:
        for key in ("attaque", "ville_perdue", "elimine"):
            values = [g[key] for g in games if g[key] is not None]
            early = sum(v < 30 for v in values)
            lines.append(f"joueur, {key} : {len(values)}/{n} (avant le tour 30 : {early}), "
                         f"tour médian {median(values):.0f}")
        lines.append(f"joueur vainqueur : {sum(g['vainqueur'] == 0 for g in games)}/{n}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--map", choices=[m.value for m in MapSize], default=None,
                        help="défaut : large entre IA, medium avec un joueur")
    parser.add_argument("--difficulty", choices=[d.value for d in Difficulty], default=Difficulty.HARD.value)
    parser.add_argument("--seeds", default="0-99")
    parser.add_argument("--turns", type=int, default=None, help="défaut : 300 entre IA, 150 avec un joueur")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--set", action="append", default=[], metavar="NOM=valeur")
    parser.add_argument("--quiet", action="store_true", help="n'écrit que le résumé")
    args = parser.parse_args()
    first, _, last = args.seeds.partition("-")
    seeds = range(int(first), int(last or first) + 1)
    map_name = args.map or ("large" if args.mode == "ia" else "medium")
    turns = args.turns or (300 if args.mode == "ia" else 150)
    overrides = {}
    for item in args.set:
        name, _, value = item.partition("=")
        if not hasattr(gc, name):
            parser.error(f"constante inconnue : {name}")
        overrides[name] = json.loads(value)
    jobs = [(seed, args.mode, map_name, args.difficulty, turns, overrides) for seed in seeds]
    games = []
    with ProcessPoolExecutor(args.jobs) as pool:
        for future in as_completed([pool.submit(play, job) for job in jobs]):
            games.append(future.result())
            if not args.quiet:
                print("PARTIE", json.dumps(games[-1]), flush=True)
    games.sort(key=lambda g: g["seed"])
    print(f"== {args.mode} {map_name} {args.difficulty} graines {args.seeds} {' '.join(args.set)}")
    print(summary(games, args.mode), flush=True)


if __name__ == "__main__":
    main()
