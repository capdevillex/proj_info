"""
Entraînement de l'IA neuronale (core/ai/neural/) : imitation de départ, puis algorithme génétique.

    python tools/ai_evolve.py imiter   --out DOSSIER
    python tools/ai_evolve.py evoluer  --out DOSSIER/evolution --depart DOSSIER/imitation.npz --minutes 60
    python tools/ai_evolve.py mesurer  --modeles DOSSIER/evolution/champion.npz --parties 100

- imiter : des parties de l'IA par utilité sont observées, et le réseau apprend à choisir comme
  elle (descente de gradient). Ce n'est qu'un point de départ.
- evoluer : algorithme génétique. Chaque individu (un réseau) joue les mêmes parties que les
  autres de sa génération ; les meilleurs sont gardés (élites), les autres remplacés par les
  enfants de vainqueurs de tournois, croisés et mutés. L'amplitude des mutations est un gène :
  chaque individu porte la sienne, qui mute avec lui. Les cartes changent à chaque génération,
  les adversaires sont variés, dont d'anciens champions. L'état est enregistré après chaque
  génération : relancer la même commande reprend où l'on en était, et donne le même résultat.
- mesurer : duels sur des seeds jamais vues (900000 et plus), positions permutées.

Les seeds d'entraînement commencent à 100000, celles de validation à 500000.
"""

import argparse
import contextlib
import json
import math
import os
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402

import ai_arena as arena  # noqa: E402  (règle aussi l'environnement SDL et le chemin du projet)
from config import GameConfig as gc  # noqa: E402
from core.ai.neural import features, network  # noqa: E402
from core.ai.neural.neural_ai import RECRUITS, NeuralAI  # noqa: E402
from core.map_size import MapSize  # noqa: E402
from core.relations import Proposal  # noqa: E402
from core.systems import diplomacy as rules  # noqa: E402
from world.unit import UnitType  # noqa: E402

TRAIN_SEEDS, VALIDATION_SEEDS, TEST_SEEDS = 100_000, 500_000, 900_000
JOBS = 5

# Aptitude d'une partie : une victoire vaut toujours plus qu'une partie non gagnée
WIN, WIN_SPEED = 1.0, 0.2  # victoire, plus au mieux ce bonus si elle est rapide
ALIVE, SHARE = 0.1, 0.7  # survie, puis part des points (plafonnée au double de la parité)
BEATEN = 0.85  # la part des points vaut moins quand un autre a gagné
ELIMINATED = 0.1  # au plus, en proportion du temps tenu

# Algorithme génétique
POPULATION, ELITES, TOURNAMENT = 30, 4, 3
CROSSOVER = 0.5  # part des enfants issus de deux parents
SIGMA_START, SIGMA_MIN, SIGMA_MAX, SIGMA_RATE = 0.12, 0.02, 0.6, 0.25
HALL_EVERY = 3  # générations entre deux champions conservés comme adversaires
SCRIPTED = ("utility", "utility:agressif", "utility:batisseur", "advanced", "basic")
SCRIPTED_WEIGHTS = (0.4, 0.2, 0.15, 0.15, 0.1)


class _Serial:
    """Exécute les parties dans ce processus (--jobs 1, et les tests)."""

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    map = staticmethod(map)


def pool_of(jobs: int):
    return ProcessPoolExecutor(jobs) if jobs > 1 else _Serial()


# ---------- Partie ----------


def neural(kingdom, theta, rng) -> NeuralAI:
    return NeuralAI(kingdom.kingdom_id, {}, rng=rng, model=network.Network(theta))


def play(specs, seed, turns, size, cache=arena.DEFAULT_CACHE) -> dict:
    """Joue une partie. specs : par royaume, un nom d'IA (voir ai_arena) ou des poids de réseau."""
    city_states = 0 if len(specs) == 2 else 2
    with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
        names = [s if isinstance(s, str) else "utility" for s in specs]
        state, engine = arena.create_game(names, seed, arena.load_map(seed, cache, size), city_states)
        for i, spec in enumerate(specs):
            if not isinstance(spec, str):
                rng = random.Random(f"{seed}/{i}")
                engine._ai_controllers[i] = neural(state.get_kingdom(i), spec, rng)
        out = [None] * len(specs)  # tour d'élimination
        with contextlib.redirect_stderr(arena._ErrorCounter()) as errors:
            for _ in range(turns):
                engine.end_turn()
                alive = arena.survivors(state, len(specs))
                for i in range(len(specs)):
                    if i not in alive and out[i] is None:
                        out[i] = state.turn
                if arena.winner_of(state) is not None or len(alive) <= 1:
                    break
    return {
        "tours": state.turn, "vainqueur": arena.winner_of(state), "fin": state.victory_type,
        "elimines": out, "erreurs": errors.count, "trace": errors.first,
        "royaumes": [arena.measure(state, i, 0) for i in range(len(specs))],
    }


def fitness(game: dict, seat: int, turns: int) -> float:
    """Aptitude graduée d'un royaume à l'issue d'une partie."""
    winner, players = game["vainqueur"], len(game["royaumes"])
    if winner == seat:
        return WIN + WIN_SPEED * max(0.0, 1 - game["tours"] / turns)
    if game["elimines"][seat] is not None:
        return ELIMINATED * min(1.0, game["elimines"][seat] / turns)
    total = sum(r["points"] for r in game["royaumes"])
    share = game["royaumes"][seat]["points"] / total if total else 0.0
    value = SHARE * min(1.0, share * players / 2)
    return ALIVE + value * (BEATEN if winner is not None and winner < players else 1.0)


def _fitness_job(job) -> float:
    theta, setup = job
    specs = list(setup["opponents"])
    specs.insert(setup["seat"], theta)
    game = play(specs, setup["seed"], setup["turns"], MapSize(setup["size"]))
    if game["erreurs"]:
        print(game["trace"], file=sys.stderr)
        return 0.0
    return fitness(game, setup["seat"], setup["turns"])


# ---------- Imitation ----------


class Recorder:
    """Observe une IA par utilité et note, à chaque décision, ce que le réseau aurait eu à choisir.

    Le double (NeuralAI) partage la vue, l'économie et l'armée du professeur ; il ne fait que
    décrire les actions possibles. Les engins du moteur sont écoutés pour savoir ce qu'il fait.
    """

    def __init__(self, engine, teacher, samples: dict, rng: random.Random):
        self.engine, self.teacher, self.samples, self.rng = engine, teacher, samples, rng
        self.active = False
        double = NeuralAI(teacher.kingdom_id, {}, model=network.Network.random(0))
        double.view, double.economy = teacher.view, teacher.economy
        double.military, double.diplomat = teacher.military, teacher.diplomat
        self.double = double

        begin, play_turn = teacher.view.begin_turn, teacher.play_turn

        def begin_turn(state, engine_):
            begin(state, engine_)
            teacher.economy.begin_turn()
            teacher.military.assess()
            double.watch_rivals()
            self.new_turn()

        def turn(state, engine_):
            self.active = True
            try:
                play_turn(state, engine_)
                self.end_turn()
            finally:
                self.active = False

        teacher.view.begin_turn = begin_turn
        teacher.play_turn = turn
        self._hook(engine, "start_research", self.on_research)
        self._hook(engine, "buy_unit", self.on_recruit)
        self._hook(engine, "buy_tile", self.on_tile)
        self._hook(engine, "build_construction", self.on_build)
        self._hook(engine, "move_unit", self.on_move)
        self._hook(engine, "attack_unit", self.on_attack)
        self._hook(engine, "found_city", self.on_found)
        self._hook(engine.diplomacy, "declare_war", self.on_war)
        self._hook(engine.diplomacy, "propose", self.on_offer)
        self._hook(engine.diplomacy, "give", self.on_gift)

    def _hook(self, target, name, observer):
        original = getattr(target, name)

        def hooked(*args, **kwargs):
            if self.active:
                observer(*args)
            return original(*args, **kwargs)

        setattr(target, name, hooked)

    def add(self, family: str, choices: list, positive: list) -> None:
        if len(choices) > 1 and positive and len(positive) < len(choices):
            label = np.zeros(len(choices), dtype=bool)
            label[positive] = True
            self.samples[family].append(
                (np.stack([c.x for c in choices]), label, choices[positive[0]].tag)
            )

    def new_turn(self) -> None:
        me = self.double.kingdom_id
        situation = self.double.situation()
        state = self.double.view.state
        self.diplomacy = {
            other: [self.double.diplo_choices(other, situation), "nothing"]
            for other in sorted(rules.known_kingdoms(state, me))
        }
        self.units = None
        self.purchases = []  # (dépenses offertes, sorte achetée, cible)
        self.acts = {}  # id d'unité -> (dernière tuile visée, cible frappée)

    def end_turn(self) -> None:
        for choices, kind in self.diplomacy.values():
            self.add("diplo", choices, [i for i, c in enumerate(choices) if c.tag == kind])
        self.snapshot()
        tiles = self.double.view.state.map.tiles
        for unit_id, choices in self.units.items():
            dest, target, start = self.acts.get(unit_id, (None, None, None))
            if target is not None:
                positive = [i for i, c in enumerate(choices) if c.tag == "strike" and c.target == target]
            elif dest is None:
                positive = [0]
            else:
                # Les destinations les plus proches de la sienne, à une tuile près
                gaps = [
                    math.inf if c.tag == "strike" else
                    0 if c.dest == dest else 1 if c.dest in tiles[dest].neighbors else math.inf
                    for c in choices
                ]
                best = min(gaps)
                positive = [i for i, g in enumerate(gaps) if g == best < math.inf]
            self.add("unit", choices, positive)
        self.purchases.append((self.double.spend_choices(self.double.situation()), "stop", None))
        for choices, kind, target in self.purchases:
            same = [i for i, c in enumerate(choices) if c.tag == kind]
            exact = [i for i in same if choices[i].target == target]
            self.add("spend", choices, exact or same)

    def snapshot(self) -> None:
        """Actions offertes à chaque unité, avant que la première ne bouge."""
        if self.units is not None:
            return
        self.active = False
        double, view = self.double, self.double.view
        double.plan_army()
        double._combat_zone = view.hops(view.enemies, 9)
        situation = double.situation()
        army = view.army()
        army = self.rng.sample(army, min(12, len(army)))  # assez d'exemples sans tout décrire
        self.units = {u.id: double.unit_choices(u, situation) for u in army}
        self.active = True

    def mine(self, owner: int) -> bool:
        return owner == self.double.kingdom_id

    def on_research(self, kingdom_id, tech_id):
        choices = self.double.research_choices(self.double.situation())
        self.add("research", choices, [i for i, c in enumerate(choices) if c.target == tech_id])

    def spending(self, kind, target=None):
        self.purchases.append((self.double.spend_choices(self.double.situation()), kind, target))

    def on_recruit(self, unit_type, tile_id, owner):
        kinds = {t: k for k, t in RECRUITS.items()}
        kinds[UnitType.COLON] = "colon"
        if unit_type in kinds:
            self.spending(kinds[unit_type])

    def on_tile(self, tile_id, city, owner):
        self.spending("annex", tile_id)

    def on_build(self, tile, name, owner):
        kind = {"Ferme": "farm", "Scierie": "sawmill", "Mine": "mine",
                "Université": "university", "Fort": "fort"}.get(name)
        if kind:
            self.spending(kind, tile.id)

    def on_move(self, unit, target, *_):
        if not self.mine(unit.owner):
            return
        if unit.unit_type == UnitType.COLON:
            self.site(unit, self.teacher.economy.colon_sites.get(unit.id))
        else:
            self.snapshot()
            _, struck, start = self.acts.get(unit.id, (None, None, unit.tile_id))
            self.acts[unit.id] = (target, struck, start)

    def on_attack(self, attacker, target):
        if self.mine(attacker.owner):
            self.snapshot()
            dest, _, start = self.acts.get(attacker.id, (None, None, attacker.tile_id))
            self.acts[attacker.id] = (dest, target, start)

    def on_found(self, colon, *_):
        if self.mine(colon.owner):
            self.site(colon, colon.tile_id)

    def site(self, colon, site):
        if site is None:
            return
        choices = self.double.site_choices(colon, self.double.situation())
        tiles = self.double.view.state.map.tiles
        positive = [i for i, c in enumerate(choices) if c.dest == site]
        positive = positive or [i for i, c in enumerate(choices) if c.dest in tiles[site].neighbors]
        self.add("site", choices, positive)

    def on_war(self, a, b):
        if self.mine(a) and b in self.diplomacy:
            self.diplomacy[b][1] = "war"

    def on_offer(self, proposal: Proposal):
        if self.mine(proposal.sender) and proposal.receiver in self.diplomacy:
            kind = {rules.PEACE: "peace", rules.ALLIANCE: "alliance", rules.TRADE: "trade"}.get(proposal.kind)
            if kind:
                self.diplomacy[proposal.receiver][1] = kind

    def on_gift(self, a, b):
        if self.mine(a) and b in self.diplomacy:
            self.diplomacy[b][1] = "gift"


def _record_job(job) -> dict:
    """Une partie observée : deux ou quatre IA par utilité."""
    index, seed, turns = job
    players, size = (2, MapSize.MEDIUM) if index % 3 == 0 else (4, MapSize.MEDIUM if index % 3 == 1 else MapSize.LARGE)
    teachers = ["utility", "utility:agressif"] * (players // 2)
    if index % 2:
        teachers.reverse()
    samples = {family: [] for family in features.FAMILIES}
    rng = random.Random(seed)
    with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
        state, engine = arena.create_game(
            teachers, seed, arena.load_map(seed, arena.DEFAULT_CACHE, size), 0 if players == 2 else 2)
        # Un seul royaume observé par partie : les écoutes du moteur ne se mêlent pas
        seat = index % players
        Recorder(engine, engine._ai_controllers[seat], samples, rng)
        with contextlib.redirect_stderr(arena._ErrorCounter()) as errors:
            for _ in range(turns):
                engine.end_turn()
                if arena.winner_of(state) is not None:
                    break
    if errors.count:
        raise RuntimeError(errors.first)
    # Plafond par partie, pour qu'une longue guerre ne domine pas l'apprentissage
    for family, cap in (("unit", 600), ("spend", 400), ("diplo", 120)):
        if len(samples[family]) > cap:
            samples[family] = rng.sample(samples[family], cap)
    return samples


def fit_family(net: network.Network, family: str, samples: list, epochs: int, seed: int) -> str:
    """Apprend à une famille à choisir comme le professeur (entropie croisée, Adam)."""
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(samples))
    held = [samples[i] for i in order[:len(order) // 10]]
    train = [samples[i] for i in order[len(order) // 10:]]
    # Les choix rares (s'arrêter, frapper...) pèsent davantage, sans écraser les autres
    counts = {}
    for _, _, tag in train:
        counts[tag] = counts.get(tag, 0) + 1
    weight = {tag: (len(train) / len(counts) / n) ** 0.5 for tag, n in counts.items()}

    layer = net.layers[family]  # des vues sur net.theta : mises à jour en place
    momentum = {k: np.zeros_like(v) for k, v in layer.items()}
    variance = {k: np.zeros_like(v) for k, v in layer.items()}
    step, batch = 0, 64
    for _ in range(epochs):
        for chunk in np.array_split(rng.permutation(len(train)), max(1, len(train) // batch)):
            rows = [train[i] for i in chunk]
            sizes = [len(x) for x, _, _ in rows]
            x = np.concatenate([r[0] for r in rows])
            label = np.concatenate([r[1] for r in rows])
            starts = np.concatenate([[0], np.cumsum(sizes)[:-1]])
            hidden = np.tanh(x @ layer["W"] + layer["b"])
            scores = hidden @ layer["v"] + layer["c"] + x @ layer["s"]
            scores = scores - np.repeat(np.maximum.reduceat(scores, starts), sizes)
            exp = np.exp(scores)
            p = exp / np.repeat(np.add.reduceat(exp, starts), sizes)
            good = p * label
            q = good / np.repeat(np.maximum(1e-9, np.add.reduceat(good, starts)), sizes)
            w = np.repeat([weight[r[2]] for r in rows], sizes).astype(np.float32)
            d = (p - q) * w / len(rows)
            back = np.outer(d, layer["v"]) * (1 - hidden ** 2)
            grads = {
                "W": x.T @ back, "b": back.sum(0), "v": hidden.T @ d,
                "c": np.array([d.sum()], dtype=np.float32), "s": x.T @ d,
            }
            step += 1
            for key, value in layer.items():
                g = grads[key] + 1e-4 * value
                momentum[key] = 0.9 * momentum[key] + 0.1 * g
                variance[key] = 0.999 * variance[key] + 0.001 * g * g
                value -= 0.01 * (momentum[key] / (1 - 0.9 ** step)) / (np.sqrt(variance[key] / (1 - 0.999 ** step)) + 1e-8)
    right = [bool(label[np.argmax(net.scores(family, x))]) for x, label, _ in held]
    by_tag = {}
    for (_, _, tag), ok in zip(held, right):
        by_tag.setdefault(tag, []).append(ok)
    chance = [label.mean() for _, label, _ in held]
    accuracy = statistics.fmean(right) if right else 0.0
    return (f"{family:9} {len(train):6} exemples ; accord {accuracy:.0%} "
            f"(au hasard {statistics.fmean(chance) if chance else 0:.0%}) ; "
            + ", ".join(f"{t} {statistics.fmean(v):.0%}/{len(v)}" for t, v in sorted(by_tag.items())))


def save_samples(path: Path, samples: dict, about: dict) -> None:
    """Garde les exemples observés, pour d'autres apprentissages (npz sans pickle).

    Par famille : X, une ligne par action offerte ; bon, celles que le professeur approuve ;
    tailles, le nombre d'actions de chaque décision, dans l'ordre des lignes ; sorte, celle du
    choix du professeur.
    """
    arrays = {"version": np.int64(features.FEATURE_VERSION), "about": np.array(json.dumps(about))}
    for family, rows in samples.items():
        if rows:
            arrays[f"{family}_X"] = np.concatenate([x for x, _, _ in rows])
            arrays[f"{family}_bon"] = np.concatenate([label for _, label, _ in rows])
            arrays[f"{family}_tailles"] = np.array([len(x) for x, _, _ in rows])
            arrays[f"{family}_sorte"] = np.array([tag for _, _, tag in rows])
    np.savez_compressed(path, **arrays)


def load_samples(path: Path) -> dict:
    """Relit les exemples écrits par save_samples."""
    samples = {family: [] for family in features.FAMILIES}
    with np.load(path, allow_pickle=False) as data:
        if int(data["version"]) != features.FEATURE_VERSION:
            raise ValueError("exemples d'une autre version des entrées")
        for family in features.FAMILIES:
            if f"{family}_X" not in data:
                continue
            ends = np.cumsum(data[f"{family}_tailles"])[:-1]
            samples[family] = [
                (x, label, str(tag)) for x, label, tag in zip(
                    np.split(data[f"{family}_X"], ends), np.split(data[f"{family}_bon"], ends),
                    data[f"{family}_sorte"])
            ]
    return samples


def imitate(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    start = time.time()
    data = out / "exemples.npz"
    if args.reprendre and data.exists():
        samples = load_samples(data)
    else:
        jobs = [(i, TRAIN_SEEDS - 1000 + i, args.tours) for i in range(args.parties)]
        samples = {family: [] for family in features.FAMILIES}
        with pool_of(args.jobs) as pool:
            for game in pool.map(_record_job, jobs):
                for family, rows in game.items():
                    samples[family] += rows
        print(f"{args.parties} parties observées en {time.time() - start:.0f} s", flush=True)
        save_samples(data, samples, {"parties": args.parties, "tours": args.tours, "graine": args.graine})
    net = network.Network.random(args.graine, scale=0.5)
    for family, rows in samples.items():
        print(fit_family(net, family, rows, args.epoques, args.graine), flush=True)
        net.save(out / "imitation.npz", origine="imitation", parties=args.parties)
    print(f"imitation terminée en {time.time() - start:.0f} s")


# ---------- Algorithme génétique ----------


def scales(theta: np.ndarray) -> np.ndarray:
    """Ordre de grandeur de chaque poids (celui de son tableau) : l'unité des mutations."""
    reference = network.Network.random(0).layers
    result, layers = np.empty_like(theta), network.Network(theta).layers
    start = 0
    for family, arrays in network.shapes().items():
        for name, shape in arrays:
            end = start + int(np.prod(shape))
            usual = float(np.sqrt(np.mean(reference[family][name] ** 2)))
            own = float(np.sqrt(np.mean(layers[family][name] ** 2)))
            result[start:end] = max(usual, own, 0.05)
            start = end
    return result


def crossover(a: np.ndarray, b: np.ndarray, rng) -> np.ndarray:
    """Échange des neurones entiers : poids d'entrée, biais et sortie d'un neurone vont ensemble."""
    child = a.copy()
    target, other = network.Network(child).layers, network.Network(b).layers
    for family, layer in target.items():
        swap = rng.random(network.HIDDEN) < 0.5
        layer["W"][:, swap] = other[family]["W"][:, swap]
        layer["b"][swap] = other[family]["b"][swap]
        layer["v"][swap] = other[family]["v"][swap]
        swap = rng.random(len(layer["s"])) < 0.5
        layer["s"][swap] = other[family]["s"][swap]
    return child


def breed(population, sigmas, scores, scale, rng):
    """Génération suivante : les élites telles quelles, puis les enfants des tournois."""
    ranked = sorted(range(len(population)), key=lambda i: -scores[i])
    elites = ranked[:min(ELITES, len(population) - 1)]
    children = [population[i] for i in elites]
    steps = [sigmas[i] for i in elites]

    def select():
        entrants = rng.choice(len(population), min(TOURNAMENT, len(population)), replace=False)
        return max(entrants, key=lambda i: scores[i])

    while len(children) < len(population):
        a, b = select(), select()
        child, sigma = population[a], sigmas[a]
        if rng.random() < CROSSOVER and a != b:
            child, sigma = crossover(population[a], population[b], rng), math.sqrt(sigmas[a] * sigmas[b])
        sigma = float(np.clip(sigma * math.exp(SIGMA_RATE * rng.standard_normal()), SIGMA_MIN, SIGMA_MAX))
        noise = rng.standard_normal(len(child)).astype(np.float32)
        children.append((child + sigma * scale * noise).astype(np.float32))
        steps.append(sigma)
    return children, steps, len(elites)


def setups(generation: int, seed: int, games: int, hall: list, turns: int) -> list:
    """Parties d'une génération, les mêmes pour tous ses individus."""
    rng = random.Random(f"{seed}/{generation}")
    result = []
    for g in range(games):
        four = g % 4 == 3
        size = MapSize.LARGE if g % 8 == 7 else MapSize.MEDIUM
        opponents = []
        for k in range(3 if four else 1):
            # En duel, une partie sur quatre contre un ancien champion, dès qu'il y en a
            if hall and (g % 4 == 2 if not four else k == 0):
                opponents.append(rng.choice(hall[-5:]))
            else:
                opponents.append(rng.choices(SCRIPTED, SCRIPTED_WEIGHTS)[0])
        result.append({
            "seed": TRAIN_SEEDS + 1000 * seed + generation * games + g,
            # Les places tournent d'une génération à l'autre
            "seat": (g // 4 + g + generation) % (len(opponents) + 1),
            "opponents": opponents, "size": size.value,
            "turns": turns if size is MapSize.MEDIUM else turns + 20,
        })
    return result


def evolve(args) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    checkpoint = out / "etat.npz"
    if checkpoint.exists():
        with np.load(checkpoint, allow_pickle=False) as data:
            generation = int(data["generation"])
            population, sigmas = list(data["population"]), list(data["sigmas"])
            previous, hall = list(data["previous"]), list(data["hall"])
        print(f"reprise à la génération {generation}")
    else:
        rng = np.random.default_rng([args.graine, 0])
        if args.depart:
            start = network.load(Path(args.depart))
            if start is None:
                raise SystemExit(f"poids illisibles : {args.depart}")
            scale = scales(start.theta)
            population = [start.theta] + [
                (start.theta + SIGMA_START * scale * rng.standard_normal(len(scale))).astype(np.float32)
                for _ in range(args.population - 1)
            ]
        else:
            population = [network.Network.random(args.graine * 1000 + i).theta for i in range(args.population)]
        sigmas = [SIGMA_START] * len(population)
        generation, previous, hall = 0, [math.nan] * len(population), []

    began, longest = time.time(), 0.0
    with pool_of(args.jobs) as pool:
        while generation < args.generations and time.time() - began + longest < args.minutes * 60:
            start = time.time()
            turns = min(args.tours_max, args.tours + 4 * generation)
            matches = setups(generation, args.graine, args.parties, hall, turns)
            results = list(pool.map(_fitness_job, [(t, m) for t in population for m in matches]))
            table = np.array(results).reshape(len(population), len(matches))
            raw = table.mean(axis=1)
            # Une élite garde la mémoire de ses parties passées : moins de chance au tirage
            scores = [r if math.isnan(p) else (r + p) / 2 for r, p in zip(raw, previous)]
            best = int(np.argmax(scores))
            champion = network.Network(population[best])
            champion.save(out / "champion.npz", generation=generation, aptitude=float(scores[best]))
            champion.save(out / f"champion_{generation:03d}.npz", generation=generation)
            if generation % HALL_EVERY == 0:
                hall.append(population[best])
            entry = {
                "generation": generation, "tours": turns, "meilleur": round(float(scores[best]), 3),
                "moyenne": round(float(raw.mean()), 3),
                "elites": round(float(np.mean(sorted(scores)[-ELITES:])), 3),
                "victoires_meilleur": int((table[best] >= WIN).sum()), "parties": len(matches),
                "sigma": round(float(np.median(sigmas)), 3), "secondes": round(time.time() - start),
            }
            with open(out / "journal.jsonl", "a", encoding="utf-8") as log:
                log.write(json.dumps(entry) + "\n")
            print(entry, flush=True)

            rng = np.random.default_rng([args.graine, generation + 1])
            population, sigmas, kept = breed(
                population, sigmas, scores, scales(population[best]), rng)
            ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
            previous = [scores[i] for i in ranked[:kept]] + [math.nan] * (len(population) - kept)
            generation += 1
            partial = out / "etat.partiel.npz"
            with open(partial, "wb") as file:
                np.savez(file, generation=generation, population=np.stack(population),
                         sigmas=np.array(sigmas), previous=np.array(previous),
                         hall=np.stack(hall) if hall else np.empty((0, network.size()), np.float32))
            partial.replace(checkpoint)
            longest = max(longest, time.time() - start)
    print(f"arrêt à la génération {generation}")


# ---------- Mesure ----------


def _duel_job(job) -> tuple:
    theta, opponent, seed, seat, turns, size = job
    specs = [opponent]
    specs.insert(seat, theta)
    game = play(specs, seed, turns, MapSize(size))
    points = [r["points"] for r in game["royaumes"]]
    if game["vainqueur"] is not None and game["vainqueur"] < 2:
        share = float(game["vainqueur"] == seat)
    else:
        share = points[seat] / sum(points) if sum(points) else 0.5
    return (share, float(game["vainqueur"] == seat), float(game["vainqueur"] == 1 - seat),
            fitness(game, seat, turns), game["erreurs"], game["tours"])


def duels(pool, theta, opponent, size, games, turns, first_seed) -> dict:
    """games parties contre un adversaire : chaque seed est jouée des deux places."""
    jobs = [(theta, opponent, first_seed + s, seat, turns, size.value)
            for s in range(games // 2) for seat in (0, 1)]
    results = list(pool.map(_duel_job, jobs))
    pairs = [results[i:i + 2] for i in range(0, len(results), 2)]
    row = {
        name: arena.estimate([statistics.fmean(r[k] for r in pair) for pair in pairs])
        for k, name in enumerate(("part", "victoires", "defaites", "aptitude"))
    }
    row["erreurs"] = sum(r[4] for r in results)
    row["tours"] = statistics.median(r[5] for r in results)
    row["parties"] = len(results)
    return row


def measure(args) -> None:
    models = {}
    for text in args.modeles:
        if text == "aleatoire":
            models[text] = network.Network.random(12345).theta
        else:
            net = network.load(Path(text))
            if net is None:
                raise SystemExit(f"poids illisibles : {text}")
            models[Path(text).stem] = net.theta
    report = []
    with pool_of(args.jobs) as pool:
        for size in args.tailles:
            for name, theta in models.items():
                for opponent in args.adversaires:
                    row = duels(pool, theta, opponent, MapSize(size), args.parties, args.tours, args.seed)
                    print(f"{size:6} {name:14} contre {opponent:18} {row['parties']} parties : "
                          f"part {row['part']}  victoires {row['victoires']}  défaites {row['defaites']}  "
                          f"aptitude {row['aptitude']}  médiane {row['tours']:.0f} tours  "
                          f"{row['erreurs']} erreur(s)", flush=True)
                    report.append({"taille": size, "modele": name, "adversaire": opponent, **{
                        k: list(v) if isinstance(v, tuple) else v for k, v in row.items()}})
                    if args.json:
                        Path(args.json).write_text(json.dumps(report, indent=1), encoding="utf-8")


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="commande", required=True)

    p = commands.add_parser("imiter", help="apprend à choisir comme l'IA par utilité")
    p.add_argument("--parties", type=int, default=90)
    p.add_argument("--tours", type=int, default=160)
    p.add_argument("--epoques", type=int, default=12)
    p.add_argument("--reprendre", action="store_true", help="réapprend sur les exemples déjà enregistrés")
    p.set_defaults(run=imitate)

    p = commands.add_parser("evoluer", help="algorithme génétique, avec reprise")
    p.add_argument("--depart", help="poids de départ ; sans eux, des réseaux au hasard")
    p.add_argument("--minutes", type=float, default=60, help="durée de cet appel")
    p.add_argument("--generations", type=int, default=1000, help="total à atteindre")
    p.add_argument("--population", type=int, default=POPULATION)
    p.add_argument("--parties", type=int, default=12, help="parties par individu et par génération")
    p.add_argument("--tours", type=int, default=100, help="longueur des parties au début")
    p.add_argument("--tours-max", type=int, default=180)
    p.set_defaults(run=evolve)

    p = commands.add_parser("mesurer", help="duels sur des seeds jamais vues")
    p.add_argument("--modeles", nargs="+", required=True, help='fichiers de poids, ou "aleatoire"')
    p.add_argument("--adversaires", nargs="+", default=["utility", "advanced", "basic"])
    p.add_argument("--tailles", nargs="+", default=["medium", "large"])
    p.add_argument("--parties", type=int, default=100)
    p.add_argument("--tours", type=int, default=300)
    p.add_argument("--seed", type=int, default=TEST_SEEDS)
    p.add_argument("--json")
    p.set_defaults(run=measure)

    for p in commands.choices.values():
        p.add_argument("--jobs", type=int, default=JOBS)
        if p.prog.split()[-1] != "mesurer":
            p.add_argument("--out", required=True, help="dossier des résultats")
            p.add_argument("--graine", type=int, default=0)
    args = parser.parse_args(argv)
    args.run(args)


if __name__ == "__main__":
    main()
