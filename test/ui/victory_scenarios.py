"""Scénarios d'interface du suivi des victoires : chiffres, informations cachées, commandes.

Lancés par test_victory_scenarios.py. Usage manuel, depuis la racine :
    python test/ui/victory_scenarios.py [nom_du_scenario]
"""
import sys
import traceback

# Prépare aussi l'environnement
from ui_scenarios import SCREEN_SIZE, Game, _hotseat_game, _key, _mouse_event, _play

import pygame

from config import GameConfig as gc
from core.map_size import MapSize
from core.relations import Status
from core.systems import diplomacy as rules
from core.systems.research import Research
from core.systems.victory import Victory
from ui import main, victory_panel
from ui.diplomacy_content import status_lines
from ui.fonts import TEXT, text_width
from ui.scale import SCALES, logical_size
from ui.victory_panel import victory_report
from world.city import City
from world.kingdom import Kingdom
from world.selector import UnitSelector
from world.technology import TECH_TREE
from world.unit import UnitType

WINDOWS = sorted({logical_size(window, scale) for scale in SCALES
                  for window in ((888, 500), (1366, 768), (1920, 1080), (3840, 2160))})
RUMOR = "Proche de la victoire"


def _realms(count=3, met=(1, 2)):
    """Partie à `count` rivaux qui ont chacun une ville, et une cité-état connue."""
    game = Game()
    state = game.state
    game.found_player_city()
    state.units = [unit for unit in state.units if unit.owner == 0]
    sites = [t for t in game.free_land_tiles() if t.id not in state.cities[0].tile_ids]
    for kid in range(1, count + 2):
        if state.get_kingdom(kid) is None:
            state.add_kingdom(Kingdom(kid, "", (30 * kid, 90, 200), is_ai=True))
        kingdom = state.get_kingdom(kid)
        kingdom.name, kingdom.is_city_state = f"Royaume {kid}", kid > count
        state.add_city(City(f"Ville {kid}", kid, sites[(kid - 1) * len(sites) // (count + 1)].id, state))
    state.settled_kingdoms = set(range(count + 1))
    state.diplomacy.met[0] = {*met, count + 1}
    state.turn = 20
    return game


def _raze(state, owner):
    state.cities = [city for city in state.cities if city.owner != owner]


def _texts(report):
    """Tout ce que le panneau écrit."""
    lines = [text for goal in report.goals for text in (goal.amount, *(t for t, _ in goal.lines))]
    return " | ".join([*lines, *(f"{r.name} : {r.note[0]}" for r in report.rivals), report.ended])


def figures_are_those_of_the_rules():
    """Rivaux, technologies, or et tours tenus suivent Victory et la configuration."""
    game = _realms()
    state = game.state
    state.kingdoms[0].researched = set(list(TECH_TREE)[:4])
    goal = MapSize.of(state.map).wealth_goal
    state.player_resources[0]["gold"] = goal - 300
    domination, technology, wealth = victory_report(state, 0).goals
    assert domination.amount == "0 / 3 rivaux" and technology.amount == f"4 / {len(TECH_TREE)}"
    assert f"Encore {len(TECH_TREE) - 4} technologies" in technology.lines[0][0]
    assert wealth.amount == f"{goal - 300} / {goal} or" and "manque 300 or" in wealth.lines[0][0]
    room = state.player_resources[0].capacity("gold")
    assert room < goal and f"{room} or" in wealth.lines[1][0]

    state.player_resources[0]["gold"] = goal
    state.wealth_streaks[0] = 3
    report = victory_report(state, 0)
    assert report.turns == (3, gc.VICTORY_WEALTH_TURNS)
    assert f"3 tours tenus sur {gc.VICTORY_WEALTH_TURNS}" in _texts(report)
    state.player_resources[0]["gold"] = goal - 1  # dépensé pendant le tour : le compte est menacé
    assert "perdus si" in _texts(victory_report(state, 0))

    originals = gc.VICTORY_WEALTH_GOLD, gc.MEDIUM_VICTORY_WEALTH_GOLD, gc.VICTORY_WEALTH_TURNS
    gc.VICTORY_WEALTH_GOLD = gc.MEDIUM_VICTORY_WEALTH_GOLD = 4321
    gc.VICTORY_WEALTH_TURNS = 17
    try:
        report = victory_report(state, 0)
    finally:
        gc.VICTORY_WEALTH_GOLD, gc.MEDIUM_VICTORY_WEALTH_GOLD, gc.VICTORY_WEALTH_TURNS = originals
    assert "/ 4321 or" in _texts(report) and report.turns == (3, 17)


def rivals_fall_and_allies_count():
    """Un rival connu tombé est compté et barré ; un allié reste à éliminer, pas une cité-état."""
    game = _realms()
    state = game.state
    game.engine.diplomacy._set_status(0, 2, Status.ALLIANCE, 0)
    assert "alliés" in _texts(victory_report(state, 0))
    _raze(state, 1)
    report = victory_report(state, 0)
    assert [(r.name, r.fallen) for r in report.rivals] == [("Royaume 2", False), ("Royaume 1", True)]
    assert report.goals[0].amount == "1 / 3 rivaux" and "1 rival rencontré et 1" in _texts(report)
    assert "Royaume 4" not in _texts(report)
    state.diplomacy.met[0].add(3)
    for owner in (2, 3):
        _raze(state, owner)
    assert "Tous vos rivaux sont tombés" in _texts(victory_report(state, 0))
    assert Victory.check(state) == (0, "domination")
    game = Game()
    game.state.kingdoms[1:] = []
    assert "Aucun rival" in _texts(victory_report(game.state, 0))


def unmet_rivals_stay_secret():
    """Ni leur nom, ni leur richesse, ni leur chute : rien de leur sort ne change le panneau."""
    game = _realms()
    state = game.state
    before = victory_report(state, 0)
    assert "Royaume 3" not in _texts(before) and "1 jamais rencontré, au sort inconnu" in _texts(before)
    state.player_resources[3]["gold"] = 10 * MapSize.of(state.map).wealth_goal
    state.get_kingdom(3).researched = set(TECH_TREE)
    state.wealth_streaks[3] = 5
    assert victory_report(state, 0) == before
    _raze(state, 3)
    assert Victory.is_eliminated(state, 3) and victory_report(state, 0) == before


def known_rivals_only_leak_the_rumor():
    """Leurs chiffres restent cachés ; seule la rumeur de l'écran de diplomatie paraît."""
    game = _realms()
    state = game.state
    before, goal = victory_report(state, 0), MapSize.of(state.map).wealth_goal
    state.player_resources[2]["gold"] = 777
    state.get_kingdom(2).researched = set(list(TECH_TREE)[:3])
    state.wealth_streaks[2] = 2
    assert rules.near_victory(state, 2) is None and victory_report(state, 0) == before
    state.player_resources[2]["gold"] = goal - 1
    assert rules.near_victory(state, 2)
    report = victory_report(state, 0)
    assert report.goals == before.goals and str(goal - 1) not in _texts(report)
    assert report.rivals[0].name == "Royaume 2" and RUMOR in report.rivals[0].note[0]
    assert report.rivals[0].note in status_lines(state, 0, 2)
    assert RUMOR not in report.rivals[1].note[0]


def panel_through_the_real_loop():
    """V, Échap, le bouton, la croix, un clic à côté ; un seul panneau, et la carte ne bouge pas."""
    managers, seen = [], []

    def frames():
        ui = managers[0]
        panel = ui.victory_panel
        yield []
        yield _key(pygame.K_i)
        yield _key(pygame.K_v)
        yield [pygame.event.Event(pygame.MOUSEWHEEL, y=1)]
        yield _mouse_event(ui, 3, panel.rect.center)
        seen.append((panel.visible, ui.inventory_panel.visible, ui.camera.zoom, ui.menu_rect()))
        yield _key(pygame.K_ESCAPE)
        yield []
        seen.append(panel.visible)
        yield _mouse_event(ui, 1, ui.victory_button.rect.center)
        yield []
        seen.append(panel.visible)
        yield _mouse_event(ui, 1, panel.close_rect().center)
        yield []
        seen.append(panel.visible)
        yield _key(pygame.K_v)
        yield []
        yield _mouse_event(ui, 1, (panel.rect.x - 3, panel.rect.centery))
        yield []
        seen.append(panel.visible)
        for key, other in ((pygame.K_t, ui.research_panel), (pygame.K_i, ui.inventory_panel),
                           (pygame.K_p, ui.diplomacy.panel), (pygame.K_h, ui.help_panel)):
            yield _key(pygame.K_v)
            yield _key(key)
            yield []
            assert other.visible and not panel.visible
            assert sum(p.visible for p in ui.big_panels()) == 1

    _play([_realms()], frames(), lambda ui: managers or managers.append(ui))
    assert seen == [(True, False, 1.0, None), False, True, False, False], seen


def panel_closes_when_the_hand_changes():
    """Le joueur suivant ne voit pas le panneau du précédent, puis lit ses propres chiffres."""
    game = _hotseat_game()
    ui, state = game.ui, game.state
    state.diplomacy.met = {0: {1, 2}, 1: set()}
    state.kingdoms[0].researched = set(list(TECH_TREE)[:6])
    assert game.engine.start_research(0, Research.available(state.kingdoms[0])[0].id)
    ui.toggle_victory_panel()
    game.draw()
    assert ui.victory_panel.visible and len(ui.victory_panel._report.rivals) == 2
    main._end_turn(ui, UnitSelector())
    assert state.current_player == 1 and ui.handoff.visible and not ui.victory_panel.visible
    ui.handoff.visible = False
    ui.toggle_victory_panel()
    game.draw()
    report = ui.victory_panel._report
    assert report.goals[1].amount.startswith("0 /") and "Barbares" not in _texts(report)
    ui.game_engine = Game().engine  # autre partie
    assert not ui.victory_panel.visible


def panel_follows_the_turn():
    """Ouvert, il suit ce que fait le joueur, et n'est redessiné que si quelque chose change."""
    game = _realms()
    panel = game.ui.victory_panel
    game.ui.toggle_victory_panel()
    game.draw()
    picture = panel._surface
    game.draw()
    assert panel._surface is picture
    game.state.player_resources[0]["gold"] += 7
    game.draw()
    assert panel._surface is not picture


def panel_fits_every_window():
    """Huit royaumes, toutes les lignes : rien n'est coupé ni recouvert, à aucune échelle."""
    game = _realms(7, met=range(1, 8))
    ui, state = game.ui, game.state
    for kid in (1, 2):
        state.get_kingdom(kid).researched = set(TECH_TREE)
    game.engine.diplomacy._set_status(0, 3, Status.ALLIANCE, 0)
    game.engine.diplomacy._set_status(0, 4, Status.TRUCE, 8)
    _raze(state, 5)
    state.wealth_streaks[0] = 9
    state.victory_type, state.victory_turn, state.end_acknowledged = "wealth", 1234, True
    ui.toggle_victory_panel()
    original, written = victory_panel.draw_text, []

    def spy(surface, text, color, role=TEXT, **kwargs):
        rect = original(surface, text, color, role, **kwargs)
        assert not text or rect.width == text_width(text, role), (size, text)  # rien d'abrégé
        written.append((text, rect))
        return rect

    victory_panel.draw_text = spy
    try:
        for size in WINDOWS:
            screen, written[:] = pygame.Surface(size), []
            ui.victory_panel._drawn_key = None  # même taille : à redessiner quand même
            ui.update_positions(*size)
            ui.draw(screen, UnitType.SOLDIER, (0, 0))
            panel = ui.victory_panel
            area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, size[0] - gc.SIDEBAR_WIDTH, size[1] - gc.STATUS_H)
            assert area.contains(panel.rect), size
            inside = pygame.Rect((0, 0), panel.rect.size)
            boxes = [rect.inflate(0, -8) for text, rect in written if text]  # lettres seules
            for i, rect in enumerate(boxes):
                assert inside.contains(rect) and rect.collidelist(boxes[:i]) == -1, (size, written[i])
            assert sum(text.startswith("Royaume") for text, _ in written) == 7, size
    finally:
        victory_panel.draw_text = original


SCENARIOS = {
    scenario.__name__: scenario
    for scenario in (
        figures_are_those_of_the_rules,
        rivals_fall_and_allies_count,
        unmet_rivals_stay_secret,
        known_rivals_only_leak_the_rumor,
        panel_through_the_real_loop,
        panel_closes_when_the_hand_changes,
        panel_follows_the_turn,
        panel_fits_every_window,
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
