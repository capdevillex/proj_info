"""
Revoir les effets des événements dans le vrai jeu, sans attendre que le hasard s'en mêle.

    python tools/demo_events.py

La partie s'ouvre sur une ville déjà fondée. Touches :
    1 âge d'or        4 révolte
    2 famine          5 tempête
    3 révolte à venir 6 incendie de forêt
    0 fin de l'événement en cours (une révolte à venir éclate)
La carte, le zoom, F6 (animations) et le menu restent ceux du jeu. Les sauvegardes de la
démonstration vont dans un dossier temporaire, jamais dans les vôtres.
"""

import os
import random
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)  # images et données sont lues par chemins relatifs
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pygame

from core.systems.events import (
    FAMINE, FIRE, GOLDEN_AGE, REVOLT, STORM, UNREST, Events,
)
from ui import main
from world.biome import Biome
from world.unit import UnitType

KEYS = {
    pygame.K_1: GOLDEN_AGE, pygame.K_2: FAMINE, pygame.K_3: UNREST,
    pygame.K_4: REVOLT, pygame.K_5: STORM, pygame.K_6: FIRE,
}
_ZOOM = 4


def prepare(ui) -> None:
    """Fonde la ville de départ, l'étend, y place des troupes et la montre de près."""
    engine, state = ui.game_engine, ui.game_engine.state
    player = state.current_player
    if not state.get_cities_by_owner(player):
        colon = next(u for u in state.units if u.owner == player)
        engine.found_city(colon)
    city = state.get_cities_by_owner(player)[0]
    for _ in range(2):
        city.expend_territory(state)
    city.population = max(city.population, 5)
    engine.spawn_unit(UnitType.SOLDIER, city.center_tile_id, player)
    state.player_resources[player]["gold"] += 500  # de quoi apaiser les révoltes
    state.update_fow()
    ui.renderer.clear_cache()
    ui.mark_dirty()
    ui._center_on_tile(city.center_tile_id, _ZOOM)


def _plant(state, city) -> None:
    """Une forêt dans le territoire, si l'incendie n'a rien à brûler."""
    tiles = [state.map.tiles[t] for t in sorted(city.tile_ids) if t != city.center_tile_id]
    if not any(t.biome == Biome.FOREST for t in tiles):
        tile = next((t for t in tiles if not t.is_water()), None)
        if tile is not None:
            state.change_tile(tile.id, Biome.FOREST, tile.resource)


def play(ui, key: int, rng) -> None:
    """Déclenche (ou termine) un événement et l'annonce comme à la fin d'un round."""
    engine, state = ui.game_engine, ui.game_engine.state
    player = state.current_player
    cities = state.get_cities_by_owner(player)
    if not cities:
        return
    if key == pygame.K_0:
        for active in state.active_events:
            active.turns_left = 1
        engine.last_events = Events._expire(state)
    else:
        kind = KEYS[key]
        state.active_events = [a for a in state.active_events if a.kingdom_id != player]
        if kind == FIRE:
            _plant(state, cities[0])
            ui.renderer.clear_cache()
        for city in cities:
            city.population = max(city.population, 3)  # que les révoltes aient de quoi prendre
        event = Events(rng).trigger(state, kind, player)
        engine.last_events = [event] if event else []
    ui.notifications.clear()
    ui.notify_events()
    ui.renderer.clear_cache()
    ui.mark_dirty()


def run() -> None:
    saves = tempfile.TemporaryDirectory()
    main.SAVES = Path(saves.name)
    rng = random.Random()  # à part : la partie garde ses tirages
    managers = []
    real_events = pygame.event.get
    started = False

    class Manager(main.UIManager):
        def __init__(self, *args):
            super().__init__(*args)
            managers.append(self)

    def events():
        nonlocal started
        pending = real_events()
        if not managers:
            if not started:  # l'accueil est passé d'emblée
                started = True
                pending.append(pygame.event.Event(
                    pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r", scancode=0))
            return pending
        ui = managers[0]
        if started:
            started = None
            prepare(ui)
            ui.notifications.push("Démonstration : 1 à 6 pour les événements, 0 pour finir", "info")
        kept = []
        for event in pending:
            if event.type == pygame.KEYDOWN and (event.key in KEYS or event.key == pygame.K_0):
                play(ui, event.key, rng)
            else:
                kept.append(event)
        return kept

    main.UIManager, pygame.event.get = Manager, events
    try:
        main.main()
    finally:
        saves.cleanup()


if __name__ == "__main__":
    run()
