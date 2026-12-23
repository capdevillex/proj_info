"""Scénarios des effets d'événements, avec le vrai pygame.

Lancés par test_event_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/event_scenarios.py [nom_du_scenario]
"""
import json
import random
import sys
import traceback

# Prépare aussi l'environnement, dont un dossier temporaire de sauvegardes
from ui_scenarios import _CONFIG, Game

import pygame

from core.persistence import load_game, save_game
from core.systems.events import (
    DANGER, FAMINE, FIRE, GOLDEN_AGE, REVOLT, STORM, UNREST, ActiveEvent, Events, GameEvent,
)
from world.biome import Biome
from world.city import City
from world.kingdom import Kingdom
from world.unit import UnitType

_TILE_SIZE = 2


def _game():
    """Une ville du joueur, vue de près, et les sons que ses effets demandent."""
    game = Game()
    game.city = game.found_player_city()
    soldier = game.engine.spawn_unit(UnitType.SOLDIER, game.city.center_tile_id, 0)
    soldier.has_moved = True  # sans le sursaut d'attente, qui changerait d'une image à l'autre
    game.city.expend_territory(game.state)
    x, y = game.state.map.tiles[game.city.center_tile_id].center
    game.camera.center_on(x * _TILE_SIZE, y * _TILE_SIZE, *game.screen.get_size(), 4)
    game.sounds = []
    game.renderer.events.on_sound = lambda name, gain=1.0: game.sounds.append(name)
    _frames(game, 6)  # le temps que l'agrandissement soigné se pose
    return game


def _frames(game, count, dt=0.0):
    for _ in range(count):
        game.renderer.render(game.screen, game.state, game.camera, _TILE_SIZE, None, dt)


def _picture(game, dt=0.0) -> bytes:
    _frames(game, 1, dt)
    return pygame.image.tobytes(game.screen, "RGB")


def _trigger(game, kind, kingdom_id=0):
    """Déclenche un événement comme à la fin d'un round, avec un tirage à part."""
    game.state.active_events = [
        a for a in game.state.active_events if a.kingdom_id != kingdom_id
    ]
    events = Events(random.Random(1))
    if kind == FIRE:
        _plant(game)
    event = events.trigger(game.state, kind, kingdom_id)
    assert event is not None, kind
    game.renderer.clear_cache()
    game.renderer.events.announce(game.state, [event])
    return event


def _plant(game):
    """Une forêt dans le territoire, pour qu'un incendie y prenne."""
    tile_id = next(t for t in sorted(game.city.tile_ids) if t != game.city.center_tile_id
                   and not game.state.map.tiles[t].is_water())
    game.state.change_tile(tile_id, Biome.FOREST, game.state.map.tiles[tile_id].resource)


def marks_without_animations():
    """Animations coupées : une marque fixe, tant que dure l'événement."""
    game = _game()
    game.renderer.animator.set_enabled(False)
    calm = _picture(game)
    for kind in (GOLDEN_AGE, FAMINE, REVOLT, UNREST):
        game.state.active_events = [ActiveEvent(kind, 0, 3, game.city.id)]
        marked = _picture(game, 0.1)
        assert marked != calm, kind
        assert _picture(game, 0.7) == marked, f"{kind} : la marque doit être fixe"
        game.state.active_events = []
        assert _picture(game) == calm, kind


def hidden_events_show_nothing():
    """Ni l'image ni le son ne trahissent ce que le joueur ne doit pas savoir."""
    game = _game()
    state = game.state
    state.add_kingdom(Kingdom(5, "Voisins", (200, 40, 40), is_ai=True))
    state.use_fow = state.use_ti = True
    state.update_fow()
    hidden = next(
        t for t, tile in sorted(state.map.tiles.items())
        if not tile.is_water() and not state.visibility >> t & 1 and not tile.has_units()
    )
    state.add_city(City("Lointaine", 5, hidden, state))
    state.update_fow()
    game.renderer.clear_cache()
    game.renderer.clear_cache()
    for animate in (True, False):
        game.renderer.animator.set_enabled(animate)
        before = _picture(game)
        lost = state.get_cities_by_owner(5)[0]
        for kind in (GOLDEN_AGE, FAMINE, REVOLT, UNREST):
            city_id = lost.id if kind in (REVOLT, UNREST) else None
            state.active_events = [ActiveEvent(kind, 5, 3, city_id)]
            assert _picture(game, 0.5) == before, kind
        state.active_events = []
        for kind in (STORM, FIRE, REVOLT, GOLDEN_AGE):
            tile = hidden if kind != GOLDEN_AGE else None
            game.renderer.events.announce(state, [GameEvent(kind, "", "", 5, DANGER, tile)])
            assert _picture(game, 0.5) == before, kind
    assert not game.sounds


def effects_leave_the_game_alone():
    """Dessiner les effets ne change ni la partie ni les tirages."""
    game = _game()
    path = f"{_CONFIG.name}/effets.json"
    events = []
    for kind in (GOLDEN_AGE, FAMINE, REVOLT, UNREST, STORM, FIRE):
        events.append(_trigger(game, kind))
        _frames(game, 1)

    def snapshot():
        save_game(game.state, path)
        with open(path, encoding="utf-8") as file:
            data = json.load(file)
        data.pop("label", None)
        data.pop("saved_at", None)
        return data

    before, dice = snapshot(), random.getstate()
    for animate in (True, False):
        game.renderer.animator.set_enabled(animate)
        for event in events:
            game.renderer.events.announce(game.state, [event])
            _frames(game, 12, 0.3)
    assert random.getstate() == dice
    assert snapshot() == before


def marks_come_back_after_loading():
    """Une partie chargée retrouve les marques des événements en cours."""
    game = _game()
    game.renderer.animator.set_enabled(False)
    calm = _picture(game)
    game.state.active_events = [ActiveEvent(FAMINE, 0, 3)]
    marked = _picture(game)
    path = f"{_CONFIG.name}/famine.json"
    save_game(game.state, path)
    game.state.active_events = []
    game.renderer.events.clear()
    assert _picture(game) == calm
    game.state.active_events = load_game(path).active_events
    assert _picture(game) == marked


def _plays_then_ends(game, kind, sounds, seconds):
    """Le moment fort se voit, fait son bruit, puis la carte redevient comme avant."""
    _trigger(game, kind)
    game.renderer.events.clear()
    calm = _picture(game)  # sans le moment fort, mais avec sa marque durable
    _trigger(game, kind)
    del game.sounds[:]
    assert _picture(game, 0.6) != calm, kind
    assert game.sounds == sounds, game.sounds
    _frames(game, int(seconds / 0.25) + 1, 0.25)
    assert not game.renderer.events.scenes, kind
    assert game.sounds == sounds, game.sounds


def storm_passes():
    """La tempête s'abat, tonne une fois, puis s'en va sans laisser de trace."""
    game = _game()
    _plays_then_ends(game, STORM, ["boom"], 3)
    _trigger(game, STORM)
    game.renderer.events.clear()
    calm = _picture(game)
    game.renderer.events.announce(game.state, [GameEvent(
        STORM, "", "", 0, DANGER, game.city.center_tile_id)])
    _frames(game, 16, 0.25)
    assert _picture(game) == calm


def forest_burns():
    """La forêt se montre encore le temps de flamber ; l'image de la carte reste intacte."""
    game = _game()
    event = _trigger(game, FIRE)
    _frames(game, 1)
    world = game.renderer.world
    plain = pygame.image.tobytes(world.surface, "RGB")
    terrain = pygame.image.tobytes(world._terrain.surface, "RGB")
    del game.sounds[:]
    game.renderer.events.announce(game.state, [event])
    burning = _picture(game, 0.6)
    assert game.sounds == ["crash"]
    _frames(game, 12, 0.25)
    assert not game.renderer.events.scenes and _picture(game) != burning
    assert pygame.image.tobytes(world.surface, "RGB") == plain
    assert pygame.image.tobytes(world._terrain.surface, "RGB") == terrain
    assert game.state.map.tiles[event.tile_id].biome == Biome.PLAIN


def revolt_stays_until_appeased():
    """Fourche puis pancartes tant que dure le trouble, drapeau blanc quand on paie."""
    game = _game()
    game.renderer.animator.on_sound = None
    state = game.state
    state.player_resources[0]["gold"] = 1000
    calm = _picture(game)
    for kind, sounds in ((UNREST, []), (REVOLT, ["rattle"])):
        state.active_events = []
        state.get_city_by_id(game.city.id).population = 3
        del game.sounds[:]
        _trigger(game, kind)
        _frames(game, 16, 0.25)  # le moment fort passé, la marque reste
        assert not game.renderer.events.scenes and game.sounds == sounds
        marked = _picture(game)
        assert marked != calm and _picture(game, 0.9) != marked, f"{kind} : la marque s'anime"
        game.ui._appease(game.city)
        assert not state.active_events
        assert [s.phase for s in game.renderer.events.scenes] == ["outro"]
        _frames(game, 10, 0.25)
        assert not game.renderer.events.scenes and not game.renderer.events._frame


def _lasts_then_ends(game, kind, sounds):
    """Un moment fort, une marque sur les villes tant que dure l'événement, puis une petite fin."""
    calm = _picture(game)
    _trigger(game, kind)
    _frames(game, 16, 0.25)
    assert not game.renderer.events.scenes and game.sounds == sounds
    assert _picture(game) != calm, f"{kind} : la marque reste"
    for active in game.state.active_events:
        active.turns_left = 1
    events = Events._expire(game.state)
    game.renderer.clear_cache()
    game.renderer.events.announce(game.state, events)
    assert [s.phase for s in game.renderer.events.scenes] == ["outro"]
    assert _picture(game, 0.5) != calm
    _frames(game, 10, 0.25)
    assert not game.renderer.events.scenes and not game.renderer.events._frame


def famine_dulls_the_city():
    """Les terres se ternissent tant que dure la famine."""
    game = _game()
    _lasts_then_ends(game, FAMINE, [])


def golden_age_crowns_the_city():
    """Confettis et pièces, puis la couronne reste jusqu'à la fin de l'âge d'or."""
    game = _game()
    _lasts_then_ends(game, GOLDEN_AGE, ["coins"])


def offscreen_effects_wait_to_be_seen():
    """Hors de l'écran, un moment fort attend qu'on y regarde ; la caméra ne bouge pas."""
    game = _game()
    x, y = game.state.map.tiles[game.city.center_tile_id].center
    game.camera.center_on(x * _TILE_SIZE, y * _TILE_SIZE, *game.screen.get_size(), 12)
    here = game.camera.x, game.camera.y
    game.camera.x += 150
    away = game.camera.x, game.camera.y
    del game.sounds[:]
    _trigger(game, STORM)
    _frames(game, 40, 0.25)
    assert (game.camera.x, game.camera.y) == away and not game.sounds
    assert [scene.age for scene in game.renderer.events.scenes] == [0]
    game.camera.x, game.camera.y = here
    _frames(game, 2, 0.25)
    assert game.sounds == ["boom"]


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        marks_without_animations,
        hidden_events_show_nothing,
        effects_leave_the_game_alone,
        marks_come_back_after_loading,
        storm_passes,
        forest_burns,
        revolt_stays_until_appeased,
        famine_dulls_the_city,
        golden_age_crowns_the_city,
        offscreen_effects_wait_to_be_seen,
    )
}

if __name__ == "__main__":
    failed = False
    for name in sys.argv[1:] or SCENARIOS:
        try:
            SCENARIOS[name]()
        except Exception:
            failed = True
            print("ÉCHEC", name)
            traceback.print_exc(file=sys.stdout)
        else:
            print("OK", name)
    sys.exit(failed)
