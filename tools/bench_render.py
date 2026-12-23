"""
Banc de mesure du rendu et des tours, reproductible et sans écran.

Joue une partie IA jusqu'au milieu de partie (seed fixe), puis mesure le temps de calcul
d'images 1920x1080 complètes, interface comprise. L'envoi à l'écran n'est pas compté.

Exemples :
    python tools/bench_render.py
    python tools/bench_render.py --seed 7 --turns 60 --json /tmp/mesures.json
    python tools/bench_render.py --profile pan_zoom3
"""

import argparse
import contextlib
import cProfile
import io
import json
import os
import pstats
import random
import statistics
import subprocess
import sys
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)  # images et données sont lues par chemins relatifs
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SIZE = (1920, 1080)
FRAMES = 150  # images mesurées par scénario
WARMUP = 3  # images jouées avant la mesure ; la toute première est mesurée à part
DT = 1 / 60
TIMED_TURNS = 5  # tours chronométrés après la mise en place
MOUSE = (1000, 500)


def _milliseconds(call) -> float:
    start = time.perf_counter()
    call()
    return (time.perf_counter() - start) * 1000


def _summary(times: list[float]) -> dict:
    """Médiane, 95e centile et pire valeur, en millisecondes."""
    ordered = sorted(times)
    return {
        "mediane": round(statistics.median(ordered), 2),
        "p95": round(ordered[int(0.95 * (len(ordered) - 1))], 2),
        "max": round(ordered[-1], 2),
    }


def surface_bytes(*roots) -> int:
    """Octets des surfaces pygame (et tableaux) atteignables depuis ces objets du rendu."""
    import pygame

    seen, stack, total = set(), list(roots), 0
    while stack:
        item = stack.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if isinstance(item, pygame.Surface):
            total += item.get_pitch() * item.get_height() if item.get_parent() is None else 0
        elif hasattr(item, "nbytes"):
            total += item.nbytes
        elif isinstance(item, dict):
            stack += item.values()
        elif isinstance(item, (list, tuple, set)):
            stack += item
        elif type(item).__module__.startswith("ui."):
            stack += vars(item).values()
    return total


class Bench:
    """Partie en cours et tout ce qu'il faut pour en dessiner une image."""

    def __init__(self, seed: int, turns: int, map_size: str = "large"):
        self.times = {}
        start = time.perf_counter()
        import pygame

        from ui import main

        self.pygame, self.main = pygame, main
        self.times["demarrage"] = (time.perf_counter() - start) * 1000

        from config import GameConfig as gc
        from core.ai.factory import register_controllers
        from core.map_size import MapSize
        from core.new_game import LIMITS, GameSettings
        from ui.camera import Camera
        from ui.ui_utils import compute_tile_size
        from world.map import Map
        from world.selector import UnitSelector

        settings = GameSettings(
            ai_kingdoms=LIMITS["ai_kingdoms"][1], city_states=LIMITS["city_states"][1], seed=seed,
            map_size=MapSize(map_size),
        )
        self.times["carte"] = min(
            _milliseconds(lambda: Map(*settings.map_size.dimensions, seed, gc.TILE_AVG_AREA))
            for _ in range(3)
        )
        random.seed(seed)
        self.state, self.engine = main._setup_game(seed, settings)
        register_controllers(self.engine, random.Random(seed))  # IA aux tirages reproductibles
        for _ in range(turns):
            self.engine.end_turn()
        turn_times = [_milliseconds(self.engine.end_turn) for _ in range(TIMED_TURNS)]
        self.times["fin_de_tour"] = statistics.median(turn_times)

        # On regarde la partie depuis le plus grand royaume, avec ses villes et son brouillard
        owners = [city.owner for city in self.state.cities]
        self.state.set_current_player(max(sorted(set(owners)), key=owners.count))

        self.screen = pygame.display.set_mode(SIZE)
        self.camera = Camera()

        def build_interface():
            self.renderer = main.RenderPipeline(main.font, gc.BIOME_COLORS)
            self.ui = main.UIManager(self.engine, self.renderer, main.button_font, self.camera)

        self.times["interface"] = _milliseconds(build_interface)
        self.ui.update_positions(*SIZE)
        self.selector = UnitSelector()
        self.tile_size = compute_tile_size(*SIZE, self.state.map)

    def frame(self) -> None:
        """Une image, comme dans la boucle principale."""
        game_map = self.state.map
        self.camera.update(DT, game_map, self.tile_size, *SIZE)
        hovered = self.main.get_hovered_tile(game_map, self.camera, self.tile_size)
        self.ui.hovered_tile = hovered
        self.ui.selected_unit = self.selector.selected_unit
        self.ui.attackable_tiles = self.selector.get_attackable_tiles()
        self.ui.update(MOUSE, DT)
        self.screen.fill((6, 8, 14))
        self.renderer.render(
            self.screen, self.state, self.camera, self.tile_size, hovered, DT, self.selector
        )
        self.ui.draw(self.screen, self.main.UnitType.SOLDIER, MOUSE)

    def look(self, zoom: float) -> None:
        """Centre la caméra sur la plus grande ville."""
        city = max(self.state.cities, key=lambda c: (len(c.tile_ids), -c.id))
        x, y = self.state.map.tiles[city.center_tile_id].center
        self.camera.center_on(x * self.tile_size, y * self.tile_size, *SIZE, zoom)

    def measure(self, step=lambda i: None, frames: int = FRAMES) -> dict:
        """Chronomètre des images ; `step(i)` agit avant chacune et compte dans son temps."""
        for _ in range(WARMUP):
            self.frame()

        def one(i):
            step(i)
            self.frame()

        return _summary([_milliseconds(lambda: one(i)) for i in range(frames)])

    # --- Scénarios : chacun prépare la vue et retourne ses mesures ---

    def still(self, zoom):
        self.look(zoom)
        return self.measure()

    def pan(self, zoom):
        """Déplacement régulier de 9 pixels d'écran par image, en aller-retour."""
        self.look(zoom)

        def step(i):
            self.camera.x += (9 if i < FRAMES // 2 else -9) / zoom

        return self.measure(step)

    def zoom_sweep(self):
        """Zoom avant complet puis arrière, un cran de molette toutes les deux images."""
        self.look(1)

        def step(i):
            if i % 2 == 0:
                self.camera.apply_zoom(MOUSE, 1 if i < FRAMES // 2 else -1)

        return self.measure(step)

    def selection(self, zoom):
        """Unité de plus grande portée sélectionnée, caméra en déplacement."""
        unit = max(self.state.units, key=lambda u: (u.max_distance, -u.id))
        unit.reset_turn()
        self.selector.select_unit(unit, self.state)
        try:
            return self.pan(zoom)
        finally:
            self.selector.deselect_unit()

    def colon(self, zoom):
        """Colon sélectionné, donc carte hachurée, caméra en déplacement."""
        from world.unit import create_unit

        city = next(c for c in self.state.cities if c.owner == self.state.current_player)
        colon = create_unit(self.main.UnitType.COLON, city.center_tile_id, city.owner)
        self.selector.select_unit(colon, self.state)
        try:
            return self.pan(zoom)
        finally:
            self.selector.deselect_unit()

    def after_action(self, zoom):
        """Image qui suit une action du joueur : une unité bouge et les caches sont vidés."""
        self.look(zoom)
        own = [u for u in self.state.units if u.owner == self.state.current_player] or self.state.units

        def step(i):
            unit = own[i % len(own)]
            tiles = self.state.map.tiles
            target = sorted(tiles[unit.tile_id].neighbors)[0]
            tiles[unit.tile_id].remove_unit(unit)
            tiles[target].add_unit(unit)
            self.state.update_fow()
            self.renderer.clear_cache()

        return self.measure(step, frames=10)

    def animations(self, zoom):
        """Toutes les unités de la carte se déplacent ou frappent sans cesse."""
        from core.actions import UnitAttacked, UnitMoved

        self.look(zoom)
        state, animator = self.state, self.renderer.animator
        tiles = state.map.tiles

        def step(i):
            if i % 30:
                return
            for unit in state.units:
                origin = min(tiles[unit.tile_id].neighbors)
                animator.play(state, UnitMoved(unit, origin))
                target = next((u for n in sorted(tiles[unit.tile_id].neighbors)
                               for u in tiles[n].units if u.owner != unit.owner), None)
                if target is not None:
                    animator.play(state, UnitAttacked(unit, target, 10, 5, []))

        try:
            return self.measure(step)
        finally:
            animator.clear()

    def scenarios(self) -> dict:
        """Nom -> scénario, à jouer avec puis sans brouillard."""
        return {
            "immobile_zoom1": lambda: self.still(1),
            "immobile_zoom3": lambda: self.still(3),
            "immobile_zoom10": lambda: self.still(10),
            "pan_zoom1.5": lambda: self.pan(1.5),
            "pan_zoom3": lambda: self.pan(3),
            "pan_zoom10": lambda: self.pan(10),
            "zoom": self.zoom_sweep,
            "selection_zoom3": lambda: self.selection(3),
            "colon_zoom1": lambda: self.colon(1),
            "colon_zoom3": lambda: self.colon(3),
            "animations_zoom1": lambda: self.animations(1),
            "animations_zoom3": lambda: self.animations(3),
            "animations_zoom10": lambda: self.animations(10),
            "apres_action": lambda: self.after_action(3),
        }

    def set_fog(self, active: bool) -> None:
        self.state.use_fow = self.state.use_ti = active
        self.state.update_fow()
        self.renderer.clear_cache()


def run(
    seed: int, turns: int, only: str | None = None, profile: bool = False, map_size: str = "large",
) -> dict:
    """Joue tous les scénarios, ou seulement `only`, et retourne les mesures."""
    log = io.StringIO()  # le moteur commente chaque tour sur la sortie standard
    with contextlib.redirect_stdout(log):
        bench = Bench(seed, turns, map_size)
        state = bench.state
        result = {
            "seed": seed,
            "tour": state.turn,
            "unites": len(state.units),
            "villes": len(state.cities),
            "tuiles": len(state.map.tiles),
        }
        bench.look(1)
        bench.set_fog(True)
        bench.times["premiere_image"] = _milliseconds(bench.frame)
        result["ms"] = {name: round(value, 1) for name, value in bench.times.items()}
        result["images"] = {}
        peak = 0  # les caches grossissent pendant les déplacements : on retient le maximum
        for fog in (False, True):
            bench.set_fog(fog)
            for name, scenario in bench.scenarios().items():
                if only is None or name == only:
                    if profile:
                        profiler = cProfile.Profile()
                        measures = profiler.runcall(scenario)
                        stats = pstats.Stats(profiler, stream=sys.stderr)
                        stats.sort_stats("tottime").print_stats(18)
                    else:
                        measures = scenario()
                    result["images"][f"{name}{'_brouillard' if fog else ''}"] = measures
                    peak = max(peak, surface_bytes(bench.renderer, bench.ui))
        result["caches_mo"] = round(peak / 1e6, 1)
    return result


def main() -> None:
    if os.environ.get("PYTHONHASHSEED") != "0":  # sinon l'ordre des ensembles change la partie
        # Pas os.execve : sous Windows il rend la main aussitôt, et les mesures se perdent
        sys.exit(subprocess.run(
            [sys.executable, *sys.argv], env={**os.environ, "PYTHONHASHSEED": "0"}
        ).returncode)
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--turns", type=int, default=70)
    parser.add_argument("--map-size", choices=("medium", "large"), default="large")
    parser.add_argument("--json", type=Path, help="fichier où écrire aussi les mesures")
    parser.add_argument("--profile", metavar="SCENARIO", help="profile un seul scénario")
    args = parser.parse_args()

    result = run(args.seed, args.turns, args.profile, profile=args.profile is not None, map_size=args.map_size)
    if args.json:
        args.json.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("  ".join(f"{k}={v}" for k, v in result.items() if not isinstance(v, dict)))
    print("  ".join(f"{k}={v} ms" for k, v in result["ms"].items()))
    for name, times in result["images"].items():
        print(f"{name:32}" + "  ".join(f"{k} {v:7.2f}" for k, v in times.items()))


if __name__ == "__main__":
    main()
