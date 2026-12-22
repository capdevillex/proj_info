"""
Réglage automatique des poids de UtilityAI, par évolution sur le banc d'essai.

À relancer après tout changement d'équilibrage :
    python tools/ai_tune.py
règle tous les profils et met à jour core/ai/utility/profiles.json, sans toucher à leur
"style". L'étape militaire est de loin la plus longue ; --stages economie s'en passe.

Deux étapes, car elles n'ont pas le même bruit :
    1. économie : tour de victoire en solo, rapide et peu bruité ;
    2. armée : part des points en duel contre plusieurs adversaires, en moyenne d'une
       partie arrêtée à la première victoire et d'une longue partie sans victoire. La
       première seule n'apprend rien quand la course technologique se gagne sans combat ;
       la seconde seule ferait négliger la vitesse.
Chaque génération tire des variantes du meilleur jeu de poids, les filtre par moitiés
successives (peu de seeds d'abord, davantage pour les survivantes), toutes sur les mêmes
seeds. Le résultat n'est retenu que s'il bat l'ancien de façon significative sur des
seeds jamais vues.
"""

import argparse
import json
import random
import statistics
import sys
from pathlib import Path
from typing import Callable, Dict, List, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ai_arena import DEFAULT_CACHE, DEFAULT_JOBS, Arena, Estimate, estimate, parse_seeds  # noqa: E402
from core.ai.utility.weights import PROFILES_PATH, WEIGHTS, load_profiles  # noqa: E402

ECONOMY_WEIGHTS = (
    "spacing", "colon_bias", "max_colons", "site_horizon", "tile_bias", "material_bias",
    "food_horizon", "science_floor", "science_share", "wealth_horizon", "exploration_tech",
)
ARMY_WEIGHTS = tuple(name for name in WEIGHTS if name not in ECONOMY_WEIGHTS)

# Adversaires de l'étape militaire : un réglage qui n'en bat qu'un seul est un surapprentissage
OPPONENTS = ("utility:batisseur", "utility:agressif")

STEP = 0.15  # écart type des mutations, relativement à l'étendue du poids
MUTATED_SHARE = 0.4  # part des poids modifiés dans une variante
SOLO_TURNS = 160  # une victoire en solo tombe vers le tour 95
DUEL_TURNS = 130  # et une victoire disputée vers le tour 115

Fitness = Callable[[dict, Sequence[int]], List[float]]  # poids, seeds -> score par seed


def spec_of(weights: dict) -> str:
    """Concurrent du banc d'essai jouant exactement ces poids."""
    return "utility:" + ",".join(f"{k}={v}" for k, v in sorted(weights.items()))


def mutate(weights: Dict[str, float], names: Sequence[str], rng: random.Random) -> Dict[str, float]:
    """Variante proche, dans les bornes de chaque poids."""
    child = dict(weights)
    chosen = [n for n in names if rng.random() < MUTATED_SHARE] or [rng.choice(list(names))]
    for name in chosen:
        w = WEIGHTS[name]
        value = child.get(name, w.default) + rng.gauss(0, STEP * (w.high - w.low))
        value = min(w.high, max(w.low, value))
        child[name] = round(value) if w.integer else round(value, 3)
    return child


def evolve(start: dict, names: Sequence[str], fitness: Fitness, seeds: Sequence[int],
           generations: int, population: int, rng: random.Random) -> dict:
    """Recherche locale évolutive avec élimination par moitiés successives."""
    best = start
    for generation in range(generations):
        pool = [best]
        while len(pool) < population:
            child = mutate(best, names, rng)
            if child not in pool:
                pool.append(child)
        scores: List[List[float]] = [[] for _ in pool]
        alive, done = list(range(len(pool))), 0
        while done < len(seeds):
            batch = seeds[done:done + max(2, done)]  # 2, 2, 4, 8... seeds
            for i in alive:
                scores[i] += fitness(pool[i], batch)
            done += len(batch)
            alive.sort(key=lambda i: -statistics.fmean(scores[i]))
            keep = alive[:max(1, (len(alive) + 1) // 2)]
            # Le tenant du titre reste en lice : il sert de référence jusqu'au bout
            alive = keep if 0 in keep else keep + [0]
        winner = max(alive, key=lambda i: statistics.fmean(scores[i]))
        best = pool[winner]
        gain = statistics.fmean(scores[winner]) - statistics.fmean(scores[0])
        score = statistics.fmean(scores[winner])
        print(f"  génération {generation + 1} : {score:.3f} ({gain:+.3f}) {best}", flush=True)
    return best


def solo_fitness(arena: Arena) -> Fitness:
    return lambda weights, seeds: [-turn for turn in arena.race(spec_of(weights), seeds)]


def duel_fitness(arena: Arena, opponents: Sequence[str]) -> Fitness:
    def fitness(weights, seeds):
        totals = [0.0] * len(seeds)
        for victory in (True, False):
            arena.victory = victory
            for opponent in opponents:
                parts = arena.meet([spec_of(weights), opponent], seeds)["concurrents"][0]["parts"]
                totals = [total + part for total, part in zip(totals, parts)]
        return [total / (2 * len(opponents)) for total in totals]

    return fitness


def improvement(fitness: Fitness, old: dict, new: dict, seeds: Sequence[int]) -> Estimate:
    """Gain apparié du nouveau réglage, seed par seed."""
    return estimate([b - a for a, b in zip(fitness(old, seeds), fitness(new, seeds))])


def tune(name: str, profile: dict, args, save: Callable[[dict], None]) -> None:
    """Règle un profil ; save est appelé après chaque étape avec les poids retenus."""
    style, tuned = profile["style"], dict(profile["regle"])
    rng = random.Random(f"{args.seed}/{name}")
    stages = []
    if "economie" in args.stages:
        solo = Arena(turns=SOLO_TURNS, jobs=args.jobs, cache_dir=args.cache)
        stages.append(("économie", ECONOMY_WEIGHTS, solo, solo_fitness(solo),
                       args.generations, args.population, args.seeds, args.validation))
    if "armee" in args.stages:
        duel = Arena(turns=DUEL_TURNS, copies=1, city_states=1, jobs=args.jobs, cache_dir=args.cache)
        # Les duels coûtent plus cher : moitié moins de générations, de variantes et de seeds
        stages.append(("armée", ARMY_WEIGHTS, duel, duel_fitness(duel, OPPONENTS),
                       max(1, args.generations // 2), max(4, args.population // 2),
                       args.seeds[::2], args.validation[::2]))
    for label, names, arena, raw_fitness, generations, population, seeds, validation in stages:
        with arena:
            free = [n for n in names if n not in style]

            def fitness(weights, on_seeds, raw=raw_fitness):
                return raw({**weights, **style}, on_seeds)

            print(f"{name}, étape {label} : {', '.join(free)}", flush=True)
            candidate = evolve(tuned, free, fitness, seeds, generations, population, rng)
            gain = improvement(fitness, tuned, candidate, validation)
            kept = gain.mean > gain.margin  # sinon, le gain peut n'être que du hasard
            print(f"  validation : gain {gain} -> {'retenu' if kept else 'rejeté'}", flush=True)
            if kept:
                tuned = candidate
                save(tuned)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profiles", nargs="+", help="profils à régler (défaut : tous)")
    parser.add_argument("--stages", nargs="+", choices=("economie", "armee"), default=("economie", "armee"))
    parser.add_argument("--generations", type=int, default=8)
    parser.add_argument("--population", type=int, default=12)
    parser.add_argument("--seeds", type=parse_seeds, default="0-15", help="seeds de réglage")
    parser.add_argument("--validation", type=parse_seeds, default="100-119", help="seeds de contrôle")
    parser.add_argument("--seed", type=int, default=0, help="graine de la recherche elle-même")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS)
    parser.add_argument("--cache", type=Path, default=DEFAULT_CACHE)
    parser.add_argument("--output", type=Path, default=PROFILES_PATH)
    args = parser.parse_args()

    profiles = load_profiles()
    for name in args.profiles or list(profiles):
        def save(weights: dict, name=name) -> None:
            profiles[name]["regle"] = weights
            args.output.write_text(json.dumps(profiles, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

        tune(name, profiles[name], args, save)


if __name__ == "__main__":
    main()
