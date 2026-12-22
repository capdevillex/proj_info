"""Tests de la sauvegarde d'une partie à plusieurs humains, au milieu d'un round."""
from core.game_engine import GameEngine
from core.game_state import GameState
from core.new_game import GameSettings, add_kingdoms
from core.persistence import load_game, save_game
from test_persistence import edit_save


def _game():
    """Partie à deux humains et une IA sans contrôleur, sur une vraie petite carte."""
    state = GameState(60, 40, 7, tile_area=35, log=False)
    add_kingdoms(state, GameSettings(humans=2, ai_kingdoms=1))
    engine = GameEngine(state)
    engine.setup_start_units()
    state.use_ti = state.use_fow = True
    engine.end_turn()
    engine.end_turn()
    return engine


def test_saved_during_the_second_human_turn(tmp_path):
    path = str(tmp_path / "partie.json")
    engine = _game()
    engine.end_turn()
    saved = save_game(engine.state, path)

    loaded = load_game(path)
    assert save_game(loaded, path) == saved
    assert (loaded.current_player, loaded.active_kingdom_id, loaded.turn) == (1, 1, 1)
    assert loaded.human_ids == [0, 1]
    assert loaded.discovered == engine.state.discovered

    resumed = GameEngine(loaded)
    resumed.end_turn()  # clôt le round, sans refaire jouer le premier
    assert (loaded.current_player, loaded.turn) == (0, 2)
    engine.end_turn()
    assert loaded.discovered == engine.state.discovered
    assert loaded.visibility == engine.state.visibility


def test_save_from_before_the_hotseat_is_a_single_player_game(tmp_path):
    path = str(tmp_path / "partie.json")
    state = GameState(60, 40, 7, tile_area=35, log=False)
    add_kingdoms(state, GameSettings(ai_kingdoms=2))
    GameEngine(state).setup_start_units()
    save_game(state, path)
    edit_save(path, lambda data: data.pop("kingdom_discovered"))

    engine = GameEngine(load_game(path))
    engine.end_turn()
    assert engine.state.human_ids == [0]
    assert (engine.state.current_player, engine.state.turn) == (0, 1)
    assert engine.state.discovered
