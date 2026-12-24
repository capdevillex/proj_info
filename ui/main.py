import pygame

from pathlib import Path

from config import GameConfig as gc
from core.game_state import GameState
from core.game_engine import GameEngine
from core.new_game import GameSettings, add_kingdoms
from core.ai.factory import register_controllers
from core.saves import SaveError, SaveFolder
from core.tutorial import chapters
from ui.animation import read_enabled
from ui.audio import Audio
from ui.blows import BlowReport
from ui.camera import Camera
from ui.end_screen import INPUT_EVENTS, EndScreen, end_summary
from ui.labels import unit_label
from ui.march_desk import choose_units
from ui.pause_menu import HOME, NEW, QUIT, PauseMenu
from ui.renderer import RenderPipeline
from ui import fonts
from ui.save_session import SaveSession
from ui.settings_panel import SettingsPanel, set_animations, set_minimap
from ui.start_screen import LOADING, TUTORIAL, StartScreen
from ui.scale import Display, preference_path
from ui.sound_panel import SoundPanel
from ui.stats_screen import STATS_KEY
from ui.ui_manager import UIManager
from ui.ui_utils import get_hovered_tile, compute_tile_size
from ui.view_mode import ViewMode
from utils.console import tolerate_unencodable_output
from world.unit import Unit, UnitType, UNIT_CLASS_MAP
from world.selector import UnitSelector



pygame.init()

font = fonts.font()
button_font = font

# Fichiers du jeu et sauvegardes se rangent par rapport au projet, d'où qu'on le lance
ROOT = Path(__file__).resolve().parent.parent
img_path = ROOT / "img"
SAVES = ROOT / "saves"  # dossier des sauvegardes


def _setup_game(
    seed: int, settings: GameSettings = GameSettings()
) -> tuple[GameState, GameEngine]:
    """Crée un GameState et un GameEngine frais avec les royaumes demandés.

    Les identités des royaumes et les réglages par défaut sont dans config.py.

    Author : Victor
    """
    gs = GameState(
        *settings.map_size.dimensions, seed,
        tile_area=gc.TILE_AVG_AREA, log=gc.LOG_MAP_GENERATION,
    )
    add_kingdoms(gs, settings)

    engine = GameEngine(gs)
    engine.setup_start_units()
    engine.setup_city_states(settings.city_states)
    engine.setup_ruins()
    register_controllers(engine)
    return gs, engine


def _begin(choice: GameSettings | GameEngine | str,
           chapter_id: str = "bases") -> tuple[GameSettings | str, GameEngine]:
    """Partie choisie : neuve (GameSettings), déjà chargée (GameEngine) ou TUTORIAL, pour le
    chapitre `chapter_id`.

    Rend aussi les réglages de la prochaine partie.
    """
    if isinstance(choice, GameEngine):
        return GameSettings.from_state(choice.state), choice
    if choice == TUTORIAL:
        return choice, chapters.get(chapter_id).create()
    return choice, _setup_game(choice.draw_seed(), choice)[1]


def _start_tutorial(ui_manager: UIManager, window_w: int, window_h: int, lesson: tuple) -> None:
    """Guide la partie que l'on vient d'ouvrir, vue de près et en mode Joueur."""
    if ui_manager.view_mode is not ViewMode.PLAYER:
        ui_manager.set_view_mode(ViewMode.PLAYER)
    ui_manager.center_on_kingdom(window_w, window_h)
    ui_manager.tutorial.start(*lesson)


def _open_game(engine: GameEngine, ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Affiche une partie neuve ou chargée, sans rien garder de la précédente."""
    unit_selector.deselect_unit()
    previous, game_map = ui_manager.game_engine.state.map, engine.state.map
    if (previous.width, previous.height) != (game_map.width, game_map.height):
        ui_manager.camera.reset()  # la vue de l'ancienne carte n'a plus de sens
    ui_manager.game_engine = engine
    engine.diplomacy.look(engine.state.current_player, engine.state.visibility)
    ui_manager.audio.new_game()
    ui_manager.mark_dirty()
    ui_manager.renderer.clear_cache()
    if len(engine.state.human_ids) > 1:
        ui_manager.hand_over()
    else:
        ui_manager.handoff.close()
    ui_manager.diplomacy.notify_round()


def _toggle_view_mode(ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Bascule entre les modes Joueur et Admin."""
    if ui_manager.tutorial.active:
        ui_manager.tutorial.refuse("Le mode Admin attendra la fin du tutoriel")
        return
    # L'unité sélectionnée peut ne plus être contrôlable dans l'autre mode
    unit_selector.deselect_unit()
    ui_manager.set_view_mode(ui_manager.view_mode.toggled())


def _toggle_animations(ui_manager: UIManager) -> None:
    """Coupe ou rétablit les animations des unités, et mémorise ce choix."""
    animator = ui_manager.renderer.animator
    set_animations(animator, not animator.enabled)
    ui_manager.notifications.push(
        "Animations activées" if animator.enabled else "Animations coupées", "info"
    )


def _toggle_minimap(ui_manager: UIManager) -> None:
    """Montre ou masque la minicarte, et mémorise ce choix."""
    renderer = ui_manager.renderer
    set_minimap(renderer, not renderer.show_minimap)
    if not renderer.show_minimap:
        ui_manager.notifications.push("Minicarte masquée : N pour la revoir", "info")


def _end_turn(ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Termine le tour, après confirmation s'il reste une recherche ou un colon oublié."""
    audio = ui_manager.audio
    if not ui_manager.confirm_end_turn():
        audio.play("refuse")
        _show_idle_colon(ui_manager, unit_selector)
        return
    state = ui_manager.game_engine.state
    player = state.current_player
    cities = state.get_cities_by_owner(player)
    audio.play("end_turn")
    ui_manager.close_construction_menu()  # ce qu'il propose peut disparaître pendant le round
    ui_manager.game_engine.end_turn()
    unit_selector.deselect_unit()
    if state.current_player != player:
        ui_manager.hand_over()
        # Une touche pressée pendant les tours IA ne doit pas valider le passage de main
        pygame.event.clear(INPUT_EVENTS)
    elif any(city not in state.cities or city.owner != player for city in cities):
        audio.play("city_lost")
    audio.follow(state)
    ui_manager.notify_round()
    ui_manager.mark_dirty()
    ui_manager.renderer.clear_cache()


def _select_unit(unit: Unit, ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Sélectionne une unité si le mode courant permet de la jouer."""
    # Une unité qui a déjà agi ne sert plus qu'à voir ou changer l'ordre qu'elle suit
    has_order = ui_manager.game_engine.orders.get(unit) is not None
    if not ui_manager.can_control(unit.owner) or not (unit.can_move() or has_order):
        return
    choose_units(unit_selector, [unit], ui_manager.game_engine.state)


def _refresh_selection(ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Recalcule ce que peut faire l'unité sélectionnée après un acte diplomatique."""
    unit, state = unit_selector.selected_unit, ui_manager.game_engine.state
    ui_manager.renderer.clear_cache()
    if unit is None:
        return
    unit_selector.deselect_unit()
    if unit in state.units:
        _select_unit(unit, ui_manager, unit_selector)


def _show_idle_colon(ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Sélectionne et montre un colon qui n'a pas bougé, sauf si l'un d'eux l'est déjà."""
    colons = ui_manager.idle_colons()
    if not colons:
        return
    if unit_selector.selected_unit not in colons:
        _select_unit(colons[0], ui_manager, unit_selector)
    ui_manager.show_tile(unit_selector.selected_unit.tile_id)


def _attack_tile(
    ui_manager: UIManager, unit_selector: UnitSelector, tile_id: int, tile_size: int
) -> None:
    """Attaque la tuile avec l'unité sélectionnée et affiche tous les dégâts échangés."""
    attacker = unit_selector.selected_unit
    report, origin = BlowReport(ui_manager), attacker.tile_id
    result = ui_manager.game_engine.attack_unit(attacker, tile_id)
    report.add(attacker, origin, tile_id, result)
    report.show(tile_size)
    if result["defender_killed"] or result["attacker_killed"]:
        unit_selector.deselect_unit()


def _move_unit(ui_manager: UIManager, unit_selector: UnitSelector, tile_id: int) -> bool:
    """Déplace l'unité sélectionnée, et signale si le brouillard cachait de quoi l'arrêter.

    False si la tuile est hors de portée ce tour-ci.
    """
    unit = unit_selector.selected_unit
    if not ui_manager.game_engine.move_unit(unit, tile_id):
        return False
    unit_selector.deselect_unit()
    if unit.tile_id != tile_id:
        ui_manager.notifications.push(
            f"{unit_label(unit.unit_type)} : trajet interrompu par une présence jusque-là cachée",
            "danger",
        )
    return True


def _found_city(unit: Unit, ui_manager: UIManager, unit_selector: UnitSelector) -> None:
    """Fonde une ville avec un colon, ou annonce pourquoi c'est impossible ici."""
    engine = ui_manager.game_engine
    error = engine.found_city_error(unit.tile_id)
    if error is not None:
        ui_manager.notifications.push(error, "danger")
        return
    if engine.found_city(unit):
        if unit_selector.selected_unit is unit:
            unit_selector.deselect_unit()
        ui_manager.renderer.clear_cache()
        ui_manager.mark_dirty()


def _announce(start_screen: StartScreen, ui_manager: UIManager) -> None:
    """Dit que « Continuer » a dû passer une sauvegarde illisible."""
    if start_screen.notice:
        ui_manager.notifications.push(start_screen.notice, "danger")


def _is_for_menu(event, ui_manager: UIManager, mouse) -> bool:
    """L'événement revient au menu contextuel ouvert : souris sur lui, ou Échap qui le ferme."""
    if ui_manager.menu_rect() is None:
        return False
    if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
        return ui_manager.menu_covers(event.pos)
    if event.type == pygame.MOUSEWHEEL:
        return ui_manager.menu_covers(mouse)
    return event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE


def _cover_for_end(ui_manager: UIManager, end_screen: EndScreen, window_w, window_h) -> None:
    """Dit à l'interface ce que l'écran de fin, ou sa barre, cache de la carte."""
    cover = None
    if end_screen.visible:
        cover = pygame.Rect(0, 0, window_w, window_h)
    elif end_screen.watching:
        cover = end_screen.layout((window_w, window_h), ui_manager.game_engine.state)
    ui_manager.end_cover, ui_manager.map_viewing = cover, end_screen.watching


def _escape(ui_manager: UIManager, unit_selector: UnitSelector, pause: PauseMenu) -> None:
    """Échap, un seul pas par appui : fermer, puis annuler, et enfin ouvrir le menu pause.

    Le son, les demandes de confirmation, l'écran de fin et le tutoriel ont déjà pu s'en servir.
    Pour ajouter une étape, l'insérer ici à sa place, suivie d'un `return`.
    """
    warned = ui_manager.cancel_end_turn_confirmation()
    if ui_manager.close_panel():
        return
    if ui_manager.menu_rect() is not None:
        ui_manager.close_construction_menu()
        return
    if unit_selector.chosen:
        unit_selector.deselect_unit()
        return
    if not warned:
        pause.open()


def main():
    """
    Author : Victor and Xavier (modified back and forth at different places)
    """
    tolerate_unencodable_output()
    display = Display()
    pygame.display.set_caption("Imperium Novum — F2 : son • F6 : animations • F7 : échelle • F8 : automatique")

    try:
        icone = pygame.image.load(img_path / "Logo.png")
        pygame.display.set_icon(icone)
    except Exception:
        pass

    clock = pygame.time.Clock()

    audio = Audio(preference_path("audio"))
    sound_panel = SoundPanel(audio)
    renderer = RenderPipeline(font, gc.BIOME_COLORS)
    renderer.animator.set_enabled(read_enabled(preference_path("animations")))
    renderer.show_minimap = read_enabled(preference_path("minimap"))
    session = SaveSession(SaveFolder(SAVES), preference_path("autosave"))
    settings_panel = SettingsPanel(audio, display, renderer, session)
    start_screen = StartScreen()

    choice = start_screen.run(display.screen, clock, display, sound_panel, session.folder,
                              settings_panel)
    if choice is None:
        pygame.quit()
        return
    # `settings` : réglages des prochaines parties, ou TUTORIAL ; `lesson` : (chapitre, étape)
    lesson = start_screen.lesson
    settings, game_engine = _begin(choice, lesson[0])
    gs = game_engine.state

    camera = Camera()
    ui_manager = UIManager(game_engine, renderer, button_font, camera, audio)
    unit_selector = ui_manager.marches.selector = UnitSelector()
    pause = PauseMenu(ui_manager, session, settings_panel)
    end_screen = EndScreen(ui_manager.stats_screen, on_home=lambda: pause.ask(HOME))
    ui_manager.stats_screen.on_result = lambda: end_screen.recall(ui_manager.game_engine.state)
    _open_game(game_engine, ui_manager, unit_selector)
    if settings == TUTORIAL:
        _start_tutorial(ui_manager, *display.screen.get_size(), lesson)
    session.start(gs)
    _announce(start_screen, ui_manager)

    # Type d'unité à placer par défaut
    selected_unit_type = UnitType.SOLDIER
    running = True
    ended = False  # la fin de la partie a déjà été saluée
    game_map = gs.map

    fps_smooth = 60.0

    while running:
        dt = clock.tick(gc.FPS) / 1000.0
        dt = min(dt, 0.05)  # cap pour éviter les sauts d'animation

        events = display.events()
        screen = display.screen
        window_w, window_h = screen.get_size()
        tile_size = compute_tile_size(window_w, window_h, game_map)

        audio.update(dt)
        if game_engine.game_over_pending and not ended:
            audio.finale(end_summary(gs).won)
            # Rien d'ouvert ne doit rester quand on regardera la carte
            unit_selector.deselect_unit()
            ui_manager.close_construction_menu()
            while ui_manager.close_panel():
                pass
        ended = game_engine.game_over_pending
        end_screen.sync(gs)

        # -------- INPUT --------
        for event in events:
            if event.type == pygame.QUIT:
                running = False

            # Ce que couvre l'écran de fin ne réagit plus à la souris
            _cover_for_end(ui_manager, end_screen, window_w, window_h)

            # En premier : rien ne bouge derrière le menu pause
            if pause.handle_event(event):
                continue

            if ui_manager.map_mouse.handle_event(event):
                ui_manager.cancel_end_turn_confirmation()
                continue

            # Le menu contextuel passe avant le réglage du son et le tutoriel qu'il recouvre
            on_menu = _is_for_menu(event, ui_manager, display.mouse())
            if on_menu:
                ui_manager.tutorial.watch_event()

            if not on_menu and sound_panel.handle_event(event):
                ui_manager.cancel_end_turn_confirmation()
                continue

            if ui_manager.stats_screen.handle_event(event):
                continue

            if end_screen.handle_event(event, game_engine, passing=ui_manager.handoff.visible
                                       and end_screen.watching):
                continue

            if (ui_manager.handoff.visible and event.type == pygame.KEYDOWN
                    and event.key == pygame.K_ESCAPE):
                pause.open()
                continue

            if ui_manager.handoff.visible and ui_manager.handoff.handle_event(event):
                if not ui_manager.handoff.visible:
                    ui_manager.center_on_kingdom(window_w, window_h)
                continue

            if ui_manager.diplomacy.dialog.handle_event(event):
                continue

            if not on_menu and ui_manager.tutorial.handle_event(event):
                ui_manager.cancel_end_turn_confirmation()
                continue

            # Touches non-verrouillées (toujours actives)
            if event.type == pygame.KEYDOWN:
                if event.key not in (pygame.K_SPACE, pygame.K_ESCAPE):
                    ui_manager.cancel_end_turn_confirmation()
                if event.key == pygame.K_r:
                    if ui_manager.tutorial.active:
                        pause.restart()
                    else:
                        pause.ask(NEW)

                if event.key == pygame.K_c:
                    renderer.show_centers = not renderer.show_centers

                if event.key == pygame.K_F6:
                    _toggle_animations(ui_manager)

                if event.key == pygame.K_n:
                    _toggle_minimap(ui_manager)

                if event.key == pygame.K_F5:
                    pause.quick_save()

                if event.key == pygame.K_F9:
                    pause.quick_load()

            if event.type == pygame.MOUSEWHEEL:
                ui_manager.cancel_end_turn_confirmation()
                if not ui_manager.scroll_panel(event.y):
                    camera.apply_zoom(display.mouse(), event.y)

            # Entrées joueur verrouillées pendant le tour IA
            if game_engine.input_locked:
                continue  # ignorer tous les inputs joueur pendant le tour IA

            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_1, pygame.K_KP1):
                    selected_unit_type = UnitType.SOLDIER
                if event.key in (pygame.K_2, pygame.K_KP2):
                    selected_unit_type = UnitType.CAVALRY
                if event.key in (pygame.K_3, pygame.K_KP3):
                    selected_unit_type = UnitType.ARCHER
                if event.key in (pygame.K_4, pygame.K_KP4):
                    selected_unit_type = UnitType.COLON
                if event.key in (pygame.K_5, pygame.K_KP5):
                    selected_unit_type = UnitType.PLANE
                if event.key in (pygame.K_6, pygame.K_KP6):
                    selected_unit_type = UnitType.BOAT
                if event.key in (pygame.K_7, pygame.K_KP7):
                    selected_unit_type = getattr(UnitType, "ARTILLERY", selected_unit_type)
                if event.key == pygame.K_ESCAPE:
                    _escape(ui_manager, unit_selector, pause)
                if event.key == pygame.K_t:
                    ui_manager.toggle_research_panel()
                if event.key == pygame.K_i:
                    ui_manager.toggle_inventory_panel()
                if event.key == pygame.K_p:
                    ui_manager.toggle_diplomacy_panel()
                if event.key == pygame.K_v:
                    ui_manager.toggle_victory_panel()
                if event.key == pygame.K_o:
                    ui_manager.characters.toggle()
                if event.key == pygame.K_h:
                    ui_manager.toggle_help_panel()
                if event.key == pygame.K_j:
                    ui_manager.toggle_journal_panel()
                if event.key == STATS_KEY:
                    ui_manager.open_stats()
                if event.key == pygame.K_DELETE:
                    ui_manager.disband.ask(unit_selector.chosen)
                if event.key == pygame.K_x:
                    ui_manager.marches.cancel()
                if event.key == pygame.K_g:
                    ui_manager.marches.resume()
                if event.key == pygame.K_F1:
                    _toggle_view_mode(ui_manager, unit_selector)

                if event.key == pygame.K_SPACE:
                    _end_turn(ui_manager, unit_selector)

            # --- GESTION DES CLICS ---
            if event.type == pygame.MOUSEBUTTONUP:
                if event.button == 1:  # Clic gauche
                    mouse_pos = event.pos

                    # 1. Vérifier si on touche l'un des boutons de l'UI
                    action = ui_manager.handle_click(mouse_pos, gs.map, selected_unit_type)
                    if action != "next_turn":
                        ui_manager.cancel_end_turn_confirmation()

                    clic_sur_ui = action is not None or ui_manager.is_mouse_over_ui(mouse_pos)

                    if clic_sur_ui:
                        if isinstance(action, str) and action != "next_turn":
                            audio.play("click")
                        if action == "next_turn":
                            _end_turn(ui_manager, unit_selector)
                        elif action == "toggle_view_mode":
                            _toggle_view_mode(ui_manager, unit_selector)
                        elif action == "pause":
                            pause.open()
                        elif isinstance(action, tuple) and action[0] == "build":
                            _, name, tile = action
                            if game_engine.build_construction(tile, name, gs.current_player):
                                audio.play("build")
                                renderer.clear_cache()
                                ui_manager.mark_dirty()
                            else:
                                audio.play("refuse")
                        elif isinstance(action, tuple) and action[0] == "buy_unit":
                            _, unit_type, tile, _ = action
                            if tile is not None and game_engine.buy_unit(
                                unit_type, tile.id, gs.current_player
                            ):
                                renderer.clear_cache()
                                ui_manager.mark_dirty()
                            else:
                                audio.play("refuse")
                        elif isinstance(action, tuple) and action[0] == "buy_tile":
                            _, tile_id, city, _ = action
                            if game_engine.buy_tile(tile_id, city, gs.current_player):
                                audio.play("coins")
                                renderer.clear_cache()
                                ui_manager.mark_dirty()
                            else:
                                audio.play("refuse")
                        elif isinstance(action, tuple) and action[0] == "found_city":
                            _found_city(action[1], ui_manager, unit_selector)
                        # On arrête le traitement ici pour ne pas cliquer "à travers" le bouton
                        continue

                    hovered_tile = get_hovered_tile(game_map, camera, tile_size, mouse_pos)

                    if hovered_tile:

                        placement_owner = ui_manager.get_placement_owner()
                        if placement_owner is not None:
                            game_engine.spawn_unit(
                                unit_type=selected_unit_type,
                                tile_id=hovered_tile.id,
                                owner=placement_owner,
                            )

                        elif ui_manager.characters.click_map(hovered_tile):
                            pass

                        # Maj + clic, ou plusieurs unités sélectionnées
                        elif ui_manager.marches.click(hovered_tile):
                            pass

                        # Priorité B : Sélection d'unité
                        elif not unit_selector.is_unit_selected():
                            if hovered_tile.has_units():
                                _select_unit(hovered_tile.units[0], ui_manager, unit_selector)

                        # Priorité C : Mouvement ou attaque d'unité déjà sélectionnée
                        else:
                            # Vérifier si c'est la tuile de l'unité sélectionnée (désélectionner)
                            if hovered_tile.id == unit_selector.selected_unit.tile_id:
                                unit_selector.deselect_unit()
                            # Attaquer un royaume en paix demande d'abord de déclarer la guerre
                            elif ui_manager.diplomacy.guard_attack(
                                unit_selector.selected_unit, hovered_tile,
                                lambda tile_id=hovered_tile.id, size=tile_size: _attack_tile(
                                    ui_manager, unit_selector, tile_id, size
                                ),
                            ):
                                pass
                            # Vérifier si on attaque une unité ennemie (tuile rouge)
                            elif unit_selector.is_tile_attackable(hovered_tile.id):
                                _attack_tile(
                                    ui_manager, unit_selector, hovered_tile.id, tile_size
                                )
                            # Sinon se déplacer (tuile bleue), ou partir pour plusieurs tours
                            elif not _move_unit(ui_manager, unit_selector, hovered_tile.id):
                                ui_manager.marches.send(hovered_tile)

                        renderer.clear_cache()  # Clear cache to update FoW/TI changes

                elif event.button == 3:  # Clic droit
                    ui_manager.cancel_end_turn_confirmation()
                    mouse_pos = event.pos
                    if ui_manager.is_mouse_over_ui(mouse_pos):
                        continue  # ne pas agir sur la tuile cachée sous l'interface
                    if ui_manager.characters.stop_designating():
                        continue
                    ui_manager.close_construction_menu()
                    hovered_tile = get_hovered_tile(game_map, camera, tile_size, mouse_pos)

                    # Une unité n'empêche pas d'aménager sa tuile : le menu, qui ne propose
                    # que ce qui y est permis, ne s'ouvre pas s'il est vide
                    if hovered_tile:
                        ui_manager.open_construction_menu(hovered_tile)

        pause.autosave()
        request = pause.pop_request()
        if ui_manager.tutorial.pop_home():
            request = HOME
        if request == QUIT:
            break
        if request is not None:  # une autre partie remplace celle-ci
            sound_panel.visible = False
            if request == HOME:
                wants_chapters = ui_manager.tutorial.menu_requested
                ui_manager.tutorial.menu_requested = False
                ui_manager.tutorial.stop()
                choice = start_screen.run(display.screen, clock, display, sound_panel,
                                          session.folder, settings_panel, chapters=wants_chapters)
                if choice is None:
                    break
                lesson = start_screen.lesson
                camera.reset()
            elif request == NEW:
                if settings == TUTORIAL and not ui_manager.tutorial.active:
                    settings = GameSettings.from_state(gs)  # il est fini, on joue pour de bon
                choice = settings
                if ui_manager.tutorial.active:  # recommencer : le même chapitre, du début
                    lesson = ui_manager.tutorial.chapter_id, 0
                start_screen.draw_loading(screen)
                display.flip()
            else:
                start_screen.draw_loading(screen, LOADING)
                display.flip()
                try:
                    choice = session.folder.load(request)
                except SaveError as error:
                    pause.load_failed(request, str(error))
                    continue
            settings, game_engine = _begin(choice, lesson[0])
            gs, game_map = game_engine.state, game_engine.state.map
            pause.close()
            _open_game(game_engine, ui_manager, unit_selector)
            if settings == TUTORIAL:
                _start_tutorial(ui_manager, *display.screen.get_size(), lesson)
            session.start(gs)
            if request == HOME:
                _announce(start_screen, ui_manager)
            screen = display.screen  # l'accueil a pu changer la fenêtre
            window_w, window_h = screen.get_size()
            tile_size = compute_tile_size(window_w, window_h, game_map)

        # Le menu pause fige la partie : elle n'est redessinée que si la fenêtre change
        if pause.active:
            sound_panel.visible = False
            if pause.has_picture((window_w, window_h)):
                pause.draw(screen, display.mouse(), dt)
                display.flip()
                continue
            dt = 0

        ui_manager.update_positions(window_w, window_h)
        _cover_for_end(ui_manager, end_screen, window_w, window_h)
        quit_rect = ui_manager.quit_button.rect
        sound_panel.layout(
            (window_w, window_h), quit_rect.left - 6, quit_rect.bottom, ui_manager.is_covered
        )
        ui_manager.sound_rect = sound_panel.rect if sound_panel.visible else sound_panel.icon

        # Entre deux joueurs humains, rien de la partie n'est mis à jour ni dessiné
        if ui_manager.handoff.visible:
            ui_manager.handoff.draw(screen, display.mouse(), dt)
            end_screen.draw(screen, gs, display.mouse(), dt)
            ui_manager.stats_screen.draw(screen, gs, display.mouse())
            if pause.active:
                pause.take_picture(screen)
                pause.draw(screen, display.mouse())
            else:
                sound_panel.draw(screen, display.mouse(), dt)
            display.flip()
            continue

        # -------- UPDATE --------
        if ui_manager.diplomacy.pop_change():
            _refresh_selection(ui_manager, unit_selector)
        ui_manager.map_mouse.update()
        camera.update(dt, gs.map, tile_size, window_w, window_h)
        real_mouse = (-1, -1) if pause.active else display.mouse()
        # Ce que le réglage du son recouvre ne réagit pas à la souris, sauf le menu, dessiné
        # par-dessus lui
        on_menu = ui_manager.menu_covers(real_mouse)
        under_sound = sound_panel.contains(real_mouse) and not on_menu
        mouse_pos = (-1, -1) if under_sound else real_mouse
        hovered_tile = None
        if not ui_manager.map_mouse.active and not ui_manager.is_mouse_over_ui(mouse_pos):
            hovered_tile = get_hovered_tile(gs.map, camera, tile_size, mouse_pos)
        # Invalider le rendu si la fenêtre a été redimensionnée
        if (window_w, window_h) != getattr(
            ui_manager, "_last_window_size", None
        ) or game_engine.needs_ui_update:
            ui_manager.mark_dirty()
            renderer.clear_cache()
            ui_manager._last_window_size = (window_w, window_h)
            game_engine.needs_ui_update = False  # reset du flag

        # Transmettre l'état courant à l'UIManager
        ui_manager.hovered_tile = hovered_tile
        ui_manager.selected_unit = unit_selector.selected_unit
        ui_manager.attackable_tiles = unit_selector.get_attackable_tiles()
        ui_manager.update(mouse_pos, dt)
        if dt:
            fps_smooth = fps_smooth * 0.9 + (1.0 / max(dt, 0.001)) * 0.1
        ui_manager.fps_value = fps_smooth

        # RENDER
        screen.fill((6, 8, 14))
        renderer.render(screen, gs, camera, tile_size, hovered_tile, dt, unit_selector)

        # L'interface est dessinée en dernier, par-dessus la carte et les surbrillances
        ui_manager.draw(screen, selected_unit_type, mouse_pos, with_menu=False)

        end_screen.draw(screen, gs, mouse_pos, dt)
        ui_manager.stats_screen.draw(screen, gs, mouse_pos)
        if pause.active:
            ui_manager.draw_menu(screen, mouse_pos)
            pause.take_picture(screen)
            pause.draw(screen, display.mouse())
        else:
            sound_panel.draw(screen, (-1, -1) if on_menu else real_mouse, dt)
            ui_manager.draw_menu(screen, mouse_pos)

        display.flip()

    if not running:  # fenêtre fermée d'un coup, sans passer par le menu
        pause.save_on_exit()
    pygame.quit()


if __name__ == "__main__":
    main()
