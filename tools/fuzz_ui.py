"""
Explorateur de l'interface : la vraie boucle du jeu, sans écran, avec des gestes au hasard.

    python tools/fuzz_ui.py --seeds 0-99 --frames 1500 --jobs 5

Clics, glissers, survols, touches, saisie et redimensionnements sur des parties déjà avancées
(personnages, guerres, ports, ruines, révoltes, plusieurs joueurs, tutoriel). Le hasard vient de
la seed. Sauvegardes et réglages vont dans un dossier temporaire, jamais dans les vrais.
"""

import argparse
import contextlib
import io
import os
import random
import subprocess
import sys
import tempfile
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

SIZES = ((888, 500), (1024, 600), (1280, 720), (1366, 768), (1920, 1080), (900, 900), (1600, 520))
_SWALLOWED = ("Traceback", "Erreur pendant le tour", "Abonné aux actions en erreur")


def _setup_environment(folder: str) -> None:
    """Pas d'écran, pas de son, et rien d'écrit hors de `folder`. Avant d'importer pygame."""
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"
    os.environ["XDG_CONFIG_HOME"] = folder


def explore(seed: int, frames: int, folder: str) -> None:
    """Joue une session au hasard. À appeler une seule fois par processus (il modifie le jeu).

    Raises:
        Exception: ce qui a fait planter la boucle, ou une panne avalée en route.
    """
    _setup_environment(folder)
    import pygame

    from config import GameConfig as gc
    from core.map_size import MapSize
    from core.new_game import GameSettings
    from core.tutorial import chapters
    from ui import end_screen, main, scale
    from ui.button import Button
    from ui.camera import world_to_screen
    from ui.start_screen import TUTORIAL, StartScreen
    from ui.ui_utils import compute_tile_size

    import fuzz_engine

    rng = random.Random(f"interface/{seed}")
    main.SAVES = Path(folder) / "saves"
    end_screen.INPUT_DELAY = 0
    gc.EVENT_GRACE_TURNS, gc.EVENT_CHANCE = 0, 0.25
    GameSettings.draw_seed = lambda self: self.seed if self.seed is not None else rng.randint(0, 1000)

    pointer = [0, 0]
    held = set()  # touches maintenues (déplacement de la vue, Maj, Ctrl)
    managers, pauses, ends = [], [], []
    trail = []  # derniers gestes, pour le rapport
    starting = [0]  # images passées dans l'écran d'accueil
    output = io.StringIO()

    class Keys:
        def __getitem__(self, key):
            return key in held

    def modifiers():
        mods = 0
        if held & {pygame.K_LSHIFT, pygame.K_RSHIFT}:
            mods |= pygame.KMOD_SHIFT
        if held & {pygame.K_LCTRL, pygame.K_RCTRL}:
            mods |= pygame.KMOD_CTRL
        return mods

    class Clock:
        def tick(self, *_):
            return 50

    pygame.time.Clock = Clock
    pygame.key.get_pressed = Keys
    pygame.key.get_mods = modifiers
    pygame.mouse.get_pos = lambda: tuple(pointer)
    scale.Display.mouse = lambda self: tuple(pointer)
    # Une souris réelle ne dépasse pas la fenêtre
    pygame.mouse.get_focused = lambda: True

    def build_game(map_seed, settings):
        """Partie avancée : quelques tours d'actions au hasard avant de l'ouvrir."""
        game_rng = random.Random(f"partie/{seed}/{map_seed}")
        with contextlib.redirect_stdout(io.StringIO()):
            engine = fuzz_engine.new_game(game_rng, map_seed)
            state = engine.state
            for kingdom_id in state.human_ids:  # tous les joueurs ont une ville
                for unit in [u for u in state.units if u.owner == kingdom_id]:
                    engine.found_city(unit)
            for _ in range(game_rng.randint(0, 25)):
                player = state.current_player
                for _ in range(3):
                    fuzz_engine.enrich(engine, game_rng, player)
                for _ in range(game_rng.randint(5, 30)):
                    fuzz_engine.act(engine, game_rng, player, [])
                if engine.game_over_pending:
                    engine.continue_after_end()
                engine.end_turn()
            if game_rng.random() < 0.1:
                state.winner, state.victory_type = state.current_player, "domination"
                state.victory_turn, state.end_acknowledged = state.turn, False
        return state, engine

    main._setup_game = build_game

    class Start(StartScreen):
        def run(self, *args, **kwargs):
            starting[0] = 1
            try:
                if rng.random() < 0.5:  # le véritable accueil, gestes au hasard compris
                    return super().run(*args, **kwargs)
                if rng.random() < 0.3:
                    self.lesson = rng.choice(chapters.CHAPTERS).id, 0
                    return TUTORIAL
                self.lesson = "bases", 0
                return GameSettings(map_size=MapSize.MEDIUM)
            finally:
                starting[0] = 0

    main.StartScreen = Start

    def spy(cls, kept):
        class Spy(cls):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                kept.append(self)

        return Spy

    main.UIManager = spy(main.UIManager, managers)
    main.PauseMenu = spy(main.PauseMenu, pauses)
    main.EndScreen = spy(main.EndScreen, ends)

    # ---------- Où viser ----------

    def rects_of(obj, depth, seen, found):
        """Emprises et boutons rangés dans les objets de l'interface."""
        if id(obj) in seen or depth < 0:
            return
        seen.add(id(obj))
        if isinstance(obj, pygame.Rect):
            found.append(obj)
        elif isinstance(obj, Button):
            found.append(obj.rect)
        elif isinstance(obj, dict):
            for key, value in obj.items():
                rects_of(key, depth - 1, seen, found)
                rects_of(value, depth - 1, seen, found)
        elif isinstance(obj, (list, tuple)):
            for value in obj[:60]:
                rects_of(value, depth - 1, seen, found)
        elif type(obj).__module__.startswith("ui.") and hasattr(obj, "__dict__"):
            if getattr(obj, "visible", True) is not False:
                for value in vars(obj).values():
                    rects_of(value, depth - 1, seen, found)

    def tile_position(ui):
        state = ui.game_engine.state
        width, height = ui.screen_width, ui.screen_height
        size = compute_tile_size(width, height, state.map)
        camera = ui.camera
        interesting = [u.tile_id for u in state.units if u.owner == state.current_player]
        interesting += [c.center_tile_id for c in state.cities]
        roll = rng.random()
        if roll < 0.45 and interesting:
            tile_id = rng.choice(interesting)
        elif roll < 0.6 and ui.selected_unit is not None:
            tile_id = rng.choice(sorted(state.map.tiles[ui.selected_unit.tile_id].neighbors))
        else:
            tile_id = rng.choice(sorted(state.map.tiles))
        x, y = state.map.tiles[tile_id].center
        return world_to_screen(x * size, y * size, camera.x, camera.y, camera.zoom)

    def aim():
        size = pygame.display.get_surface().get_size()
        if managers and not starting[0]:
            ui = managers[-1]
            size = ui.screen_width, ui.screen_height
        roll = rng.random()
        if managers and roll < 0.75:
            found, seen = [], set()
            roots = [managers[-1], *pauses[-1:], *ends[-1:]]
            for root in roots:
                for value in vars(root).values():
                    rects_of(value, 3, seen, found)
            inside = [r for r in found if r.width > 0 and r.height > 0 and r.width < size[0] // 2]
            if inside and roll < 0.45:
                rect = rng.choice(inside)
                x, y = rng.randint(rect.left, rect.right - 1), rng.randint(rect.top, rect.bottom - 1)
            else:
                x, y = tile_position(managers[-1])
        else:
            x, y = rng.randrange(size[0]), rng.randrange(size[1])
        return (max(0, min(size[0] - 1, int(x))), max(0, min(size[1] - 1, int(y))))

    def window_position(pos):
        """Position dans la fenêtre d'un point de l'image du jeu, que Display reconvertit."""
        window = pygame.display.get_surface().get_size()
        if not managers or starting[0]:
            return pos
        ui = managers[-1]
        return (round(pos[0] * window[0] / max(1, ui.screen_width)),
                round(pos[1] * window[1] / max(1, ui.screen_height)))

    Event = pygame.event.Event
    keys = [getattr(pygame, f"K_{name}") for name in (
        "SPACE", "SPACE", "SPACE", "ESCAPE", "ESCAPE", "RETURN", "BACKSPACE", "DELETE", "TAB",
        "UP", "DOWN", "LEFT", "RIGHT", "PAGEUP", "PAGEDOWN", "HOME", "END",
        "t", "i", "p", "v", "o", "h", "j", "x", "g", "r", "b", "c", "n", "m", "e", "y", "l",
        "1", "2", "3", "4", "5", "6", "7",
        "F1", "F2", "F5", "F6", "F7", "F8", "F9",
    )]
    holdable = [pygame.K_z, pygame.K_q, pygame.K_s, pygame.K_d, pygame.K_LSHIFT, pygame.K_LCTRL]

    def button(kind, number, pos):
        return Event(kind, button=number, pos=window_position(pos))

    def motion(pos):
        pointer[:] = pos
        return Event(pygame.MOUSEMOTION, pos=window_position(pos), rel=(0, 0), buttons=(0, 0, 0))

    def gesture():
        """Une suite d'images, chacune avec ses événements."""
        roll = rng.random()
        # Refermer souvent : un panneau ouvert bloque la carte
        covered = managers and (pauses[-1].active or any(p.visible for p in managers[-1].big_panels()))
        if covered and rng.random() < 0.2:
            trail.append(("touche", "escape"))
            yield [Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode="", scancode=0)]
        elif roll < 0.34:  # clic gauche ou droit
            pos, number = aim(), 1 if rng.random() < 0.75 else 3
            trail.append(("clic", number, pos))
            yield [motion(pos)]
            yield [button(pygame.MOUSEBUTTONDOWN, number, pos)]
            yield [button(pygame.MOUSEBUTTONUP, number, pos)]
        elif roll < 0.62:  # touche
            key = rng.choice(keys)
            trail.append(("touche", pygame.key.name(key)))
            yield [Event(pygame.KEYDOWN, key=key, mod=modifiers(), unicode="", scancode=0)]
            yield [Event(pygame.KEYUP, key=key, mod=modifiers())]
        elif roll < 0.74:  # survol prolongé
            pos = aim()
            trail.append(("survol", pos))
            yield [motion(pos)]
            for _ in range(rng.randint(8, 25)):
                yield []
        elif roll < 0.82:  # glisser
            start, end = aim(), aim()
            trail.append(("glisser", start, end, sorted(held)))
            yield [motion(start), button(pygame.MOUSEBUTTONDOWN, 1, start)]
            for step in (0.3, 0.7, 1):
                pos = tuple(round(a + (b - a) * step) for a, b in zip(start, end))
                yield [motion(pos)]
                if rng.random() < 0.08:  # une touche en plein geste
                    yield [Event(pygame.KEYDOWN, key=rng.choice(keys), mod=0, unicode="", scancode=0)]
            if rng.random() < 0.05:
                yield [Event(pygame.WINDOWFOCUSLOST)]
            yield [button(pygame.MOUSEBUTTONUP, 1, end)]
        elif roll < 0.88:  # molette
            pos, notches = aim(), rng.choice((-3, -1, 1, 3))
            trail.append(("molette", notches, pos))
            yield [motion(pos), Event(pygame.MOUSEWHEEL, x=0, y=notches, flipped=False)]
        elif roll < 0.93:  # touche maintenue ou relâchée
            key = rng.choice(holdable)
            held.symmetric_difference_update({key})
            trail.append(("maintient", sorted(held)))
            if key in held:
                yield [Event(pygame.KEYDOWN, key=key, mod=modifiers(), unicode="", scancode=0)]
            for _ in range(rng.randint(1, 6)):
                yield []
        elif roll < 0.96:  # saisie
            text = rng.choice(("a", "é", " ", "Partie 1", "../..", "x" * 60, "🙂", "0"))
            trail.append(("saisie", text))
            yield [Event(pygame.TEXTINPUT, text=text)]
        elif roll < 0.985:  # fenêtre redimensionnée
            size = rng.choice(SIZES)
            trail.append(("fenêtre", size))
            pygame.display.set_mode(size, pygame.RESIZABLE)
            yield [Event(pygame.VIDEORESIZE, size=size, w=size[0], h=size[1])]
        else:
            for _ in range(rng.randint(5, 40)):
                yield []

    played = [0]

    def script():
        while played[0] < frames:
            yield from gesture()

    generator = script()

    def check():
        text = output.getvalue()
        if any(mark in text for mark in _SWALLOWED):
            raise AssertionError("panne avalée :\n" + text[-3000:])
        output.seek(0)
        output.truncate()

    def events(*_, **__):
        check()
        played[0] += 1
        if starting[0]:
            starting[0] += 1
            if starting[0] > 60:  # ne pas rester à l'accueil
                pygame.event.pump()
                starting[0] = 1
                return [Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r", scancode=0)]
        if played[0] % 25 == 0 and managers:
            problems = fuzz_engine.broken(managers[-1].game_engine)
            if problems:
                raise AssertionError(f"invariants : {problems[:5]}")
        try:
            return next(generator)
        except StopIteration:
            return [Event(pygame.QUIT)]

    pygame.event.get = events
    pygame.quit = lambda: None  # les polices en cache doivent survivre à une autre session
    pygame.event.clear = lambda *_, **__: None

    try:
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            while played[0] < frames:  # « Quitter » termine une session, on en ouvre une autre
                before = played[0]
                main.main()
                played[0] = max(played[0], before + 50)
            check()
    except BaseException as error:
        tail = "\n".join(map(str, trail[-15:]))
        where = traceback.format_exc()
        raise AssertionError(
            f"seed {seed}, image {played[0]} : {type(error).__name__}\n{where}\nDerniers gestes :\n{tail}"
        ) from None


def run_one(seed: int, frames: int, timeout: float = 600) -> str:
    """Explore une seed dans son propre processus ; rend le rapport de panne, vide si tout va bien."""
    command = [sys.executable, os.path.abspath(__file__), "--one", str(seed), "--frames", str(frames)]
    env = {**os.environ, "PYTHONUTF8": "1"}
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return f"seed {seed} : plus de {timeout:g} s, boucle bloquée ?"
    return "" if done.returncode == 0 else (done.stdout + done.stderr)[-6000:]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.strip().splitlines()[0])
    parser.add_argument("--seeds", default="0-9", help="« 7 » ou « 0-99 »")
    parser.add_argument("--frames", type=int, default=1500, help="images par session")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--one", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.one is not None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            try:
                explore(args.one, args.frames, folder)
            except AssertionError as failure:
                print(failure)
                sys.exit(1)
        return

    first, _, last = args.seeds.partition("-")
    seeds = range(int(first), int(last or first) + 1)
    failures = 0
    with ThreadPoolExecutor(args.jobs) as pool:
        for seed, report in zip(seeds, pool.map(lambda s: run_one(s, args.frames), seeds)):
            failures += bool(report)
            print(f"ÉCHEC {report}\n" if report else f"ok {seed}", flush=True)
    print(f"{len(seeds)} sessions de {args.frames} images, {failures} en échec")
    sys.exit(failures > 0)


if __name__ == "__main__":
    if sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    main()
