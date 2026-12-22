"""Tests de l'intégration de la recherche dans GameEngine."""
from core.game_engine import GameEngine
from core.game_state import GameState
from world.city import City


def test_research_through_the_engine():
    state = GameState(60, 40, 7, tile_area=35, log=False)
    engine = GameEngine(state)
    tile = next(t for t in state.map.tiles.values() if not t.is_water())
    state.add_city(City("X", 0, tile.id, state))

    assert not engine.start_research(0, "monnaie")  # prérequis manquant
    assert not engine.start_research(42, "agriculture")  # royaume inconnu
    assert engine.start_research(0, "agriculture")

    for _ in range(20):
        engine.end_turn()
        if engine.last_completed_research:
            break
    assert engine.last_completed_research == [(0, "agriculture")]
    assert state.kingdoms[0].researched == {"agriculture"}

    engine.end_turn()
    assert engine.last_completed_research == []
