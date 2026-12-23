"""Scénarios d'interface de la gestion du royaume : file de recherches.

Lancés par test_realm_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/realm_scenarios.py [nom_du_scenario]
"""
import sys
import traceback
from contextlib import contextmanager

# Prépare aussi l'environnement
from ui_scenarios import SCREEN_SIZE, Game, _card_center, _key, _mouse_event, _play

import pygame

from config import GameConfig as gc
from core.systems.research import Research
from ui import main
from ui.research_panel import CardAction
from ui.scale import SCALES, logical_size
from world.selector import UnitSelector
from world.technology import TECH_TREE
from world.unit import UnitType

WINDOWS = sorted({logical_size(window, scale) for scale in SCALES
                  for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})


@contextmanager
def _shift():
    """La touche Maj reste enfoncée."""
    original = pygame.key.get_mods
    pygame.key.get_mods = lambda: pygame.KMOD_LSHIFT
    try:
        yield
    finally:
        pygame.key.get_mods = original


def _press(game, tech_id, action):
    """Clique un bouton de la carte d'une technologie."""
    kingdom = game.state.get_kingdom(game.state.current_player)
    game.click(game.ui.research_panel.action_rect(kingdom, tech_id, action).center)


def research_queue_with_the_mouse():
    """Verrouillée, Maj + clic, boutons des cartes : la file suit, et la carte ne reçoit rien."""
    game = Game()
    kingdom, panel = game.state.kingdoms[0], game.ui.research_panel
    game.ui.toggle_research_panel()
    game.click(_card_center(game, "monnaie"))
    assert Research.plan(kingdom) == ["outillage", "monnaie"]
    with _shift():
        game.click(_card_center(game, "forge"))
    _press(game, "agriculture", CardAction.ADD)
    assert Research.plan(kingdom) == ["outillage", "monnaie", "forge", "agriculture"]
    _press(game, "agriculture", CardAction.EARLIER)
    _press(game, "monnaie", CardAction.EARLIER)  # refusé : Outillage d'abord
    _press(game, "monnaie", CardAction.LATER)
    assert Research.plan(kingdom) == ["outillage", "agriculture", "monnaie", "forge"]
    game.click(_card_center(game, "forge"))  # clic simple : tout de suite
    assert Research.plan(kingdom) == ["forge", "outillage", "agriculture", "monnaie"]
    _press(game, "outillage", CardAction.REMOVE)
    assert Research.plan(kingdom) == ["forge", "agriculture"]
    game.click(_card_center(game, "agriculture"))
    assert Research.plan(kingdom) == ["agriculture", "forge"]
    assert panel.visible and panel.action_rect(kingdom, "forge", CardAction.ADD) is None


def research_queue_goes_on_alone():
    """La suivante part seule, elle est annoncée, et finir le tour n'avertit que file vide."""
    game = Game()
    game.found_player_city()
    kingdom, selector = game.state.kingdoms[0], UnitSelector()
    game.engine.queue_research(0, "armures")
    kingdom.research_progress = 24
    main._end_turn(game.ui, selector)
    assert kingdom.current_research == "armures" and kingdom.research_progress == 1
    [(text, _)] = game.ui.notifications.messages
    assert "Forge" in text and "Recherche suivante : Armures" in text
    main._end_turn(game.ui, selector)
    assert game.state.turn == 2  # aucune confirmation demandée
    game.engine.unqueue_research(0, "armures")
    main._end_turn(game.ui, selector)
    assert game.state.turn == 2 and "aucune recherche" in game.ui._end_turn_warning.lower()


def research_queue_fits_every_window():
    """Numéros, durées et boutons tiennent dans les cartes, file pleine et longue."""
    game = Game()
    game.found_player_city()
    kingdom, panel = game.state.kingdoms[0], game.ui.research_panel
    for tech_id in TECH_TREE:
        game.engine.queue_research(0, tech_id)
    game.ui.toggle_research_panel()
    for size in WINDOWS:
        screen = pygame.Surface(size)
        game.ui.update_positions(*size)
        for tech_id in TECH_TREE:
            card = panel.card_rect(tech_id)
            boxes = [panel.action_rect(kingdom, tech_id, action)
                     for action in (CardAction.EARLIER, CardAction.LATER, CardAction.REMOVE)]
            assert all(card.contains(box) for box in boxes), (size, tech_id)
            assert all(box.collidelist(boxes[:i]) == -1 for i, box in enumerate(boxes))
        game.ui.draw(screen, UnitType.SOLDIER, _card_center(game, "equitation"))


def research_queue_through_the_real_loop():
    """T, un clic sur une technologie lointaine, puis Espace : la file est en place."""
    game = Game()
    holder = []

    def frames():
        ui = holder[0]
        yield _key(pygame.K_t)
        yield []
        panel = ui.research_panel
        yield _mouse_event(ui, 1, panel.card_rect("tactique").center)
        yield _key(pygame.K_ESCAPE)
        yield []

    _play([game], frames(), lambda ui: holder or holder.append(ui))
    kingdom = game.state.kingdoms[0]
    assert Research.plan(kingdom) == ["forge", "armures", "ecriture", "tactique"]
    assert not holder[0].research_panel.visible


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        research_queue_with_the_mouse,
        research_queue_goes_on_alone,
        research_queue_fits_every_window,
        research_queue_through_the_real_loop,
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
