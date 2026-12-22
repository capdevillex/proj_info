"""Scénarios de l'aide et du tutoriel, joués avec le vrai pygame dans la vraie boucle de jeu.

Lancés par test_guide_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/guide_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

from ui_scenarios import Game, _key, _mouse_event, _play  # prépare aussi l'environnement

import pygame

from config import GameConfig as gc
from ui.fonts import text_width
from ui.help_content import Table, help_pages
from ui.help_panel import HelpPanel
from ui.scale import logical_size

# Plus petite fenêtre, écran courant, puis 4K agrandi trois fois
SIZES = ((888, 500), (1280, 720), (1920, 1080), logical_size((3840, 2160), 3))


def help_fits_every_window():
    """Chaque page tient dans le panneau à toutes les tailles, et les onglets ne se touchent pas."""
    game = Game()
    game.found_player_city()
    for size in SIZES:
        panel = HelpPanel()
        panel.set_bounds((gc.SIDEBAR_WIDTH, 0, size[0], size[1] - gc.STATUS_H))
        panel.toggle(game.state)
        inside = panel.rect.inflate(-4, -4)
        tabs = [panel.tab_rect(i) for i in range(len(panel.pages))]
        assert all(inside.contains(tab) for tab in tabs), size
        assert all(tab.collidelist(tabs[:i]) == -1 for i, tab in enumerate(tabs))
        surface = pygame.Surface(panel.rect.size)
        for page in panel.pages:
            area = panel.content_rect()
            bottom = panel.draw_page(surface, page, area)
            assert bottom <= area.bottom + 2, (size, page.title, bottom - area.bottom)
            for table in (block for block in page.blocks if isinstance(block, Table)):
                for row in table.rows:
                    for text, share in zip(row, table.widths):
                        room = int(share * (area.width - 6)) - 6
                        assert text_width(text) <= room, (size, page.title, text)


def help_opens_from_the_keyboard_and_the_button():
    """H ou « ? » ouvrent l'aide à la place des autres panneaux ; rien ne la traverse."""
    managers, seen = [], []

    def ui():
        return managers[0]

    def frames():
        yield []
        yield _key(pygame.K_i)
        yield _key(pygame.K_h)
        seen.append((ui().help_panel.visible, ui().inventory_panel.visible))
        yield _mouse_event(ui(), 1, ui().help_panel.tab_rect(3).center)
        yield _mouse_event(ui(), 3, ui().help_panel.rect.center)
        seen.append((ui().help_panel.page, ui()._context_menu_visible))
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=-1)]
        yield []
        seen.append((ui().help_panel.page, ui().camera.zoom))
        yield _key(pygame.K_ESCAPE)
        yield []
        seen.append(ui().help_panel.visible)
        yield _mouse_event(ui(), 1, ui().help_button.rect.center)
        yield []
        seen.append(ui().help_panel.visible)
        yield _key(pygame.K_t)
        yield []
        seen.append((ui().help_panel.visible, ui().research_panel.visible))
        yield _key(pygame.K_h)
        # Cliquer à côté du panneau le ferme
        yield _mouse_event(ui(), 1, (ui().help_panel.rect.x - 3, ui().help_panel.rect.centery))
        yield []
        seen.append(ui().help_panel.visible)

    _play([Game()], frames(), lambda manager: managers or managers.append(manager))
    assert seen == [(True, False), (3, False), (4, 1.0), False, True, (False, True), False], seen


def help_figures_follow_the_configuration():
    """Un chiffre rééquilibré dans config.py change aussitôt dans l'aide."""
    game = Game()
    before = str(help_pages(game.state))
    original = gc.CITY_STORAGE, gc.GIFT_GOLD
    gc.CITY_STORAGE, gc.GIFT_GOLD = 4321, 8765
    try:
        after = str(help_pages(game.state))
    finally:
        gc.CITY_STORAGE, gc.GIFT_GOLD = original
    assert "8765" in after and "8765" not in before
    assert "4321" in after or "4 321" in after
    assert "{" not in "".join(p.title for p in help_pages(None))


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        help_fits_every_window,
        help_opens_from_the_keyboard_and_the_button,
        help_figures_follow_the_configuration,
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
