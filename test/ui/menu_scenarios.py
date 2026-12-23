"""Scénarios d'interface du menu contextuel, joués par la vraie boucle de jeu.

Lancés par test_menu_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/menu_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import Game, _key, _mouse_event, _play

import pygame

from ui import main
from ui.sound_panel import SoundPanel


def the_menu_is_above_every_widget_and_clicked_first():
    """En bas à droite, le menu couvre le son, « Menu » et « Fin du tour » : il passe devant."""
    game = Game()
    city = game.found_player_city()
    tile = game.state.map.tiles[city.center_tile_id]
    panels, managers, seen = [], [], []

    class Spy(SoundPanel):
        def __init__(self, *args):
            super().__init__(*args)
            panels.append(self)

    def open_menu():
        ui = managers[0]
        ui.open_construction_menu(tile)
        ui._context_menu_anchor_world = (10 ** 6, 10 ** 6)  # ramené dans le coin bas droit
        yield []
        yield []

    def covered():
        ui, sound = managers[0], panels[0]
        widgets = {"son": sound.icon, "menu": ui.quit_button.rect, "tour": ui.next_turn_button.rect}
        if sound.visible:
            widgets = {"réglage": sound.rect}
        menu = ui.menu_rect()
        return {name: menu.clip(rect) for name, rect in widgets.items() if menu.colliderect(rect)}

    def frames():
        yield _key(pygame.K_PERIOD)
        ui = managers[0]
        yield from open_menu()
        overlaps = covered()
        assert set(overlaps) >= {"son", "tour"}, (overlaps, ui.menu_rect(), panels[0].icon)

        # Redessiner le menu par-dessus l'image ne change rien : rien n'est passé devant lui
        screen = pygame.display.get_surface()
        again = screen.copy()
        ui.draw_menu(again, (-1, -1))
        for name, area in overlaps.items():
            inside = area.inflate(-2, -2)
            assert all(screen.get_at((x, y)) == again.get_at((x, y))
                       for x in range(inside.left, inside.right)
                       for y in range(inside.top, inside.bottom)), name

        for name, area in overlaps.items():
            yield from open_menu()
            up = _mouse_event(ui, 1, area.center)[0]
            yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=up.pos), up]
            yield []
            seen.append((name, panels[0].visible, game.state.turn))
            ui.close_panel()

        # Le réglage du son ouvert passe lui aussi dessous, et Échap ferme d'abord le menu
        yield _key(pygame.K_F2)
        yield from open_menu()
        area = covered()["réglage"]
        up = _mouse_event(ui, 1, area.center)[0]
        volumes = panels[0].audio.music, panels[0].audio.sounds, panels[0].audio.muted
        yield [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=up.pos), up]
        yield []
        assert panels[0].visible
        assert volumes == (panels[0].audio.music, panels[0].audio.sounds, panels[0].audio.muted)
        yield from open_menu()
        yield _key(pygame.K_ESCAPE)
        yield []
        assert ui.menu_rect() is None and panels[0].visible

    original = main.SoundPanel
    main.SoundPanel = Spy
    try:
        _play([game], frames(), lambda ui: managers or managers.append(ui))
    finally:
        main.SoundPanel = original
    assert seen and all(entry[1:] == (False, 0) for entry in seen), seen


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        the_menu_is_above_every_widget_and_clicked_first,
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
