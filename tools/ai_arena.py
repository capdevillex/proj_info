"""
Banc d'essai des IA : des parties sans écran, reproductibles, en parallèle.

Chaque seed est jouée autant de fois qu'il y a de concurrents, en décalant les positions
de départ : l'avantage du terrain (et de l'ordre de jeu) s'annule. L'incertitude est donc
calculée sur les seeds, seules expériences indépendantes, et non sur les parties.

Exemples :
    python tools/ai_arena.py basic utility --seeds 0-19
    python tools/ai_arena.py utility:batisseur utility:agressif --duels --seeds 100-119
    python tools/ai_arena.py utility --solo --seeds 0-19
    python tools/ai_arena.py utility /tmp/advanced_ai.py:AdvancedAI:aggression=0.8

Un concurrent s'écrit "nom", "nom:profil", "nom:cle=valeur,cle=valeur" ou
"chemin/fichier.py:Classe[:cle=valeur]" pour une IA extérieure au dépôt.
"""

import argparse
import contextlib
import hashlib
import importlib.util
import itertools
import json
import math
import os
import pickle
import random
import statistics
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Sans quoi SDL intercepte Ctrl-C et les demandes d'arrêt, et les processus restent orphelins
os.environ.setdefault("SDL_NO_SIGNAL_HANDLERS", "1")

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core.game_state as game_state  # noqa: E402
from config import GameConfig as gc  # noqa: E402
from core.ai.factory import AI_CLASSES, create_ai  # noqa: E402
from core.game_engine import GameEngine  # noqa: E402
from core.map_size import MapSize  # noqa: E402
from core.systems.victory import DOMINATION, TECHNOLOGY, WEALTH  # noqa: E402
from world.city import City  # noqa: E402
from world.kingdom import Kingdom  # noqa: E402
from world.map import Map  # noqa: E402
from world.technology import TECH_TREE  # noqa: E402
from world.unit import Soldier, Unit  # noqa: E402

DEFAULT_TURNS = 300  # assez pour que presque toutes les parties aient un vainqueur
DEFAULT_COPIES = 2  # royaumes tenus par chaque concurrent dans une même partie
DEFAULT_JOBS = 3
DEFAULT_CACHE = Path(tempfile.gettempdir()) / f"imperium_arene_{os.getuid() if hasattr(os, 'getuid') else 0}"

# Points d'un royaume en fin de partie. Une ville vaut le temps qu'il faut pour en refaire une.
# La puissance se compte en équivalents soldat.
POINTS = {"villes": 10.0, "population": 1.0, "technologies": 5.0, "puissance": 0.5}
METRICS = ("villes", "population", "technologies", "puissance", "or", "captures", "elimine")
VICTORIES = (DOMINATION, TECHNOLOGY, WEALTH)
Z95 = 1.96


# ---------- Concurrents ----------


def parse_value(text: str):
    """Convertit une valeur de la ligne de commande en nombre, booléen ou texte."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def parse_spec(spec: str) -> Tuple[Optional[str], str, dict]:
    """Découpe un concurrent en (fichier ou None, nom de classe ou de stratégie, paramètres)."""
    path = None
    if ".py:" in spec:
        path, spec = spec.split(".py:", 1)
        path += ".py"
    name, _, options = spec.partition(":")
    params = {}
    for option in filter(None, options.split(",")):
        key, equal, value = option.partition("=")
        params.update({key: parse_value(value)} if equal else {"profile": key})
    return path, name, params


def make_controller(spec: str, kingdom: Kingdom, rng: random.Random):
    """Crée l'IA décrite par spec pour ce royaume."""
    path, name, params = parse_spec(spec)
    if path is None:
        if name not in AI_CLASSES:
            raise ValueError(f"IA inconnue : {name} (connues : {', '.join(sorted(AI_CLASSES))})")
        kingdom.ai_params = {"strategy": name, **params}
        return create_ai(kingdom, rng)

    module_name = f"arene_{Path(path).stem}"
    if module_name not in sys.modules:
        module_spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module
        module_spec.loader.exec_module(module)
    kingdom.ai_params = params
    return getattr(sys.modules[module_name], name)(kingdom.kingdom_id, params, rng=rng)


# ---------- Partie ----------


def load_map(seed: int, cache_dir: Path, map_size: MapSize = MapSize.LARGE) -> Map:
    """Carte d'une seed, générée une seule fois puis relue depuis le cache disque.

    La clé dépend du code qui la produit : modifier la génération invalide le cache.
    """
    digest = hashlib.sha256()
    for name in ("world/map.py", "world/tile.py", "world/resources.py", "utils/noise.py", "config.py"):
        digest.update((ROOT / name).read_bytes())
    path = cache_dir / f"carte_{map_size.value}_{seed}_{digest.hexdigest()[:12]}.pkl"
    if path.exists():
        return pickle.loads(path.read_bytes())

    map_ = Map(*map_size.dimensions, seed, avg_cells_per_tile=gc.TILE_AVG_AREA, log=False)
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Écriture atomique : plusieurs processus peuvent générer la même carte
    partial = path.with_suffix(f".{os.getpid()}")
    partial.write_bytes(pickle.dumps(map_))
    partial.replace(path)
    return map_


def create_game(specs: Sequence[str], seed: int, map_: Map, city_states: int):
    """Partie où le royaume i est tenu par l'IA specs[i]. Retourne (state, engine)."""
    random.seed(seed)
    Unit._unit_counter = 0
    City._next_id = 0

    original, game_state.Map = game_state.Map, lambda *args, **kwargs: map_
    try:
        state = game_state.GameState(map_.width, map_.height, seed, gc.TILE_AVG_AREA, False)
    finally:
        game_state.Map = original

    state.kingdoms[0].is_ai = True  # le royaume du joueur est tenu par une IA comme les autres
    for kingdom_id in range(1, len(specs)):
        state.add_kingdom(Kingdom(kingdom_id, f"Royaume {kingdom_id}", (0, 0, 0), is_ai=True))
    # Aucun humain : inutile de tenir à jour son brouillard après chaque action
    state.current_player = -1

    engine = GameEngine(state)
    engine.setup_start_units()
    engine.setup_city_states(city_states)
    engine.setup_ruins()
    for kingdom in state.kingdoms:
        # Un générateur par royaume : les IA ne se perturbent pas entre elles
        rng = random.Random(f"{seed}/{kingdom.kingdom_id}")
        if kingdom.is_city_state:
            engine.register_ai(create_ai(kingdom, rng))
        else:
            engine.register_ai(make_controller(specs[kingdom.kingdom_id], kingdom, rng))
    return state, engine


class _Clock:
    """Mesure le temps de réflexion d'un contrôleur sans modifier son comportement.

    Le temps processeur, contrairement au temps écoulé, ne dépend pas des autres programmes.
    """

    def __init__(self, controller):
        self.times: List[float] = []
        self._play = controller.play_turn
        controller.play_turn = self.play_turn

    def play_turn(self, state, engine):
        start = time.process_time()
        try:
            self._play(state, engine)
        finally:
            self.times.append(time.process_time() - start)


def solo_race(spec: str, seed: int, seat: int, turns: int, cache_dir: Path,
              map_size: MapSize = MapSize.LARGE) -> int:
    """Nombre de tours que met une IA seule sur la carte pour gagner, `turns` au plus.

    Mesure pure de l'économie : sans adversaire, elle varie bien moins qu'un duel. Si le
    moteur ne gère pas la victoire, c'est la fin de l'arbre technologique qui compte.

    Args:
        seat: position de départ occupée ; les royaumes précédents restent inactifs.
    """
    with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
        map_ = load_map(seed, cache_dir, map_size)
        state, engine = create_game([spec] * (seat + 1), seed, map_, city_states=0)
        for idle in range(seat):
            del engine._ai_controllers[idle]
        kingdom = state.get_kingdom(seat)
        while state.turn < turns:
            engine.end_turn()
            if winner_of(state) == seat or kingdom.researched.issuperset(TECH_TREE):
                break
            if winner_of(state) is not None:  # un royaume inactif ne peut pas gagner la course
                state.winner = state.victory_type = None
    return state.turn


def count_captures(engine) -> Dict[int, int]:
    """Compte les villes prises par chaque royaume, en écoutant engine.capture_city."""
    captures: Dict[int, int] = {}
    capture = engine.capture_city

    def spy(city, new_owner):
        captures[new_owner] = captures.get(new_owner, 0) + 1
        return capture(city, new_owner)

    engine.capture_city = spy
    return captures


def measure(state, kingdom_id: int, captures: int) -> dict:
    """Bilan d'un royaume, et ses points."""
    cities = state.get_cities_by_owner(kingdom_id)
    units = [u for u in state.units if u.owner == kingdom_id]
    result = {
        "villes": len(cities),
        "population": sum(c.population for c in cities),
        "technologies": len(state.get_kingdom(kingdom_id).researched),
        "puissance": sum(u.BASE_ATTACK * u.hp / u.BASE_HP for u in units) / Soldier.BASE_ATTACK,
        "or": state.player_resources[kingdom_id]["gold"],
        "captures": captures,
        "elimine": int(not cities and not units),
    }
    result["points"] = 0.0 if not cities else sum(w * result[key] for key, w in POINTS.items())
    return result


def play_game(specs: Sequence[str], seed: int, turns: int, city_states: int, cache_dir: Path,
              victory: bool = True, map_size: MapSize = MapSize.LARGE) -> dict:
    """Joue une partie complète et retourne le bilan de chaque royaume.

    Args:
        victory: arrête la partie à la première victoire ; sinon elle va jusqu'à `turns`.
    """
    with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
        state, engine = create_game(specs, seed, load_map(seed, cache_dir, map_size), city_states)
        clocks = [_Clock(engine._ai_controllers[i]) for i in range(len(specs))]
        captures = count_captures(engine)
        with contextlib.redirect_stderr(_ErrorCounter()) as counter:
            for _ in range(turns):
                engine.end_turn()
                if victory and (winner_of(state) is not None or len(survivors(state, len(specs))) <= 1):
                    break
        errors = counter.count
    return {
        "seed": seed,
        "tours": state.turn,
        "vainqueur": winner_of(state) if victory else None,
        "fin": state.victory_type if victory else None,
        "erreurs": errors,
        "trace": counter.first,
        "royaumes": [measure(state, i, captures.get(i, 0)) for i in range(len(specs))],
        "temps": [clock.times for clock in clocks],
    }


class _ErrorCounter:
    """Flux d'erreur qui compte les exceptions d'IA rattrapées par le moteur."""

    def __init__(self):
        self.count, self.first = 0, ""

    def write(self, text: str) -> None:
        self.count += text.count("Traceback")
        if self.count == 1:
            self.first += text

    def flush(self) -> None:
        pass


def survivors(state, players: int) -> set:
    """Royaumes en lice : ceux qui ont encore une ville ou une unité."""
    alive = {c.owner for c in state.cities} | {u.owner for u in state.units}
    return {kid for kid in alive if kid < players}


def winner_of(state) -> Optional[int]:
    """Vainqueur déclaré par le moteur, s'il gère les conditions de victoire."""
    return getattr(state, "winner", None)


# ---------- Rencontre ----------


class Estimate(NamedTuple):
    """Moyenne et demi-largeur de son intervalle de confiance à 95 %."""

    mean: float
    margin: float

    def __str__(self):
        return f"{self.mean:.3f} ± {self.margin:.3f}"


def estimate(values: Sequence[float]) -> Estimate:
    """Moyenne de valeurs indépendantes (une par seed) et sa marge, loi de Student approchée."""
    mean = statistics.fmean(values)
    n = len(values)
    if n < 2:
        return Estimate(mean, math.inf)
    student = Z95 * (1 + 1.2 / (n - 1) + 1.6 / (n - 1) ** 2)  # approche t(0.975, n - 1)
    return Estimate(mean, student * statistics.stdev(values) / math.sqrt(n))


def game_shares(game: dict, seats: Sequence[int], contestants: int) -> List[float]:
    """Part des points de chaque concurrent ; toute la mise va au vainqueur s'il y en a un."""
    if game["vainqueur"] is not None and game["vainqueur"] < len(seats):
        return [float(seats[game["vainqueur"]] == c) for c in range(contestants)]
    points = [0.0] * contestants
    for seat, result in zip(seats, game["royaumes"]):
        points[seat] += result["points"]
    total = sum(points)
    return [p / total if total else 1 / contestants for p in points]


def _race(job) -> int:
    return solo_race(*job)


def _play(job) -> Tuple[Tuple[int, ...], dict]:
    seats, args = job
    return seats, play_game(*args)


class Arena:
    """Fait se rencontrer des IA sur un pool de processus réutilisable."""

    def __init__(self, turns=DEFAULT_TURNS, copies=DEFAULT_COPIES, city_states=gc.CITY_STATE_COUNT,
                 jobs=DEFAULT_JOBS, cache_dir=DEFAULT_CACHE, victory=True, map_size=MapSize.LARGE):
        self.turns, self.copies, self.city_states, self.victory = turns, copies, city_states, victory
        self.cache_dir, self.map_size = Path(cache_dir), map_size
        self.pool = ProcessPoolExecutor(jobs) if jobs > 1 else None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.pool:
            self.pool.shutdown(cancel_futures=True)

    def map(self, function, jobs) -> list:
        return list(self.pool.map(function, jobs) if self.pool else map(function, jobs))

    def race(self, spec: str, seeds: Sequence[int], seats: int = 2) -> List[float]:
        """Tours moyens d'une victoire en solo, par seed (moyenne des positions de départ)."""
        jobs = [(spec, seed, seat, self.turns, self.cache_dir, self.map_size)
                for seed in seeds for seat in range(seats)]
        results = self.map(_race, jobs)
        return [statistics.fmean(results[i:i + seats]) for i in range(0, len(results), seats)]

    def meet(self, specs: Sequence[str], seeds: Sequence[int]) -> dict:
        """Oppose les concurrents sur chaque seed, dans toutes les rotations de places.

        Returns:
            Par concurrent : "part" des points (parité : 1 / nombre de concurrents) et son
            détail par seed ("parts"), taux de "succes" (meilleur score de la partie, ou
            victoire), et moyennes par royaume.
        """
        count = len(specs)
        jobs = []
        for seed in seeds:
            for shift in range(count):
                seats = tuple((seat + shift) % count for seat in range(count * self.copies))
                table = [specs[c] for c in seats]
                jobs.append((seats, (table, seed, self.turns, self.city_states, self.cache_dir,
                                     self.victory, self.map_size)))
        return summarize(specs, self.map(_play, jobs))


def summarize(specs: Sequence[str], games: List[Tuple[Tuple[int, ...], dict]]) -> dict:
    """Agrège les parties : une valeur par seed et par concurrent, puis une estimation."""
    count = len(specs)
    shares: Dict[int, List[List[float]]] = {}
    for seats, game in games:
        shares.setdefault(game["seed"], []).append(game_shares(game, seats, count))

    rows = []
    for c, spec in enumerate(specs):
        results = [r for seats, g in games for s, r in zip(seats, g["royaumes"]) if s == c]
        times = [t for seats, g in games for s, ts in zip(seats, g["temps"]) if s == c for t in ts]
        per_seed = [[s[c] for s in rows_] for rows_ in shares.values()]
        parts = [statistics.fmean(s) for s in per_seed]
        rows.append({
            "ia": spec,
            "parts": parts,
            "part": estimate(parts),
            "succes": estimate([statistics.fmean(x == max(r) for x, r in zip(s, rows_))
                                for s, rows_ in zip(per_seed, shares.values())]),
            "victoires": sum(g["vainqueur"] is not None and g["vainqueur"] < len(seats)
                             and seats[g["vainqueur"]] == c for seats, g in games),
            "fins": Counter(g["fin"] for seats, g in games
                            if g["vainqueur"] is not None and g["vainqueur"] < len(seats)
                            and seats[g["vainqueur"]] == c),
            "ms_moyen": 1000 * statistics.fmean(times),
            "ms_max": 1000 * max(times),
            **{key: statistics.fmean(r[key] for r in results) for key in METRICS},
        })
    return {
        "parties": len(games),
        "seeds": len(shares),
        "tours": statistics.fmean(g["tours"] for _, g in games),
        "tours_mediane": statistics.median(g["tours"] for _, g in games),
        "erreurs": sum(g["erreurs"] for _, g in games),
        "trace": next((g["trace"] for _, g in games if g["erreurs"]), ""),
        "concurrents": rows,
    }


def verdict(row: dict, parity: float) -> str:
    """Conclusion statistique à 95 % sur la part des points d'un concurrent."""
    part = row["part"]
    if part.mean - part.margin > parity:
        return "supérieur"
    if part.mean + part.margin < parity:
        return "inférieur"
    return "non significatif"


def format_result(result: dict) -> str:
    """Tableau lisible d'une rencontre."""
    rows = result["concurrents"]
    width = max(len("IA"), *(len(r["ia"]) for r in rows))
    lines = [
        f"{result['parties']} parties, {result['seeds']} seeds, durée médiane {result['tours_mediane']:.0f} tours, "
        f"{result['erreurs']} erreur(s) ; parité = {1 / len(rows):.3f}",
        f"{'IA':{width}}  part des points   succès  vict.  villes   pop  techs  puiss.     or  capt.  élim."
        "  ms moy/max  dom/tech/rich  verdict (95 %)",
    ]
    for r in rows:
        lines.append(
            f"{r['ia']:{width}}  {str(r['part']):15}  {r['succes'].mean:6.0%} {r['victoires']:6d} "
            f"{r['villes']:7.1f} {r['population']:5.0f} {r['technologies']:6.1f} {r['puissance']:7.1f} "
            f"{r['or']:6.0f} {r['captures']:6.2f} {r['elimine']:6.0%}  {r['ms_moyen']:4.0f}/{r['ms_max']:<5.0f}  "
            f"{'/'.join(str(r['fins'][kind]) for kind in VICTORIES):>13}  "
            f"{'NUL (erreurs)' if result['erreurs'] else verdict(r, 1 / len(rows))}"
        )
    if result["erreurs"]:
        # Une IA qui plante abandonne ses tours : la rencontre ne prouve rien
        lines.append(f"Première erreur :\n{result['trace']}")
    return "\n".join(lines)


def parse_seeds(text: str) -> List[int]:
    """Seeds écrites "0-9", "3" ou "0-4,10,12"."""
    seeds = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        seeds.extend(range(int(first), int(last or first) + 1))
    return seeds


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("ia", nargs="+", help="concurrents (au moins deux)")
    parser.add_argument("--seeds", type=parse_seeds, default="0-9", help='par exemple "0-9,20" (défaut : 0-9)')
    parser.add_argument("--turns", type=int, default=DEFAULT_TURNS)
    parser.add_argument("--copies", type=int, default=DEFAULT_COPIES, help="royaumes par concurrent et par partie")
    parser.add_argument("--city-states", type=int, default=gc.CITY_STATE_COUNT)
    parser.add_argument("--map-size", type=MapSize, choices=list(MapSize), default=MapSize.LARGE,
                        metavar="{medium,large}", help="taille de la carte (défaut : large)")
    parser.add_argument("--duels", action="store_true", help="rencontres deux à deux plutôt qu'une seule table")
    parser.add_argument("--solo", action="store_true", help="mesure le tour de victoire de chaque IA seule")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE, help="dossier des cartes générées")
    parser.add_argument("--no-victory", action="store_true",
                        help="joue tous les tours et ne compte que les points")
    parser.add_argument("--json", type=Path, help="écrit aussi les résultats dans ce fichier")
    args = parser.parse_args(argv)
    args.city_states = min(args.city_states, args.map_size.max_city_states)
    if len(args.ia) < 2 and not args.solo:
        parser.error("il faut au moins deux concurrents")

    if args.solo:
        with Arena(turns=args.turns, jobs=args.jobs, cache_dir=args.cache, map_size=args.map_size) as arena:
            for spec in args.ia:
                result = estimate(arena.race(spec, args.seeds))
                print(f"{spec} : victoire en solo au tour {result.mean:.1f} ± {result.margin:.1f}", flush=True)
        return

    meetings = list(itertools.combinations(args.ia, 2)) if args.duels else [tuple(args.ia)]
    results = []
    with Arena(args.turns, args.copies, args.city_states, args.jobs, args.cache,
               not args.no_victory, args.map_size) as arena:
        for specs in meetings:
            results.append(arena.meet(specs, args.seeds))
            print(format_result(results[-1]), end="\n\n", flush=True)
    if args.json:
        args.json.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
