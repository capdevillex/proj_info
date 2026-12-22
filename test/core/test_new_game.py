"""Tests des réglages d'une nouvelle partie et des identités des royaumes."""
from itertools import combinations

from ai_helpers import make_grid_map, make_state
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.game_state import GameState
from core.new_game import LIMITS, MAX_RANDOM_SEED, GameSettings, add_kingdoms

# Écart CIELAB en dessous duquel deux couleurs de royaume se confondent sur la carte
MIN_COLOR_DISTANCE = 30


def _lab(color):
    """Convertit une couleur sRGB (0 à 255) en CIELAB."""
    linear = [
        ((c / 255 + 0.055) / 1.055) ** 2.4 if c > 10 else c / 255 / 12.92 for c in color
    ]
    matrix = ((0.4124, 0.3576, 0.1805), (0.2126, 0.7152, 0.0722), (0.0193, 0.1192, 0.9505))
    white = (0.9505, 1.0, 1.089)
    x, y, z = (
        (t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116)
        for t in (sum(m * v for m, v in zip(row, linear)) / w for row, w in zip(matrix, white))
    )
    return 116 * y - 16, 500 * (x - y), 200 * (y - z)


def test_every_kingdom_color_is_distinct():
    colors = {name: color for name, color, *_ in gc.HUMAN_KINGDOMS + gc.AI_KINGDOMS}
    colors |= dict(gc.CITY_STATE_IDENTITIES)
    assert len(colors) == sum(high for _, high in LIMITS.values())
    for a, b in combinations(colors, 2):
        distance = sum((p - q) ** 2 for p, q in zip(_lab(colors[a]), _lab(colors[b]))) ** 0.5
        assert distance >= MIN_COLOR_DISTANCE, (a, b)


def test_default_settings_are_the_usual_game():
    state = make_state(make_grid_map(3, 3))
    add_kingdoms(state, GameSettings())
    assert [(k.kingdom_id, k.name, k.is_ai) for k in state.kingdoms] == [
        (0, "Joueur 1", False), (1, "Barbares", True), (2, "Marchands", True)
    ]
    assert GameSettings().city_states == 3


def test_humans_come_first_in_the_turn_order():
    state = make_state(make_grid_map(3, 3))
    add_kingdoms(state, GameSettings(humans=3, ai_kingdoms=1))
    assert state.turn_order == [0, 1, 2, 3]
    assert state.human_ids == [0, 1, 2]
    assert state.get_kingdom(3).name == "Barbares"


def test_seed():
    assert GameSettings(seed=0).draw_seed() == 0
    assert 0 <= GameSettings().draw_seed() <= MAX_RANDOM_SEED


def test_settings_of_a_loaded_game():
    state = make_state(make_grid_map(3, 3))
    settings = GameSettings(humans=2, ai_kingdoms=3, city_states=0)
    add_kingdoms(state, settings)
    assert GameSettings.from_state(state) == settings


def test_the_largest_game_fits_on_the_map():
    """Tous les royaumes reçoivent un départ distant des autres, sur une carte de taille réelle."""
    state = GameState(gc.WIDTH, gc.HEIGHT, 555, tile_area=gc.TILE_AVG_AREA, log=False)
    settings = GameSettings(**{name: high for name, (_, high) in LIMITS.items()})
    add_kingdoms(state, settings)
    engine = GameEngine(state)
    engine.setup_start_units()
    great = [k.kingdom_id for k in state.kingdoms]
    assert [u.owner for u in state.units] == great
    starts = [u.tile_id for u in state.units]
    assert min(state.map.dist(a, b) for a, b in combinations(starts, 2)) >= 8
    assert len(engine.setup_city_states(settings.city_states)) == settings.city_states
