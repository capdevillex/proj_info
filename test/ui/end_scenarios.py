"""Scénarios d'interface de la fin de partie, joués par la vraie boucle de jeu.

Lancés par test_end_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/end_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import Game, _key, _play

import pygame

from world.kingdom import Kingdom

_WAIT = 60  # images, plus que le délai pendant lequel l'écran qui apparaît ignore les entrées


def _about_to_win():
    """Partie que le prochain tour fait gagner au joueur : plus aucun rival debout."""
    game = Game()
    game.found_player_city()
    game.engine.queue_research(0, "armures")
    game.state.add_kingdom(Kingdom(1, "Barbares", (190, 70, 60), is_ai=True))
    game.state.settled_kingdoms.add(1)  # il a eu une ville, il n'en a plus
    return game


def _click(pos):
    return [pygame.event.Event(kind, button=1, pos=pos)
            for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)]


def inputs_already_on_their_way_do_not_close_the_end_screen():
    """Échap, Entrée ou un clic partis pendant le calcul du tour ne ferment pas l'écran."""
    for late in ([pygame.K_ESCAPE], [pygame.K_RETURN], None):
        game, seen = _about_to_win(), {}

        def frames():
            batch = _key(pygame.K_SPACE)
            if late:
                batch += _key(late[0])  # arrivée dans la même image que la fin du tour
            yield batch
            yield _key(pygame.K_ESCAPE) + _key(pygame.K_RETURN) + _click((640, 400))
            yield []
            seen["fin"] = game.engine.game_over_pending

        _play([game], frames())
        assert seen == {"fin": True}, (late, seen)


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        inputs_already_on_their_way_do_not_close_the_end_screen,
    )
}


if __name__ == "__main__":
    for name in sys.argv[1:] or SCENARIOS:
        try:
            SCENARIOS[name]()
        except Exception:
            traceback.print_exc()
            print(f"ÉCHEC {name}")
        else:
            print(f"OK {name}")
