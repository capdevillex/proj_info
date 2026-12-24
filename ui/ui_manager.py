"""
UIManager - Mobilier de bois et de laiton, informations sur parchemin.

Layout :
  - Sidebar gauche : bannière du royaume, ressources, recherche, mode, raccourcis
  - Barre de statut en bas, infos tuile survolée
  - Arbre des technologies, par-dessus la carte (touche T)
  - Inventaires de toutes les villes, par-dessus la carte (touche I)
  - Diplomatie, par-dessus la carte (touche P, ou bouton sous l'indicateur de tour)
  - Personnages, par-dessus la carte (touche O, ou bouton sous les victoires)
  - Suivi des victoires, par-dessus la carte (touche V, ou bouton sous la diplomatie)
  - Journal de tour, par-dessus la carte (touche J)
  - Aide, par-dessus la carte (touche H, ou bouton « ? »)
  - Tutoriel, sur la carte (voir ui/tutorial_guide.py)
  - Bouton "Fin du tour" bas droite (grand, bien visible)
  - Minicarte, au-dessus du bouton du menu (touche N, voir ui/minimap.py)
  - Indicateur tour / joueur , coin haut droit
"""

import math

import pygame

from ui.audio import Silence
from ui.button import Button
from ui.fonts import HEADING, TEXT, draw_text, text_width
from ui.frames import RAIL, panel as _draw_panel, rail, wood
from config import GameConfig as gc
from core.memory import known_state
from core.game_engine import GameEngine
from core.game_state import TurnPhase
from core.systems.events import UNREST, visible_events
from core.systems.movement import Movement
from core.systems.networks import Network, network_of
from core.systems.research import Research
from core.systems.unrest import appease_cost, troubled_city
from ui.camera import Camera, world_to_screen
from ui.character_desk import CharacterDesk
from ui.city_panel import CityPanel
from ui.control_marks import control_sections
from ui.diplomacy_desk import DiplomacyDesk
from ui.disband_desk import DisbandDesk
from ui.formation_desk import FormationDesk
from ui.glyphs import draw_glyph, glyph
from ui.handoff_screen import HandoffScreen
from ui.help_panel import HelpPanel
from ui.inventory_panel import InventoryPanel
from ui.journal_content import loss_summaries
from ui.journal_panel import JournalPanel
from ui.labels import resource_label, unit_label
from ui.map_input import MapMouse
from ui.march_desk import MarchDesk
from ui.minimap import Minimap
from ui.notifications import Notifications
from ui.palette import (
    C_BLUE_ACC,
    C_BORDER,
    C_BORDER_LIT,
    C_GOLD,
    C_GREEN,
    C_PANEL_BG2,
    C_RED,
    C_TEXT_BRIGHT,
    C_TEXT_DIM,
    C_TEXT,
    SHADOW,
    mix,
    text_on,
)
from ui.renderer import RenderPipeline, UNIT_SPRITES
from ui.research_panel import (
    CardAction,
    ResearchPanel,
    estimated_turns,
    remaining_science,
    technology_section,
    turns_label,
)
from ui.sprites import load_image, team_image
from ui.status_bar import fit_hints, status_hints, tile_segments
from ui.stats_screen import StatsScreen
from ui.stock_widgets import RESOURCE_COLORS, payer_label
from ui.tooltip import Tooltip
from ui.tooltip_content import (
    TooltipSection,
    attack_sections,
    construction_lines,
    cost_section,
    hover_sections,
    missing_resources,
    unit_class_lines,
)
from ui.tutorial_guide import TutorialGuide
from ui.ui_utils import compute_tile_size
from ui.unrest_content import loss_text, unrest_label, unrest_title
from ui.victory_panel import VictoryPanel
from ui.view_mode import (
    ViewMode,
    can_control,
    ensure_enemy_kingdom,
    is_tile_known,
    next_enemy_id,
    visible_units,
)
from ui.widgets import banner, gauge, heading, keycap, keycap_width, pennant
from ui.world_image import BUILDING_SPRITES
from world.biome import Biome
from world.city import extension_radius
from world.construction import CONSTRUCTION_CLASSES, available_constructions, is_coastal
from world.technology import TECH_TREE
from world.tile import Tile
from world.unit import Unit, UnitType, UNIT_CLASS_MAP, Soldier,Archer,Colon, Cavalry, Plane

_RES_ICON_SCALE = 2  # agrandissement des icônes de ressources de la sidebar

# --- Context menu ---
_CTX_HEADER_H = 20  # hauteur du bandeau de catégorie
_CTX_ITEM_H = 40  # hauteur d'un item (bouton)
_CTX_ITEM_GAP = 3  # espace entre items d'une même catégorie
_CTX_CAT_GAP = 4  # espace de chaque côté de la limite inter-catégorie
_CTX_OUTER_PAD = 10  # padding haut/bas du menu
_CTX_WIDTH = 214  # largeur du menu
_CTX_INNER_PAD = 11  # padding gauche/droite intérieur
_CTX_SCREEN_MARGIN = 4  # écart minimal avec les bords de la zone de carte
_CTX_ICON_W = 42  # colonne de l'illustration, à gauche de chaque item
_CTX_ICON_MAX_H = 32  # hauteur maximale de l'illustration

_UNIT_BUY_OPTIONS = [
    (UnitType.SOLDIER, "Soldat", GameEngine.unit_cost(UnitType.SOLDIER)),
    (UnitType.ARCHER, "Archer", GameEngine.unit_cost(UnitType.ARCHER)),
    (UnitType.CAVALRY, "Cavalerie", GameEngine.unit_cost(UnitType.CAVALRY)),
    (UnitType.ARTILLERY, "Artillerie", GameEngine.unit_cost(UnitType.ARTILLERY)),
    (UnitType.COLON, "Colon", GameEngine.unit_cost(UnitType.COLON)),
    (UnitType.PLANE, "Avion", GameEngine.unit_cost(UnitType.PLANE)),
    (UnitType.BOAT, "Bateau", GameEngine.unit_cost(UnitType.BOAT)),
]
_TILE_BUY_COST = gc.TILE_BUY_COST

# --- Sidebar : tout doit tenir dans la fenêtre de 888x500 en mode Admin ---
_SIDE_BTN_X = 10
_SIDE_BTN_W = gc.SIDEBAR_WIDTH - RAIL - 2 * _SIDE_BTN_X
_SIDE_BTN_H = 25
_SIDE_BTN_PITCH = 28
_RESEARCH_BTN_H = 62  # bouton de recherche : titre, technologie, jauge et durée
_SIDE_BTN_GAP = 6  # espace entre deux boutons d'une même rangée
_BANNER_H = 54
_INVENTORY_BTN_Y = 64  # bouton des inventaires, qui sert d'intitulé aux ressources
_RESOURCES_Y = 91  # première ressource, sous ce bouton
_RESOURCE_PITCH = 31
_HINT_PITCH = 21

_KINGDOM_ZOOM = 3.0  # zoom de la caméra centrée sur un royaume


class UIManager:
    """
    Gestionnaire centralisé de tous les boutons UI.

    Permet de gérer facilement plusieurs boutons sans dupliquer du code.
    """

    def __init__(self, game_engine: GameEngine, renderer: RenderPipeline, font, camera: Camera,
                 audio=None):
        """
        Crée tous les boutons UI

        Args:
            audio: ce qui fait entendre la partie (ui/audio.py), None pour rester silencieux
        Author : Victor and Xavier"""
        self._game_engine = game_engine
        self.renderer = renderer
        self.font = font
        self.screen_width = gc.SCREEN_WIDTH
        self.screen_height = gc.SCREEN_HEIGHT
        self.camera = camera
        self.audio = audio or Silence()

        self.resource_images = {}
        self.load_resource_images()

        #  Sidebar state
        self._sidebar_cur_w = float(gc.SIDEBAR_WIDTH)

        #  Boutons de la sidebar
        def sidebar_button(text, width=_SIDE_BTN_W, is_toggleable=True):
            return Button(
                x=0,
                y=0,
                width=width,
                height=_SIDE_BTN_H,
                text=text,
                is_toggleable=is_toggleable,
            )

        half_w = (_SIDE_BTN_W - _SIDE_BTN_GAP) // 2
        self.research_button = sidebar_button("", is_toggleable=False)
        self.research_button.set_size(_SIDE_BTN_W, _RESEARCH_BTN_H)
        self.inventory_button = sidebar_button("Inventaires (I)", is_toggleable=False)
        self.view_mode_button = sidebar_button("", is_toggleable=False)
        self.placement_button = sidebar_button("Placer un allié")
        self.placement_button_enn = sidebar_button("Placer un ennemi")
        self.enemy_kingdom_button = sidebar_button("", is_toggleable=False)
        self.toogle_fow_button = sidebar_button("FoW", width=half_w)
        self.toogle_TI_button = sidebar_button("TI", width=half_w)

        # Boutons masqués et non cliquables hors du mode Admin
        self._admin_buttons = [
            self.placement_button,
            self.placement_button_enn,
            self.enemy_kingdom_button,
            self.toogle_fow_button,
            self.toogle_TI_button,
        ]

        #  Bouton Fin du tour
        self.next_turn_button = Button(
            x=0,
            y=0,
            width=168,
            height=44,
            text="Fin du tour",
            primary=True,
            role=HEADING,
            is_toggleable=False,
        )
        self._end_turn_warning = ""  # raisons de confirmer la fin du tour, vide sans demande

        #  Bouton de la diplomatie, sous l'indicateur de tour
        self.diplomacy_button = Button(x=0, y=0, width=200, height=26, text="Diplomatie (P)")

        #  Suivi des victoires, sous la diplomatie
        self.victory_button = Button(x=0, y=0, width=200, height=26, text="Victoires (V)")

        #  Personnages, sous les victoires
        self.character_button = Button(x=0, y=0, width=200, height=26, text="Personnages (O)")

        #  Ville révoltée ou sur le point de l'être, sous les victoires ; masqué sinon
        self.unrest_button = Button(x=0, y=0, width=200, height=40)

        #  Graphiques, une fois la partie finie, si le joueur la continue
        self.stats_button = Button(x=0, y=0, width=200, height=26, text="Bilan de la partie (B)")
        self.stats_screen = StatsScreen()

        #  Bouton du menu pause, d'où l'on quitte la partie
        self.quit_button = Button(
            x=0,
            y=0,
            width=104,
            height=26,
            text="Menu (Échap)",
            is_toggleable=False,
        )

        #  Bouton de l'aide, à gauche de celui du son que place la boucle de jeu
        self.help_button = Button(x=0, y=0, width=30, height=26, text="?")
        self.sound_rect = None  # emprise du réglage du son, que le tutoriel ne doit pas cacher

        #  Pulse animation fin de tour
        self._pulse_t = 0.0

        # Hovered tile info (set depuis main)
        self.hovered_tile = None
        self.selected_unit = None  # pour afficher le coût de déplacement qui la concerne
        self.attackable_tiles = set()  # et l'issue prévue de ses attaques
        self.tooltip = Tooltip()
        self.notifications = Notifications()
        if audio is not None:
            self.notifications.on_push = audio.announce
            renderer.animator.on_sound = audio.play
            renderer.events.on_sound = audio.play
        self.research_panel = ResearchPanel()
        self.inventory_panel = InventoryPanel()
        self.city_panel = CityPanel()
        self.diplomacy = DiplomacyDesk(self)
        self.disband = DisbandDesk(self)
        self.formation = FormationDesk(self)
        self.characters = CharacterDesk(self)
        self.handoff = HandoffScreen()
        self.help_panel = HelpPanel()
        self.journal_panel = JournalPanel()
        self.victory_panel = VictoryPanel()
        self.tutorial = TutorialGuide(self)
        self.end_cover = None  # ce que l'écran de fin cache de la carte, None sinon
        self.map_viewing = False  # partie finie, on ne fait que regarder la carte
        self.map_mouse = MapMouse(self)
        self.minimap = Minimap(self)
        self.marches = MarchDesk(self)
        self.fps_value = 60.0

        # --- Surface de fond de la sidebar (statique entre fin de tour et resize) ---
        # Les boutons et éléments dynamiques (hover, pulse) sont dessinés
        # directement sur l'écran par-dessus cette surface.
        self._sidebar_bg_sf: pygame.Surface | None = None
        self._sidebar_dirty = True
        # Dimensions ayant servi au dernier build (pour détecter un resize)
        self._sidebar_built_size: tuple[int, int] = (0, 0)
        self._status_bg: pygame.Surface | None = None
        self._sidebar_hints: list[str] = []  # raccourcis inscrits dans la sidebar

        # Menu contextuel (clic droit sur tuile)
        self._context_menu_visible = False
        self._context_menu_tile: Tile | None = None
        self._context_menu_pos = (0, 0)
        self._context_menu_anchor_world: tuple[float, float] | None = None
        # [[cat_name, (header_x, header_y), [(btn, action_type, payload, cost)]]]
        self._context_categories: list = []
        # Liste plate pour update/hit-test : (btn, action_type, payload, cost)
        self._context_all_btns: list = []

        # Point de vue, et royaume propriétaire des ennemis placés (None : à créer)
        self.view_mode = ViewMode.PLAYER
        self._enemy_owner: int | None = None
        self.set_view_mode(ViewMode.PLAYER)
        self._listen()

    # --- Partie en cours et point de vue ---

    @property
    def game_engine(self) -> GameEngine:
        """Moteur de la partie affichée."""
        return self._game_engine

    @game_engine.setter
    def game_engine(self, engine: GameEngine) -> None:
        """Change de partie (nouvelle carte, chargement) en conservant le mode courant."""
        self._game_engine.on_action = None
        self._game_engine = engine
        self._listen()
        self.close_construction_menu()
        self.inventory_panel.reset()
        self.diplomacy.reset()
        self.characters.reset()
        self.victory_panel.close()
        self.help_panel.close()
        self.journal_panel.close()
        self.stats_screen.close()
        self.tutorial.stop()
        self.marches.reset()
        self._enemy_owner = None
        self.notifications.clear()
        self.cancel_end_turn_confirmation()
        self.renderer.clear_effects()
        self._apply_visibility()

    def _listen(self) -> None:
        """Fait animer et entendre les actions du moteur de la partie affichée."""
        engine, animator, audio = self._game_engine, self.renderer.animator, self.audio

        def show(action):
            animator.play(engine.state, action)
            audio.observe(engine.state, action)
            self.tutorial.observe(action)

        engine.on_action = show

    def set_view_mode(self, mode: ViewMode) -> None:
        """Passe en mode Joueur (FoW et TI actifs) ou Admin (vision complète)."""
        self.view_mode = mode
        in_player_mode = mode is ViewMode.PLAYER
        self.placement_button.set_active(False)
        self.placement_button_enn.set_active(False)
        self.toogle_fow_button.set_active(in_player_mode)
        self.toogle_TI_button.set_active(in_player_mode)
        self.view_mode_button.set_text(f"Mode : {mode.value} (F1)")
        self.close_construction_menu()
        self._apply_visibility()

    # --- Plusieurs joueurs humains ---

    def hand_over(self) -> None:
        """Cache la partie en attendant le joueur courant, et oublie ce que voyait le précédent.

        À appeler avant notify_round(), dont les annonces dépendent du nouveau joueur.
        """
        state = self.game_engine.state
        self.set_view_mode(ViewMode.PLAYER)  # ferme aussi le menu et vide les caches du rendu
        self.research_panel.close()
        self.inventory_panel.reset()
        self.diplomacy.reset()
        self.characters.reset()
        self.victory_panel.close()
        self.help_panel.close()
        self.journal_panel.close()
        self.marches.reset()
        self.notifications.clear()
        self.renderer.clear_effects()
        self.tooltip.update(None, 0)
        self.hovered_tile = self.selected_unit = None
        self.attackable_tiles = set()
        self._enemy_owner = None
        self._refresh_enemy_button()
        self.mark_dirty()
        self.handoff.show(state.get_kingdom(state.current_player), state.turn)

    def center_on_kingdom(self, window_w: int, window_h: int) -> None:
        """Centre la caméra sur la première ville du joueur courant, à défaut sur une unité."""
        state = self.game_engine.state
        player = state.current_player
        tile_ids = [city.center_tile_id for city in state.get_cities_by_owner(player)]
        tile_ids += [unit.tile_id for unit in state.units if unit.owner == player]
        if tile_ids:
            self.screen_width, self.screen_height = window_w, window_h
            self._center_on_tile(tile_ids[0], _KINGDOM_ZOOM)

    def _center_on_tile(self, tile_id: int, zoom: float) -> None:
        """Place une tuile au centre de la zone de carte."""
        size = self.screen_width, self.screen_height
        tile_size = compute_tile_size(*size, self.game_engine.state.map)
        x, y = self.game_engine.state.map.tiles[tile_id].center
        self.camera.center_on(x * tile_size, y * tile_size, *size, zoom)

    def notify_round(self) -> None:
        """Annonce au joueur courant ce que le dernier round lui a apporté."""
        self.notify_completed_research()
        self.notify_events()
        self.notify_eliminations()
        self.diplomacy.notify_round()
        self.notify_losses()

    def map_area(self) -> pygame.Rect:
        """Zone de l'écran où se voit la carte."""
        return pygame.Rect(gc.SIDEBAR_WIDTH, 0, self.screen_width - gc.SIDEBAR_WIDTH,
                           self.screen_height - gc.STATUS_H)

    def confirm_end_turn(self) -> bool:
        """Indique si le tour peut finir, ou demande d'abord au joueur de confirmer un oubli."""
        warning = "" if self._end_turn_warning else self._forgotten_actions()
        self.cancel_end_turn_confirmation()
        if warning:
            self._end_turn_warning = warning
            self.next_turn_button.set_text("Confirmer")
        return not warning

    def _forgotten_actions(self) -> str:
        """Ce que le joueur courant a pu oublier avant de finir son tour, vide si rien."""
        state = self.game_engine.state
        kingdom = state.get_kingdom(state.current_player)
        if state.phase is not TurnPhase.PLAYER_TURN or kingdom is None or kingdom.is_ai:
            return ""
        reasons = []
        no_research = kingdom.current_research is None and Research.available(kingdom)
        if no_research:
            reasons.append("aucune recherche en cours")
        colons = len(self.idle_colons())
        if colons:
            reasons.append("un colon n'a pas bougé" if colons == 1
                           else f"{colons} colons n'ont pas bougé")
        offers = self.diplomacy.pending()
        if offers:
            reasons.append("une offre attend votre réponse" if offers == 1
                           else f"{offers} offres attendent votre réponse")
        if not reasons:
            return ""
        text = " et ".join(reasons)
        advice = "Espace pour confirmer."
        if offers and len(reasons) == 1:
            advice = f"P pour répondre, {advice}"
        if no_research and not colons:
            choose = "Cliquez une carte" if self.research_panel.visible else "T pour choisir"
            advice = f"{choose}, {advice}"
        return f"{text[0].upper()}{text[1:]}. {advice}"

    def idle_colons(self) -> list[Unit]:
        """Colons du joueur courant qui n'ont pas bougé ce tour et peuvent encore le faire."""
        state = self.game_engine.state
        return [
            unit for unit in state.units
            if unit.unit_type == UnitType.COLON and unit.owner == state.current_player
            and unit.can_move() and not self.game_engine.orders.is_marching(unit)
            and Movement.get_reachable_tiles(state, unit)
        ]

    def show_tile(self, tile_id: int) -> None:
        """Centre la caméra sur une tuile si elle est hors de l'écran, sans changer le zoom."""
        x, y = self.game_engine.state.map.tiles[tile_id].center
        size = compute_tile_size(self.screen_width, self.screen_height, self.game_engine.state.map)
        camera = self.camera
        area = pygame.Rect(gc.SIDEBAR_WIDTH, 0, self.screen_width - gc.SIDEBAR_WIDTH,
                           self.screen_height - gc.STATUS_H)
        if not area.collidepoint(
            world_to_screen(x * size, y * size, camera.x, camera.y, camera.zoom)
        ):
            camera.center_on(
                x * size, y * size, self.screen_width, self.screen_height, camera.zoom
            )

    def cancel_end_turn_confirmation(self) -> bool:
        """Oublie une demande de confirmation quand le joueur agit autrement. False sans demande."""
        warned = bool(self._end_turn_warning)
        if warned:
            self._end_turn_warning = ""
            self.next_turn_button.set_text("Fin du tour")
        return warned

    def notify_losses(self) -> None:
        """Annonce en une fois, par cause, les pertes que le joueur courant n'a pas encore lues."""
        engine = self.game_engine
        for text, level in loss_summaries(engine.take_losses(engine.state.current_player)):
            self.notifications.push(text, level)

    def notify_eliminations(self) -> None:
        """Annonce les joueurs humains éliminés, dont le tour est désormais sauté."""
        state = self.game_engine.state
        if len(state.human_ids) > 1:  # seul, l'écran de fin s'en charge
            for kingdom_id in self.game_engine.last_eliminated:
                self.notifications.push(
                    f"{state.get_kingdom(kingdom_id).name} est éliminé", "danger"
                )

    def notify_completed_research(self) -> None:
        """Annonce les technologies que le joueur vient de terminer."""
        state = self.game_engine.state
        for kingdom_id, tech_id in self.game_engine.last_completed_research:
            if kingdom_id == state.current_player:
                tech = TECH_TREE[tech_id]
                text = f"Technologie acquise : {tech.name} ({tech.description})"
                following = TECH_TREE.get(state.get_kingdom(kingdom_id).current_research)
                if following is not None:
                    text += f". Recherche suivante : {following.name}"
                self.notifications.push(text, "success")

    def notify_events(self) -> None:
        """Annonce les événements du dernier round que le joueur subit ou peut voir."""
        for event in visible_events(self.game_engine.state, self.game_engine.last_events):
            text = f"{event.title} : {event.description}"
            city = self._troubled_city()
            if event.kind == UNREST and city is not None:
                text += f" Prix : {appease_cost(self.game_engine.state, city)['gold']} or."
            self.notifications.push(text, event.level)
        self.renderer.events.announce(self.game_engine.state, self.game_engine.last_events)

    def _apply_visibility(self) -> None:
        """Reporte l'état des bascules FoW/TI sur la partie et force un nouveau rendu."""
        state = self.game_engine.state
        state.use_fow = self.toogle_fow_button.is_active
        state.use_ti = self.toogle_TI_button.is_active
        state.update_fow()
        self.renderer.animator.clear()  # ce qui était visible ne l'est peut-être plus
        self._refresh_enemy_button()
        self.renderer.clear_cache()

    def can_control(self, owner: int) -> bool:
        """Indique si le mode courant permet de jouer les unités de ce royaume."""
        return can_control(self.view_mode, owner, self.game_engine.state.current_player)

    def _refresh_enemy_button(self) -> None:
        """Affiche le royaume qui recevra les ennemis placés."""
        state = self.game_engine.state
        if state.get_kingdom(self._enemy_owner) is None:
            self._enemy_owner = next_enemy_id(state, None)
        kingdom = state.get_kingdom(self._enemy_owner)
        self.enemy_kingdom_button.set_text(f"Pour : {kingdom.name}" if kingdom else "Pour : nouveau royaume")

    def get_placement_owner(self) -> int | None:
        """Royaume qui reçoit l'unité à placer, ou None si aucun placement n'est actif.

        Crée un royaume ennemi si l'on place un ennemi alors qu'il n'en existe aucun.
        """
        state = self.game_engine.state
        if self.placement_button.is_active:
            return state.current_player
        if self.placement_button_enn.is_active:
            self._enemy_owner = ensure_enemy_kingdom(state, self._enemy_owner)
            self._refresh_enemy_button()
            return self._enemy_owner
        return None

    def is_placing(self) -> bool:
        """Un clic sur la carte pose une unité (mode Admin)."""
        return self.placement_button.is_active or self.placement_button_enn.is_active

    def _sidebar_buttons(self) -> list:
        """Boutons de la sidebar disponibles dans le mode courant."""
        buttons = [self.inventory_button, self.research_button, self.view_mode_button]
        return buttons + self._admin_buttons if self.view_mode is ViewMode.ADMIN else buttons

    def load_resource_images(self):
        """
        Charge les images depuis le dossier img/ basé sur les noms des ressources.
        Author : Victor"""
        for res_name in RESOURCE_COLORS:
            sprite = load_image(f"resources/{res_name}1", res_name)
            self.resource_images[res_name] = pygame.transform.scale_by(sprite, _RES_ICON_SCALE)

    def mark_dirty(self):
        """
        Invalide la surface cachée de la sidebar. À appeler après un changement
        d'état (fin de tour, resize fenêtre) pour forcer un rebuild au prochain draw.
        Author : Victor
        """
        self._sidebar_dirty = True

    # Mise à jour
    def update_positions(self, screen_width, screen_height):
        """
        Met à jour les positions des boutons en fonction de la taille de l'écran
        Author : Victor
        """
        self.screen_width = screen_width
        self.screen_height = screen_height

        sw, sh = screen_width, screen_height

        # Boutons dans la sidebar
        btn_x = _SIDE_BTN_X
        self.inventory_button.set_position(btn_x, _INVENTORY_BTN_Y)
        self.research_button.set_position(btn_x, self._resource_section_end() + 8)
        self.view_mode_button.set_position(btn_x, self._sidebar_action_y(0))
        self.placement_button.set_position(btn_x, self._sidebar_action_y(1))
        self.placement_button_enn.set_position(btn_x, self._sidebar_action_y(2))
        self.enemy_kingdom_button.set_position(btn_x, self._sidebar_action_y(3))
        self.toogle_fow_button.set_position(btn_x, self._sidebar_action_y(4))
        self.toogle_TI_button.set_position(
            self.toogle_fow_button.rect.right + _SIDE_BTN_GAP, self._sidebar_action_y(4)
        )

        self.research_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.inventory_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.city_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.diplomacy.panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.victory_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.help_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.journal_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.diplomacy_button.rect.topright = sw - 12, self._turn_indicator_rect().bottom + 6

        self.victory_button.rect.topright = sw - 12, self.diplomacy_button.rect.bottom + 6

        self.characters.panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.character_button.rect.topright = sw - 12, self.victory_button.rect.bottom + 6

        self.stats_button.rect.topright = sw - 12, self.character_button.rect.bottom + 6
        above = self.stats_button if self.stats_available else self.character_button
        self.unrest_button.rect.topright = sw - 12, above.rect.bottom + 6

        # Fin du tour, bas droite
        self.next_turn_button.set_position(
            sw - self.next_turn_button.rect.width - 12,
            sh - self.next_turn_button.rect.height - 12 - gc.STATUS_H,
        )

        # Menu pause, bas droite, au-dessus
        self.quit_button.set_position(
            sw - self.quit_button.rect.width - 12,
            sh
            - self.next_turn_button.rect.height
            - self.quit_button.rect.height
            - 20
            - gc.STATUS_H,
        )
        self.help_button.rect.topright = self.quit_button.rect.x - 42, self.quit_button.rect.y

        # La place du bouton des villes troublées reste réservée, qu'il soit affiché ou non
        self.minimap.layout(sw - 12, self.unrest_button.rect.bottom, self.quit_button.rect.top)

    def _sidebar_action_y(self, index):
        """
        Y pour les boutons d'action dans la sidebar.
        Author : Victor
        """
        base_y = self._resource_section_end() + 8 + _RESEARCH_BTN_H + 5
        return base_y + index * _SIDE_BTN_PITCH

    def _resource_section_end(self):
        """
        Y de fin de la section ressources (pour positionner les boutons en dessous).
        Author : Victor
        """
        n = len(self._get_resources())
        return _RESOURCES_Y + n * _RESOURCE_PITCH

    def _get_resources(self):
        """
        Retourne le dict des ressources du joueur courant.
        Author : Victor
        """
        return self.game_engine.state.player_resources.get(
            self.game_engine.state.current_player, {}
        )

    def update(self, mouse_pos, dt):
        """Author : Victor"""
        # Mettre à jour les positions
        self.update_positions(self.screen_width, self.screen_height)

        # Ce que le menu contextuel recouvre ne réagit pas à la souris
        below = (-1, -1) if self.menu_covers(mouse_pos) else mouse_pos

        # Mettre à jour les boutons
        for button in self._sidebar_buttons():
            button.update(below, dt)
        self.next_turn_button.update(below, dt)
        self.quit_button.update(below, dt)
        self.help_button.update(below, dt)
        self.diplomacy.notify()  # rencontres et reconnaissances survenues pendant le tour
        self.notify_losses()
        self.diplomacy_button.set_text(self.diplomacy.button_label())
        self.diplomacy_button.primary = self.diplomacy.pending() > 0
        self.diplomacy_button.update(below, dt)
        self.diplomacy.dialog.update(mouse_pos, dt)
        self.victory_button.update(below, dt)
        self.character_button.set_text(self.characters.button_label())
        self.character_button.primary = self.characters.has_proposals()
        self.character_button.update(below, dt)
        self.stats_button.update(below, dt)
        self.unrest_button.update(below, dt)

        # Mettre à jour les boutons du menu contextuel
        if self._context_menu_visible:
            if self._context_menu_anchor_world is not None:
                self._update_context_buttons_pos()
            for btn, _, _, _ in self._context_all_btns:
                btn.update(mouse_pos, dt)

        self.marches.update(dt)
        self.marches.update_buttons(below, dt)
        self.tooltip.update(self._tooltip_key(mouse_pos), dt)
        self.notifications.update(dt)
        self.tutorial.update(below, dt)

        # Pulse bouton fin de tour
        self._pulse_t += dt * 2.0

    # Dessin
    def draw(self, screen, selected_unit_type, mouse_pos, with_menu=True):
        """Author : Victor, completed by Xavier

        Args:
            with_menu: False si l'appelant dessine lui-même le menu contextuel (draw_menu),
                après ce qu'il ajoute par-dessus l'interface
        """
        cw = int(self._sidebar_cur_w)
        sw, sh = self.screen_width, self.screen_height
        screen.set_clip(self.map_area())
        self.characters.draw_map(screen)
        self.marches.draw_map(screen)
        screen.set_clip(None)
        self.tutorial.draw_map(screen)

        # --- Sidebar : rebuild uniquement si dirty ou resize ---
        hints = status_hints(self.view_mode, unit_label(selected_unit_type))
        side_hints = hints if self._hints_top(len(hints)) is not None else []
        if (self._sidebar_dirty or self._sidebar_built_size != (cw, sh)
                or self._sidebar_hints != side_hints):
            self._sidebar_hints = side_hints
            self._rebuild_sidebar_bg(cw, sh)
        screen.blit(self._sidebar_bg_sf, (0, 0))

        # --- Status bar : toujours redessinée (contient fps, tuile survolée) ---
        # Aucune allocation SRCALPHA dedans, le coût est négligeable.
        self._draw_status_bar(screen, cw, sw, sh, [] if side_hints else hints)

        # --- Éléments dynamiques dessinés par-dessus ---
        # Indicateur de tour (pulse animé)
        self._draw_turn_indicator(screen)

        # Boutons : hover + active state changent à chaque frame
        for button in self._sidebar_buttons():
            if button is self.research_button:
                self._draw_research_button(screen)
            else:
                button.draw(screen)
        self.next_turn_button.draw(screen)
        self.quit_button.draw(screen)
        self.help_button.draw(screen)
        self.diplomacy_button.draw(screen)
        self.victory_button.draw(screen)
        self.character_button.draw(screen)
        if self.stats_available:
            self.stats_button.draw(screen)
        self._draw_unrest_button(screen)
        self.minimap.draw(screen)
        self.marches.draw(screen)

        # Inventaire d'une ville, tant que le joueur la possède
        city = self.city_panel.city
        state = self.game_engine.state
        if city is not None:
            governor = state.roster.of_city(city.id)
            self.city_panel.governor = None if governor is None else governor.name
        if city is not None and (city not in state.cities or city.owner != state.current_player):
            self.city_panel.close()
        self.city_panel.draw(screen, mouse_pos, self._draw_cost)

        # Arbre des technologies, par-dessus la carte et ses boutons
        self.research_panel.draw(screen, self.game_engine.state, mouse_pos)
        self.inventory_panel.draw(screen, self.game_engine.state, mouse_pos, self._draw_cost)
        self.diplomacy.panel.draw(screen, self.game_engine.state, mouse_pos)
        self.victory_panel.draw(screen, self.game_engine.state, mouse_pos)
        self.characters.panel.draw(screen, self.game_engine, mouse_pos)
        self.help_panel.draw(screen, mouse_pos)
        state = self.game_engine.state
        self.journal_panel.draw(screen, state.journal.of(state.current_player), mouse_pos)
        self.tutorial.draw(screen)

        # Notifications, en haut de la carte, à gauche de l'indicateur de tour
        bounds = (cw + 12, 12, self._turn_indicator_rect().left - 12, sh - gc.STATUS_H - 12)
        taken = self.characters.draw_banner(screen, bounds)
        self.notifications.draw(screen, self.tutorial.message_bounds(
            (bounds[0], bounds[1] + taken, *bounds[2:])
        ))

        if self.diplomacy.dialog.visible:
            self.diplomacy.dialog.draw(screen)
            return

        if self._context_menu_visible:
            if with_menu:
                self.draw_menu(screen, mouse_pos)
        else:
            self._draw_tooltip(screen, mouse_pos)

    def draw_menu(self, screen, mouse_pos) -> None:
        """Menu contextuel et son infobulle, au-dessus de tout le reste de l'interface."""
        if not self._context_menu_visible or self.diplomacy.dialog.visible:
            return
        self._draw_context_menu(screen)
        self.tutorial.draw_menu_frame(screen)
        self._draw_tooltip(screen, mouse_pos)

    def _draw_tooltip(self, screen, mouse_pos) -> None:
        sw, sh = self.screen_width, self.screen_height
        if self.tooltip.visible:
            bounds = (4, 4, sw - 4, sh - gc.STATUS_H - 4)
            sections = self._tooltip_sections(mouse_pos)
            menu = self._get_context_menu_rect() if self._context_menu_visible else None
            avoid_x = (menu.left, menu.right) if menu else None  # laisser le menu lisible
            avoid_x = self.research_panel.tooltip_span(mouse_pos) or avoid_x
            self.tooltip.draw(screen, mouse_pos, sections, bounds, avoid_x)

    # --- Infobulles ---

    def _hovered_menu_entry(self, mouse_pos):
        """Entrée du menu contextuel sous la souris, ou None."""
        if not self._context_menu_visible:
            return None
        return next((e for e in self._context_all_btns if e[0].rect.collidepoint(mouse_pos)), None)

    def _tooltip_key(self, mouse_pos):
        """Identifie l'élément survolé qui a une infobulle, ou None."""
        entry = self._hovered_menu_entry(mouse_pos)
        if entry is not None:
            return ("menu", self._context_menu_tile.id, entry[0].text)
        tech_id = self.research_panel.tech_at(mouse_pos)
        if tech_id is not None:
            kingdom = self.game_engine.state.get_kingdom(self.game_engine.state.current_player)
            return ("tech", tech_id, self.research_panel.action_at(kingdom, mouse_pos))
        zone = self.inventory_panel.zone_at(mouse_pos)
        if zone is not None:
            return ("inventory", zone)
        zone = self.diplomacy.panel.zone_at(mouse_pos)
        if zone is not None:
            return ("diplomacy", zone)
        if not self._context_menu_visible and self.marches.formation_at(mouse_pos):
            return ("phalanx",)
        # Ne pas masquer le menu ouvert avec l'infobulle des tuiles voisines
        if self._context_menu_visible or self.map_mouse.active or self.is_mouse_over_ui(mouse_pos):
            return None
        return ("tile", self.hovered_tile.id) if self.hovered_tile else None

    def _tooltip_sections(self, mouse_pos) -> list:
        """Contenu de l'infobulle de l'élément survolé."""
        entry = self._hovered_menu_entry(mouse_pos)
        if entry is not None:
            btn, action_type, payload, cost = entry
            extra = ()
            if action_type == "buy_unit" and payload in UNIT_CLASS_MAP:
                extra = unit_class_lines(UNIT_CLASS_MAP[payload])
            elif action_type == "build":
                extra = construction_lines(
                    self.game_engine.state,
                    CONSTRUCTION_CLASSES[payload],
                    self._context_menu_tile,
                )
            if action_type == "found_city":
                _, error = payload
                text, color = (error, C_RED) if error else ("Le colon devient une ville", C_TEXT)
                return [TooltipSection(btn.text, ((text, color),))]
            if action_type == "disband":
                return [self.disband.tooltip(payload)]
            if action_type == "phalanx":
                return [self.formation.tooltip(payload)]
            if action_type == "appease":
                extra = ((unrest_title(self.game_engine.state, payload), C_RED),
                         (loss_text(self.game_engine.state, payload), C_TEXT))
            if not cost:
                return [TooltipSection(btn.text, (("Inventaire, conversion en or et entrepôt", C_TEXT),))]
            stock = self._paying_stock(action_type, payload)
            if isinstance(stock, Network):
                extra = (*extra, (payer_label(stock, cost), C_TEXT_DIM))
            return [cost_section(btn.text, cost, stock, extra)]
        state = self.game_engine.state
        tech_id = self.research_panel.tech_at(mouse_pos)
        if tech_id is not None:
            kingdom = state.get_kingdom(state.current_player)
            action = self.research_panel.action_at(kingdom, mouse_pos)
            return [technology_section(state, kingdom, TECH_TREE[tech_id], action)]
        if self.inventory_panel.contains(mouse_pos):
            return self.inventory_panel.tooltip(mouse_pos)
        if self.diplomacy.panel.contains(mouse_pos):
            return self.diplomacy.panel.tooltip(mouse_pos)
        soldiers = self.marches.formation_at(mouse_pos)
        if soldiers:
            return [self.formation.tooltip(soldiers)]
        if self.hovered_tile is None:
            return []
        sections = self.marches.tooltip()
        sections += hover_sections(
            state,
            self.hovered_tile,
            self.view_mode,
            self.selected_unit,
            is_out_of_supply=lambda unit: self.renderer.is_out_of_supply(state, unit),
        )
        sections += self.characters.tooltip(self.hovered_tile)
        sections += control_sections(state, self.hovered_tile, self.selected_unit)
        if self.selected_unit is not None and (
            self.hovered_tile.id in self.attackable_tiles
            or self.diplomacy.peaceful_target(self.selected_unit, self.hovered_tile) is not None
        ):
            sections += attack_sections(state, self.selected_unit, self.hovered_tile)
        return sections

    # --- Builders de surfaces cachées ---

    def _rebuild_sidebar_bg(self, cw: int, sh: int):
        """
        Reconstruit la surface de fond de la sidebar (sans les boutons).
        Author : Victor
        """
        sf = pygame.Surface((cw, sh))
        self._draw_sidebar(sf, cw, sh)
        self._sidebar_bg_sf = sf
        self._sidebar_dirty = False
        self._sidebar_built_size = (cw, sh)

    #  Context menu builders

    def _build_context_menu(self, tile: Tile, pos: tuple) -> None:
        """
        Construit le menu contextuel (toutes catégories) pour une tuile.
        Author : Victor
        """
        # Ce que le joueur sait de la tuile : une ville bâtie hors de vue ne change pas le menu
        state = known_state(self.game_engine.state)
        seen_tile = state.map.tiles[tile.id]
        player = state.current_player
        owning_city = self._get_city_owning_tile(tile.id)
        owned_by_player = owning_city is not None and owning_city.owner == player
        owned_by_nobody = owning_city is None

        raw_cats = []  # [(name, [(action, payload, cost, label)])]
        colon = self.colon_at(tile)
        if colon is not None:
            error = self.game_engine.found_city_error(tile.id)
            raw_cats.append(("Colon", [("found_city", (colon, error), None, "Fonder une ville")]))
        if owned_by_player:
            label = f"Gérer {owning_city.name}"
            opts = [("manage_city", owning_city, None, label)]
            cost = appease_cost(state, owning_city)
            if cost is not None:
                opts.append(("appease", owning_city, cost, "Apaiser la ville"))
            raw_cats.append(("Ville", opts))
        if tile.biome != Biome.WATER and (owned_by_player or owned_by_nobody):
            opts = self._construction_options(seen_tile)
            if opts:
                raw_cats.append(("Construction", opts))
        # Une tuile occupée n'accueille pas de recrue (une unité cachée n'est pas trahie)
        if not visible_units(state, tile) and self.game_engine.can_recruit_at(tile.id, player):
            opts = self._buy_unit_options(tile)
            if opts:
                raw_cats.append(("Unités", opts))
        if owned_by_nobody:
            adj_city = self._get_adjacent_player_city(tile.id)
            if adj_city is not None and tile.biome != Biome.WATER:
                opts = self._buy_tile_option(tile, adj_city)
                if opts:
                    raw_cats.append(("Territoire", opts))

        units = self.disband.candidates(visible_units(state, tile))
        if units:
            opts = [("disband", units, None, "Démobiliser")]
            soldiers = self.formation.candidates(units)
            if soldiers:
                opts.insert(0, ("phalanx", soldiers, None, "Former une phalange"))
            raw_cats.append(("Armée", opts))

        self._context_menu_tile = tile
        self._context_menu_pos = pos
        self._context_categories = []
        self._context_all_btns = []
        if not raw_cats:
            return

        btn_w = _CTX_WIDTH - 2 * _CTX_INNER_PAD
        for cat_name, items_data in raw_cats:
            btns = []
            for action_type, payload, cost, label in items_data:
                btn = Button(
                    x=0,
                    y=0,
                    width=btn_w,
                    height=_CTX_ITEM_H,
                    text=label,
                    is_toggleable=False,
                )
                entry = (btn, action_type, payload, cost)
                btns.append(entry)
                self._context_all_btns.append(entry)
            self._context_categories.append([cat_name, (0, 0), btns])
        self._layout_context_menu()

    def colon_at(self, tile: Tile) -> Unit | None:
        """Colon de la tuile que l'on peut faire agir, de préférence celui qui est sélectionné."""
        colons = [
            unit for unit in visible_units(self.game_engine.state, tile)
            if unit.unit_type == UnitType.COLON and self.can_control(unit.owner)
        ]
        return self.selected_unit if self.selected_unit in colons else next(iter(colons), None)

    def _get_city_owning_tile(self, tile_id: int):
        """Retourne la ville dont tile_id fait partie du territoire connu, ou None."""
        for city in known_state(self.game_engine.state).cities:
            if tile_id in city.tile_ids:
                return city
        return None

    def _get_adjacent_player_city(self, tile_id: int):
        """
        Retourne la ville du joueur courant qui peut annexer tile_id, ou None.

        Author : Victor
        """
        player = self.game_engine.state.current_player
        tile = self.game_engine.state.map.tiles.get(tile_id)
        if tile is None:
            return None
        map_ = self.game_engine.state.map
        radius = extension_radius(self.game_engine.state, player)
        return next((
            city for city in self.game_engine.state.get_cities_by_owner(player)
            if tile.neighbors & city.tile_ids
            and map_.dist(city.center_tile_id, tile_id) <= radius
        ), None)

    def _construction_options(self, tile: Tile) -> list:
        """Constructions autorisées par le moteur sur la tuile."""
        names = {cls: name for name, cls in CONSTRUCTION_CLASSES.items()}
        tile = known_state(self.game_engine.state).map.tiles[tile.id]
        coastal = is_coastal(tile, self.game_engine.state.map.tiles)
        return [
            ("build", names[cls], cls.COST, names[cls])
            for cls in available_constructions(tile, self._get_city_owning_tile(tile.id), coastal)
        ]

    def _buy_unit_options(self, tile: Tile) -> list:
        """Unités achetables sur la tuile : navales ou volantes sur l'eau, terrestres ailleurs.

        Author : Victor"""
        affinity = "WATER_AFFINITY" if tile.is_water() else "LAND_AFFINITY"
        return [
            ("buy_unit", unit_type, cost, label)
            for unit_type, label, cost in _UNIT_BUY_OPTIONS
            if getattr(UNIT_CLASS_MAP[unit_type], affinity)
        ]

    def _buy_tile_option(self, tile: Tile, city) -> list:
        """Author : Victor"""
        return [("buy_tile", (tile.id, city), _TILE_BUY_COST, "Annexer cette tuile")]

    @staticmethod
    def _context_column_height(categories: list) -> int:
        """Hauteur d'une colonne du menu contenant ces catégories, marges comprises."""
        gaps = (len(categories) - 1) * (_CTX_CAT_GAP * 2 + 1)
        items = sum(
            _CTX_HEADER_H + _CTX_ITEM_GAP + len(cat[2]) * (_CTX_ITEM_H + _CTX_ITEM_GAP)
            for cat in categories
        )
        return 2 * _CTX_OUTER_PAD + gaps + items

    def _context_columns(self) -> list[list]:
        """Répartit les catégories dans l'ordre, en changeant de colonne quand l'une est pleine."""
        available = self.screen_height - gc.STATUS_H - 2 * _CTX_SCREEN_MARGIN
        columns = [[]]
        for category in self._context_categories:
            if columns[-1] and self._context_column_height([*columns[-1], category]) > available:
                columns.append([])
            columns[-1].append(category)
        return columns

    def _context_menu_size(self) -> tuple[int, int]:
        """Dimensions (largeur, hauteur) du menu contextuel."""
        columns = self._context_columns()
        return len(columns) * _CTX_WIDTH, max(map(self._context_column_height, columns))

    def _layout_context_menu(self) -> None:
        """Place les bandeaux et les boutons du menu à partir de sa position courante."""
        for i, categories in enumerate(self._context_columns()):
            x = self._context_menu_pos[0] + i * _CTX_WIDTH
            y = self._context_menu_pos[1] + _CTX_OUTER_PAD
            for cat in categories:
                cat[1] = (x, y)
                y += _CTX_HEADER_H + _CTX_ITEM_GAP
                for entry in cat[2]:
                    entry[0].set_position(x + _CTX_INNER_PAD, y)
                    y += _CTX_ITEM_H + _CTX_ITEM_GAP
                y += _CTX_CAT_GAP * 2 + 1

    def menu_rect(self) -> pygame.Rect | None:
        """Emprise du menu contextuel s'il est ouvert."""
        return self._get_context_menu_rect() if self._context_menu_visible else None

    def menu_covers(self, pos) -> bool:
        """Le point est sur le menu contextuel ouvert, qui passe avant tout ce qu'il recouvre."""
        rect = self.menu_rect()
        return rect is not None and rect.collidepoint(pos)

    def menu_entry_rect(self, is_wanted) -> pygame.Rect | None:
        """Bouton du menu ouvert pour lequel is_wanted(action, contenu) est vrai, ou None."""
        entries = self._context_all_btns if self._context_menu_visible else ()
        return next((btn.rect for btn, action, payload, _ in entries if is_wanted(action, payload)),
                    None)

    def _get_context_menu_rect(self) -> pygame.Rect | None:
        """Author : Victor"""
        if not self._context_categories:
            return None
        return pygame.Rect(self._context_menu_pos, self._context_menu_size())

    def _compute_menu_screen_pos(self) -> tuple[int, int]:
        """Author : Victor"""
        assert self._context_menu_anchor_world is not None
        wx, wy = self._context_menu_anchor_world
        sx, sy = world_to_screen(wx, wy, self.camera.x, self.camera.y, self.camera.zoom)
        sx += 12
        sy += 12
        w, h = self._context_menu_size()
        margin = _CTX_SCREEN_MARGIN
        sx = max(gc.SIDEBAR_WIDTH + margin, min(sx, self.screen_width - w - margin))
        sy = max(margin, min(sy, self.screen_height - gc.STATUS_H - h - margin))
        return (sx, sy)

    def _update_context_buttons_pos(self) -> None:
        """Author : Victor"""
        self._context_menu_pos = self._compute_menu_screen_pos()
        self._layout_context_menu()

    def close_construction_menu(self):
        """Author : Victor"""
        self._context_menu_visible = False
        self._context_menu_anchor_world = None

    #  Sidebar (dessinée sur la surface en cache)
    def _draw_sidebar(self, screen, cw, sh):
        """Author : Victor"""
        wood(screen, pygame.Rect(0, 0, cw, sh), planks=True)
        rail(screen, pygame.Rect(cw - RAIL, 0, RAIL, sh))
        self._draw_player_header(screen, cw)
        self._draw_resource_section(screen, cw)
        self._draw_sidebar_hints(screen, cw)

    def _draw_context_menu(self, screen) -> None:
        """
        Dessine le menu contextuel multi-catégories.
        Author : Victor
        """
        if not self._context_menu_visible or not self._context_categories:
            return

        _draw_panel(screen, self._get_context_menu_rect(), bg=C_PANEL_BG2)

        for cat_name, (header_x, header_y), btns in self._context_categories:
            heading(screen, cat_name, header_x + _CTX_INNER_PAD, header_y + _CTX_HEADER_H // 2,
                    header_x + _CTX_WIDTH - _CTX_INNER_PAD)

            # Items : illustration à gauche, nom et prix à droite
            for btn, action_type, payload, cost in btns:
                stock = self._paying_stock(action_type, payload) if cost else {}
                btn.muted = (self._is_refused(action_type, payload)
                             or bool(cost and missing_resources(cost, stock)))
                face, color = btn.draw_face(screen)
                icon = self._menu_icon(action_type, payload)
                screen.blit(icon, icon.get_rect(center=(face.x + _CTX_ICON_W // 2, face.centery)))
                area = pygame.Rect(face.x + _CTX_ICON_W, face.y,
                                   face.width - _CTX_ICON_W - 4, face.height)
                y = face.y + 11 if cost else face.centery
                draw_text(screen, btn.text, color, max_width=area.width, midleft=(area.x, y))
                if cost:
                    self._draw_cost(screen, area, cost, stock, centered=False)

    def _is_refused(self, action_type, payload) -> bool:
        """Entrée du menu que les règles interdisent ici ; son infobulle dit pourquoi."""
        if action_type == "found_city":
            return payload[1] is not None
        desk = {"disband": self.disband, "phalanx": self.formation}.get(action_type)
        return desk is not None and desk.refusal(payload) is not None

    def _menu_icon(self, action_type, payload):
        """Illustration d'une entrée du menu, à la couleur du royaume qui agit."""
        state = self.game_engine.state
        by_unit = action_type in ("found_city", "disband", "phalanx")
        owner = payload[0].owner if by_unit else state.current_player
        color = tuple(self.renderer.get_owner_color(state, owner))
        if action_type == "buy_tile":
            return glyph("flag", color, 2)
        if action_type == "appease":
            return glyph("peace", C_GOLD, 2)
        if action_type == "build" and payload not in BUILDING_SPRITES:
            return glyph("road", C_TEXT_DIM, 2)
        if action_type in ("buy_unit", "disband", "phalanx"):
            name = {"buy_unit": payload, "phalanx": UnitType.PHALANX}.get(action_type)
            name = (name or payload[0].unit_type).name
            sprite = UNIT_SPRITES.get(name, f"units/{name}")
        else:
            name = payload if action_type == "build" else "Ville"
            sprite = BUILDING_SPRITES.get(name, "buildings/ville1")
        image = team_image(sprite, name, color)
        image = image.subsurface(image.get_bounding_rect())
        if image.get_height() * 2 <= _CTX_ICON_MAX_H and image.get_width() * 2 <= _CTX_ICON_W:
            image = pygame.transform.scale_by(image, 2)
        return image

    def _paying_stock(self, action_type, payload):
        """Inventaire commun (Network) qui paierait une entrée du menu, ou la bourse de départ."""
        state = self.game_engine.state
        if action_type == "buy_tile":
            return network_of(state, payload[1])
        if action_type == "appease":
            return network_of(state, payload)
        network = self.game_engine.paying_network(self._context_menu_tile.id, state.current_player)
        return self._get_resources() if network is None else network

    def _draw_cost(self, screen, rect, cost, stock, centered=True):
        """Écrit un prix au bas d'un bouton ; ce qui manque est encadré, en plus d'être rouge."""
        missing = missing_resources(cost, stock)
        parts = [(name, load_image(f"resources/{name}1", name), str(amount))
                 for name, amount in cost.items()]
        width = sum(icon.get_width() + 5 + text_width(amount) for _, icon, amount in parts)
        width += 10 * (len(parts) - 1)
        x, y = rect.centerx - width // 2 if centered else rect.x, rect.bottom - 11
        for name, icon, amount in parts:
            screen.blit(icon, icon.get_rect(midleft=(x, y)))
            x += icon.get_width() + 5
            if name in missing:
                box = pygame.Rect(x - 3, y - 7, text_width(amount) + 6, 15)
                pygame.draw.rect(screen, SHADOW, box)
                pygame.draw.rect(screen, C_RED, box, 1)
            x = draw_text(screen, amount, C_RED if name in missing else C_TEXT,
                          midleft=(x, y)).right + 10

    def _draw_player_header(self, screen, cw):
        """Bannière du royaume courant : son nom, son joueur et le tour. Author : Victor"""
        state = self.game_engine.state
        kingdom = state.get_kingdom(state.current_player)
        number = f"Joueur {state.current_player + 1}"
        name, color = (kingdom.name, kingdom.color) if kingdom else (number, C_BORDER_LIT)
        area = banner(screen, pygame.Rect(6, 6, cw - RAIL - 12, _BANNER_H), color)
        ink = text_on(color)
        role = HEADING if text_width(name, HEADING) <= area.width else TEXT
        draw_text(screen, name, ink, role, area.width, center=(area.centerx, area.y + 12))
        details = [number, f"Tour {state.turn}"] if name != number else [f"Tour {state.turn}"]
        draw_text(screen, " · ".join(details), ink, midtop=(area.centerx, area.y + 22))

    def _draw_resource_section(self, screen, cw):
        """Author : Victor"""
        right = cw - RAIL - _SIDE_BTN_X
        y = _RESOURCES_Y
        for name, amount in self._get_resources().items():
            self._draw_resource_row(screen, right, name, amount, y)
            y += _RESOURCE_PITCH

    def _draw_resource_row(self, screen, right, name, real, y):
        """Icône, nom, quantité sur capacité, et remplissage en jauge. Author : Victor"""
        icon = self.resource_images.get(name)
        if icon is not None:
            screen.blit(icon, icon.get_rect(center=(_SIDE_BTN_X + 11, y + 15)))
        left = _SIDE_BTN_X + 28
        limit = self._get_resources().capacity(name)
        color = C_TEXT_BRIGHT if real >= 0 else C_RED
        x = right
        if limit:  # nul tant que le royaume n'a pas de ville
            x = draw_text(screen, f"/{limit}", C_TEXT_DIM, midright=(right, y + 12)).left - 1
            if real >= limit:
                color = C_GOLD
            gauge(screen, pygame.Rect(left, y + 22, right - left, 8), real / limit,
                  RESOURCE_COLORS.get(name, C_BORDER_LIT))
        value = f"{real:g}"
        # Un grand nombre passe en petits caractères plutôt que de toucher le nom
        label = resource_label(name)
        roomy = left + text_width(label) + 6 + text_width(value, HEADING) <= x
        x = draw_text(screen, value, color, HEADING if roomy else TEXT,
                      midright=(x, y + 11 if roomy else y + 12)).left
        draw_text(screen, label, C_TEXT, max_width=x - 5 - left, midleft=(left, y + 12))

    def _hints_top(self, count: int) -> int | None:
        """Haut des raccourcis au pied de la sidebar, None si la fenêtre est trop basse."""
        top = self.screen_height - gc.STATUS_H - 24 - count * _HINT_PITCH
        return top if top >= self._sidebar_buttons()[-1].rect.bottom + 14 else None

    def _draw_sidebar_hints(self, screen, cw):
        """Raccourcis du mode courant : l'action à gauche, la touche à droite."""
        if not self._sidebar_hints:
            return
        right = cw - RAIL - _SIDE_BTN_X
        y = self._hints_top(len(self._sidebar_hints))
        heading(screen, "Raccourcis", _SIDE_BTN_X, y + 8, right)
        for i, hint in enumerate(self._sidebar_hints):
            key, action = hint.split(" : ", 1)
            middle = y + 28 + i * _HINT_PITCH
            cap = keycap(screen, key, midright=(right, middle))
            draw_text(screen, action[0].upper() + action[1:], C_TEXT_DIM,
                      max_width=cap.left - _SIDE_BTN_X - 6, midleft=(_SIDE_BTN_X, middle))

    def _draw_research_button(self, screen):
        """Bouton de recherche : technologie en cours, durée restante et progression."""
        state = self.game_engine.state
        kingdom = state.get_kingdom(state.current_player)
        face, _ = self.research_button.draw_face(screen)
        left, right = face.x + 7, face.right - 7
        tech = TECH_TREE.get(kingdom.current_research)
        if tech is not None:
            science = Research.science_per_turn(state, kingdom.kingdom_id)
            turns = estimated_turns(remaining_science(kingdom, tech), science)
            name, color = tech.name, C_TEXT_BRIGHT
        elif Research.available(kingdom):
            name, color = "Aucune en cours !", C_GOLD
        else:
            name, color = "Arbre terminé", C_GREEN

        icon = draw_glyph(screen, "science", C_BLUE_ACC, 2, midleft=(left, face.y + 13))
        draw_text(screen, "Recherche (T)", C_TEXT, midleft=(icon.right + 5, face.y + 12))
        if kingdom.research_queue:
            draw_text(screen, f"+{len(kingdom.research_queue)}", C_TEXT_DIM,
                      midright=(right, face.y + 12))
        if tech is None:
            draw_text(screen, name, color, max_width=right - left, midleft=(left, face.y + 38))
            return
        middle = face.y + 30
        amount = draw_text(screen, f"{int(kingdom.research_progress)}/{tech.cost}", C_BLUE_ACC,
                           midright=(right, middle))
        draw_text(screen, name, color, max_width=amount.left - left - 4, midleft=(left, middle))
        # La durée partage la ligne de la jauge : à côté du titre, la place manquerait
        middle = face.y + 47
        duration = draw_text(screen, turns_label(turns), C_TEXT_DIM, midright=(right, middle))
        gauge(screen, pygame.Rect(left, middle - 3, duration.left - left - 8, 8),
              kingdom.research_progress / tech.cost, C_BLUE_ACC)

    #  Barre de statut
    def _draw_status_bar(self, screen, cw, sw, sh, hints):
        """
        Dessine la barre de statut directement sur l'écran (coordonnées absolues).

        De gauche à droite : tuile survolée ou avertissement, puis les raccourcis `hints` qui
        ne tiennent pas dans la sidebar, et les informations techniques.
        Author : Victor
        """
        bar = pygame.Rect(0, sh - gc.STATUS_H, sw, gc.STATUS_H)
        if self._status_bg is None or self._status_bg.get_size() != bar.size:
            self._status_bg = pygame.Surface(bar.size)
            wood(self._status_bg, self._status_bg.get_rect())
            rail(self._status_bg, pygame.Rect(0, 0, sw, RAIL))
        screen.blit(self._status_bg, bar)

        middle = bar.y + (gc.STATUS_H + RAIL) // 2
        tech = (
            f"Zoom {self.camera.zoom:.1f}  ·  Seed {self.game_engine.state.map.seed}"
            f"  ·  {self.fps_value:.0f} FPS"
        )
        right = draw_text(screen, tech, C_TEXT_DIM, midright=(sw - 12, middle)).left - 18

        x = _SIDE_BTN_X
        if self._end_turn_warning:
            x = draw_glyph(screen, "danger", C_GOLD, midleft=(x, middle)).right + 8
            x = draw_text(
                screen, self._end_turn_warning, C_GOLD,
                max_width=right - x, midleft=(x, middle),
            ).right + 18
        elif strip := self.tutorial.strip():
            x = draw_glyph(screen, "target", C_GOLD, midleft=(x, middle)).right + 8
            x = draw_text(screen, strip, C_GOLD, max_width=right - x, midleft=(x, middle)).right + 18
        elif self.hovered_tile:
            for text, color in tile_segments(self.game_engine.state, self.hovered_tile):
                if x + text_width(text) > right:
                    break
                x = draw_text(screen, text, color, midleft=(x, middle)).right + 14

        def hint_width(hint):
            key, action = hint.split(" : ", 1)
            return keycap_width(key) + 5 + text_width(action) + 14

        for hint in fit_hints(hints, right - x, hint_width):
            key, action = hint.split(" : ", 1)
            x = keycap(screen, key, midleft=(x, middle)).right + 5
            x = draw_text(screen, action, C_TEXT_DIM, midleft=(x, middle)).right + 14

    #  Indicateur tour
    def _turn_indicator_rect(self) -> pygame.Rect:
        """Emprise de l'indicateur de tour, en haut à droite."""
        return pygame.Rect(self.screen_width - 200 - 12, 10, 200, 54)

    def _draw_turn_indicator(self, screen):
        """Tour en cours et royaume qui joue, avec un filet animé. Author : Victor"""
        state = self.game_engine.state
        is_ai_turn = state.phase == TurnPhase.AI_TURN
        rect = self._turn_indicator_rect()
        _draw_panel(screen, rect)

        # Filet rouge et rapide pendant le tour des IA, bleu et lent pendant celui du joueur
        speed, color, strength = (3, C_RED, 0.8) if is_ai_turn else (1, C_BLUE_ACC, 0.5)
        pulse = (math.sin(self._pulse_t * speed) + 1) / 2
        pygame.draw.rect(screen, mix(C_BORDER, color, pulse * strength), rect.inflate(-8, -8), 1)

        kingdom = state.get_kingdom(state.active_kingdom_id if is_ai_turn else state.current_player)
        name = kingdom.name if kingdom else "IA" if is_ai_turn else f"Joueur {state.current_player + 1}"
        cloth = pygame.Rect(rect.x + 12, rect.y + 11, 22, rect.height - 22)
        pennant(screen, cloth, kingdom.color if kingdom else C_BORDER_LIT)
        if is_ai_turn:
            draw_glyph(screen, "hourglass", text_on(kingdom.color if kingdom else C_BORDER_LIT),
                       center=cloth.center)
        x, width = cloth.right + 10, rect.right - 12 - cloth.right - 10
        draw_text(screen, f"Tour {state.turn}", C_TEXT_BRIGHT, HEADING, width,
                  midleft=(x, rect.y + 19))
        draw_text(screen, f"Tour IA : {name}" if is_ai_turn else name, C_TEXT,
                  max_width=width, midleft=(x, rect.y + 38))

    # Gestion des clics
    def handle_click(self, mouse_pos, game_map, selected_unit_type):
        """Author : Victor, enhanced by Xavier then modified multiple times by both"""
        # Arbre des technologies : dessiné au-dessus de tout le reste
        if self.research_panel.contains(mouse_pos):
            self._click_research_panel(mouse_pos)
            return "research_panel"

        if self.characters.panel.contains(mouse_pos):
            self.characters.click_panel(mouse_pos)
            return "character_panel"

        if self.inventory_panel.contains(mouse_pos):
            self._click_inventory_panel(mouse_pos)
            return "inventory_panel"

        if self.diplomacy.panel.contains(mouse_pos):
            self.diplomacy.click_panel(mouse_pos)
            return "diplomacy_panel"

        if self.victory_panel.contains(mouse_pos):
            self.victory_panel.click(mouse_pos)
            return "victory_panel"

        if self.help_panel.contains(mouse_pos):
            self.help_panel.click(mouse_pos)
            return "help_panel"

        if self.journal_panel.contains(mouse_pos):
            self._click_journal_panel(mouse_pos)
            return "journal_panel"

        if self.city_panel.visible:
            if self.city_panel.contains(mouse_pos):
                self._click_city_panel(mouse_pos)
                return "city_panel"
            on_ui = self._is_over_fixed_ui(mouse_pos)  # avant que la minicarte ne réapparaisse
            self.city_panel.close()
            if not on_ui:
                return "city_panel"  # cliquer à côté ferme le panneau, sans agir sur la carte

        # Menu contextuel, en premier car il est dessiné au-dessus des boutons
        if self._context_menu_visible:
            menu_rect = self._get_context_menu_rect()
            if menu_rect and menu_rect.collidepoint(mouse_pos):
                for btn, action_type, payload, cost in self._context_all_btns:
                    if btn.is_clicked(mouse_pos):
                        if self._is_refused(action_type, payload):
                            return None  # indisponible : le menu reste, l'infobulle dit pourquoi
                        self._context_menu_visible = False
                        if action_type == "build":
                            return ("build", payload, self._context_menu_tile)
                        elif action_type == "buy_unit":
                            return ("buy_unit", payload, self._context_menu_tile, cost)
                        elif action_type == "buy_tile":
                            tile_id, city = payload
                            return ("buy_tile", tile_id, city, cost)
                        elif action_type == "found_city":
                            return ("found_city", payload[0])
                        elif action_type == "disband":
                            self.disband.ask(payload)
                            return "disband"
                        elif action_type == "phalanx":
                            self.formation.ask(payload)
                            return "phalanx"
                        elif action_type == "manage_city":
                            self.city_panel.open(payload)
                            return "city_panel"
                        elif action_type == "appease":
                            self._appease(payload)
                            return "city_panel"
                return None  # clic sur le fond du menu : consommer sans action
            else:
                self._context_menu_visible = False

        if self.marches.contains(mouse_pos):
            self.marches.click_panel(mouse_pos)
            return "marches"

        if self.research_button.is_clicked(mouse_pos):
            self.toggle_research_panel()
            return "research_panel"

        if self.inventory_button.is_clicked(mouse_pos):
            self.toggle_inventory_panel()
            return "inventory_panel"

        if self.diplomacy_button.is_clicked(mouse_pos):
            self.toggle_diplomacy_panel()
            return "diplomacy_panel"

        if self.victory_button.is_clicked(mouse_pos):
            self.toggle_victory_panel()
            return "victory_panel"

        if self.character_button.is_clicked(mouse_pos):
            self.characters.toggle()
            return "character_panel"

        if self.stats_available and self.stats_button.is_clicked(mouse_pos):
            self.open_stats()
            return "stats"

        troubled = self._troubled_city()
        if troubled is not None and self.unrest_button.is_clicked(mouse_pos):
            self.open_city_panel(troubled)
            return "city_panel"

        if self.help_button.is_clicked(mouse_pos):
            self.toggle_help_panel()
            return "help_panel"

        # Bouton de point de vue Joueur / Admin
        if self.view_mode_button.is_clicked(mouse_pos):
            return "toggle_view_mode"

        if self.view_mode is ViewMode.ADMIN and self._handle_admin_click(mouse_pos):
            return None

        # Fin du tour
        if self.next_turn_button.is_clicked(mouse_pos):
            return "next_turn"

        # Menu pause
        if self.quit_button.is_clicked(mouse_pos):
            return "pause"

        # Cliquer sur la carte autour du panneau le ferme, sans agir sur la carte
        if self.research_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.research_panel.close()
            return "research_panel"

        if self.inventory_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.inventory_panel.close()
            return "inventory_panel"

        if self.diplomacy.panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.diplomacy.panel.close()
            return "diplomacy_panel"

        if self.victory_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.victory_panel.close()
            return "victory_panel"

        if self.help_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.help_panel.close()
            return "help_panel"

        if self.journal_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.journal_panel.close()
            return "journal_panel"

        return None

    @property
    def stats_available(self) -> bool:
        """Les graphiques montrent tous les royaumes : ils attendent la fin de la partie."""
        return self.game_engine.state.victory_type is not None

    def open_stats(self) -> None:
        """Ouvre les graphiques si la partie est finie."""
        if self.stats_available:
            self.close_panel()
            self.close_construction_menu()
            self.stats_screen.open(self.game_engine.state)

    def open_city_panel(self, city) -> None:
        """Montre une ville du joueur et ouvre son panneau à la place des autres."""
        self.close_panel()
        self.close_construction_menu()
        self.show_tile(city.center_tile_id)
        self.city_panel.open(city)

    def _troubled_city(self):
        """Ville du joueur courant révoltée ou sur le point de l'être, ou None."""
        state = self.game_engine.state
        return troubled_city(state, state.current_player)

    def _appease(self, city) -> None:
        """Apaise une ville aux frais du trésor, ou dit pourquoi c'est impossible."""
        engine = self.game_engine
        player = engine.state.current_player
        error = engine.appease_error(city, player)
        if error is not None:
            self.notifications.push(error, "danger")
        elif engine.appease_city(city, player):
            self.audio.play("coins")
            self.tutorial.note("appeased")
            self.renderer.events.calm(engine.state, city)
            self.notifications.push(f"{city.name} est apaisée", "success")
            self.mark_dirty()

    def _draw_unrest_button(self, screen) -> None:
        """Alerte permanente tant qu'une ville est troublée."""
        state, city = self.game_engine.state, self._troubled_city()
        if city is None:
            return
        face, color = self.unrest_button.draw_face(screen)
        icon = draw_glyph(screen, "danger", C_RED, 2, midleft=(face.x + 8, face.centery))
        left, width = icon.right + 8, face.right - icon.right - 14
        draw_text(screen, city.name, color, max_width=width, midleft=(left, face.y + 11))
        draw_text(screen, unrest_label(state, city), C_RED, max_width=width,
                  midleft=(left, face.y + 26))

    def toggle_help_panel(self) -> None:
        """Ouvre l'aide à la place des autres panneaux, ou la ferme."""
        self.journal_panel.close()
        self.characters.panel.close()
        self.victory_panel.close()
        self.diplomacy.panel.close()
        self.research_panel.close()
        self.inventory_panel.close()
        self.city_panel.close()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.update_positions(self.screen_width, self.screen_height)
        self.help_panel.toggle(self.game_engine.state)

    def toggle_journal_panel(self) -> None:
        """Ouvre le journal de tour à la place des autres panneaux, ou le ferme."""
        if self.journal_panel.visible:
            self.journal_panel.close()
            return
        self.close_panel()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.update_positions(self.screen_width, self.screen_height)
        self.journal_panel.toggle()

    def _click_journal_panel(self, mouse_pos) -> None:
        """Centre la carte sur le lieu de la ligne cliquée."""
        tile_id = self.journal_panel.click(mouse_pos)
        if tile_id is not None and tile_id in self.game_engine.state.map.tiles:
            self.journal_panel.close()
            self._center_on_tile(tile_id, max(_KINGDOM_ZOOM, self.camera.zoom))

    def toggle_victory_panel(self) -> None:
        """Ouvre le suivi des victoires à la place des autres panneaux, ou le ferme."""
        if self.victory_panel.visible:
            self.victory_panel.close()
            return
        self.close_panel()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.update_positions(self.screen_width, self.screen_height)
        self.victory_panel.toggle(self.game_engine.state)

    def toggle_diplomacy_panel(self) -> None:
        """Ouvre ou ferme l'écran de diplomatie."""
        if self.diplomacy.panel.visible:
            self.diplomacy.panel.close()
        else:
            self.open_diplomacy_panel()

    def open_diplomacy_panel(self) -> None:
        """Ouvre l'écran de diplomatie à la place des autres panneaux."""
        self.journal_panel.close()
        self.characters.panel.close()
        self.victory_panel.close()
        self.help_panel.close()
        self.research_panel.close()
        self.inventory_panel.close()
        self.city_panel.close()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.update_positions(self.screen_width, self.screen_height)
        self.diplomacy.panel.open(self.game_engine.state)

    def toggle_inventory_panel(self) -> None:
        """Ouvre ou ferme les inventaires du royaume."""
        self.journal_panel.close()
        self.characters.panel.close()
        self.victory_panel.close()
        self.help_panel.close()
        self.diplomacy.panel.close()
        self.research_panel.close()
        self.city_panel.close()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.update_positions(self.screen_width, self.screen_height)
        self.inventory_panel.toggle(self.game_engine.state)

    def close_panel(self) -> bool:
        """Ferme le panneau ouvert sur la carte ; False s'il n'y en a pas."""
        if self.characters.stop_designating():
            return True
        for panel in (self.research_panel, self.inventory_panel, self.city_panel,
                      self.diplomacy.panel, self.victory_panel, self.help_panel,
                      self.journal_panel, self.characters.panel):
            if panel.visible:
                panel.close()
                return True
        return False

    def scroll_panel(self, notches: float) -> bool:
        """Fait défiler le panneau ouvert. True si la molette ne doit pas zoomer la carte."""
        if self.inventory_panel.visible:
            self.inventory_panel.scroll(notches)
            return True
        if self.diplomacy.panel.visible:
            self.diplomacy.panel.scroll(notches)
            return True
        if self.characters.panel.visible:
            self.characters.panel.scroll(notches)
            return True
        if self.help_panel.visible:
            self.help_panel.scroll(notches)
            return True
        if self.journal_panel.visible:
            self.journal_panel.scroll(notches)
            return True
        return self.research_panel.visible or self.victory_panel.visible

    def toggle_research_panel(self) -> None:
        """Ouvre ou ferme l'arbre des technologies."""
        self.journal_panel.close()
        self.characters.panel.close()
        self.victory_panel.close()
        self.help_panel.close()
        self.diplomacy.panel.close()
        self.inventory_panel.close()
        self.city_panel.close()
        self.close_construction_menu()
        self.cancel_end_turn_confirmation()
        self.research_panel.toggle()

    def _click_city_panel(self, mouse_pos) -> None:
        """Transmet au moteur ce que demande un clic dans le panneau d'une ville."""
        city, player = self.city_panel.city, self.game_engine.state.current_player
        action = self.city_panel.action_at(mouse_pos)
        if action == "close":
            self.city_panel.close()
        elif action == "warehouse":
            if self.game_engine.upgrade_warehouse(city, player):
                self.mark_dirty()
        elif action == "appease":
            self._appease(city)
        elif action == "governor":
            self.city_panel.close()
            self.characters.appoint_city(city)
        elif action is not None:
            _, resource, amount = action
            self.game_engine.set_reserve(city, resource, amount, player)

    def _click_inventory_panel(self, mouse_pos) -> None:
        """Transmet au moteur ce que demande un clic dans le panneau des inventaires."""
        engine, player = self.game_engine, self.game_engine.state.current_player
        action, *args = self.inventory_panel.click(mouse_pos) or (None,)
        if action == "close":
            self.inventory_panel.close()
        elif action == "reserve":
            engine.set_reserve(*args, player)
        elif action == "keep":
            engine.set_all_reserves(*args, player)
        elif action == "upgrade":
            if engine.upgrade_warehouse(*args, player):
                self.mark_dirty()
        elif action == "upgrade_all":
            if engine.upgrade_all_warehouses(player):
                self.mark_dirty()
        elif action == "manage":
            self.inventory_panel.close()
            self.city_panel.open(*args)
        elif action == "center":
            self.inventory_panel.close()
            self._center_on_tile(args[0].center_tile_id, max(_KINGDOM_ZOOM, self.camera.zoom))

    def _click_research_panel(self, mouse_pos) -> None:
        """Lance ou met en file la recherche cliquée, agit sur la file, ou ferme le panneau."""
        if self.research_panel.scroll_at(mouse_pos):
            return
        if self.research_panel.is_on_close_button(mouse_pos):
            self.research_panel.close()
            return
        tech_id = self.research_panel.tech_at(mouse_pos)
        if tech_id is None:
            return
        engine, player = self.game_engine, self.game_engine.state.current_player
        action = self.research_panel.action_at(engine.state.get_kingdom(player), mouse_pos)
        if action is CardAction.REMOVE:
            changed = engine.unqueue_research(player, tech_id)
        elif action in (CardAction.EARLIER, CardAction.LATER):
            changed = engine.move_research(player, tech_id, 1 if action is CardAction.LATER else -1)
        elif action is CardAction.ADD or pygame.key.get_mods() & pygame.KMOD_SHIFT:
            changed = engine.queue_research(player, tech_id)
        else:
            # Le moteur refuse de lancer une technologie verrouillée : elle rejoint la file
            changed = (engine.start_research(player, tech_id)
                       or engine.queue_research(player, tech_id))
        if changed:
            self.cancel_end_turn_confirmation()

    def _handle_admin_click(self, mouse_pos) -> bool:
        """Traite un clic sur les boutons du mode Admin, True si l'un d'eux est touché."""
        # Les deux boutons de placement s'excluent mutuellement
        for button, other in (
            (self.placement_button, self.placement_button_enn),
            (self.placement_button_enn, self.placement_button),
        ):
            if button.is_clicked(mouse_pos):
                button.toggle()
                if button.is_active:
                    other.set_active(False)
                return True

        if self.enemy_kingdom_button.is_clicked(mouse_pos):
            self._enemy_owner = next_enemy_id(self.game_engine.state, self._enemy_owner)
            self._refresh_enemy_button()
            return True

        for button in (self.toogle_fow_button, self.toogle_TI_button):
            if button.is_clicked(mouse_pos):
                button.toggle()
                self._apply_visibility()
                return True

        return False

    def is_mouse_over_ui(self, mouse_pos):
        """
        Retourne True si la souris est sur un élément d'interface, ou si l'arbre des
        technologies, les inventaires, la diplomatie, les victoires ou l'aide sont ouverts : ils
        bloquent la carte.
        Author : Victor
        """
        blocked = (self.research_panel.visible or self.inventory_panel.visible
                   or self.diplomacy.panel.visible or self.diplomacy.dialog.visible
                   or self.victory_panel.visible or self.help_panel.visible
                   or self.journal_panel.visible
                   or self.characters.panel.visible or self.stats_screen.visible)
        if self.end_cover is not None and self.end_cover.collidepoint(mouse_pos):
            return True
        return blocked or self._is_over_fixed_ui(mouse_pos)

    def big_panels(self) -> tuple:
        """Panneaux qui passent sur la carte et sur ses boutons, ouverts ou non."""
        return (self.research_panel, self.inventory_panel, self.city_panel, self.diplomacy.panel,
                self.diplomacy.dialog, self.victory_panel, self.help_panel, self.journal_panel,
                self.stats_screen,
                self.characters.panel)

    def is_covered(self, rect) -> bool:
        """Indique si un grand panneau ouvert ou une confirmation passe sur cette emprise."""
        return any(panel.visible and panel.rect.colliderect(rect) for panel in self.big_panels())

    def _is_over_fixed_ui(self, mouse_pos):
        """Comme is_mouse_over_ui, sans tenir compte des grands panneaux."""
        cw = int(self._sidebar_cur_w)
        sh = self.screen_height

        # Sidebar
        if mouse_pos[0] < cw:
            return True

        # Barre de statut bas
        if mouse_pos[1] >= sh - gc.STATUS_H:
            return True

        # Boutons droite
        if self.next_turn_button.rect.collidepoint(mouse_pos):
            return True
        if self.quit_button.rect.collidepoint(mouse_pos):
            return True
        if self.diplomacy_button.rect.collidepoint(mouse_pos):
            return True
        if self.victory_button.rect.collidepoint(mouse_pos):
            return True
        if self.character_button.rect.collidepoint(mouse_pos):
            return True
        if self.stats_available and self.stats_button.rect.collidepoint(mouse_pos):
            return True
        if self.unrest_button.rect.collidepoint(mouse_pos) and self._troubled_city() is not None:
            return True
        if self.help_button.rect.collidepoint(mouse_pos) or self.tutorial.contains(mouse_pos):
            return True
        if self.marches.contains(mouse_pos) or self.minimap.contains(mouse_pos):
            return True

        # Indicateur de tour (haut droite)
        if self._turn_indicator_rect().collidepoint(mouse_pos):
            return True

        if self.city_panel.contains(mouse_pos):
            return True

        # Menu contextuel
        if self._context_menu_visible:
            r = self._get_context_menu_rect()
            if r and r.collidepoint(mouse_pos):
                return True

        return False

    def open_construction_menu(self, hovered_tile: Tile):
        """
        Ouvre le menu contextuel ancré sur le centre de la tuile.
        Author : Victor
        """
        self.city_panel.close()
        if not is_tile_known(self.game_engine.state, hovered_tile.id):
            return  # ne rien révéler ni construire en terra incognita

        ts = compute_tile_size(self.screen_width, self.screen_height, self.game_engine.state.map)
        self._context_menu_anchor_world = (
            hovered_tile.center[0] * ts,
            hovered_tile.center[1] * ts,
        )
        self._build_context_menu(hovered_tile, (0, 0))

        if not self._context_categories:
            self._context_menu_visible = False
            self._context_menu_anchor_world = None
            return

        self._update_context_buttons_pos()
        self._context_menu_visible = True
