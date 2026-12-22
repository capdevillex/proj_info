"""
UIManager - Design stratégique sombre, style 4X.

Layout :
  - Sidebar gauche rétractable, ressources du joueur
  - Barre de statut bas gauche, infos tuile survolée
  - Boutons action haut gauche, recherche, placement, etc.
  - Arbre des technologies, par-dessus la carte (touche T)
  - Bouton "Fin du tour" bas droite (grand, bien visible)
  - Indicateur tour / joueur , coin haut droit
"""

import math

import pygame

from ui.button import Button
from ui.frames import panel as _draw_panel
from config import GameConfig as gc
from core.game_engine import GameEngine
from core.game_state import TurnPhase
from core.systems.events import visible_events
from core.systems.networks import Network, network_of
from core.systems.research import Research
from ui.camera import Camera, world_to_screen
from ui.city_panel import CityPanel
from ui.handoff_screen import HandoffScreen
from ui.labels import names_label, resource_label, unit_label
from ui.notifications import Notifications
from ui.palette import (
    C_BLUE_ACC,
    C_BORDER,
    C_BORDER_LIT,
    C_GOLD,
    C_GREEN,
    C_PANEL_BG,
    C_PANEL_BG2,
    C_RED,
    C_TEXT_BRIGHT,
    C_TEXT_DIM,
    C_TEXT,
)
from ui.renderer import RenderPipeline
from ui.research_panel import (
    ResearchPanel,
    estimated_turns,
    remaining_science,
    technology_section,
    turns_label,
)
from ui.sprites import load_image
from ui.status_bar import fit_hints, status_hints, tile_segments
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
from ui.ui_utils import compute_tile_size
from ui.view_mode import (
    ViewMode,
    can_control,
    ensure_enemy_kingdom,
    is_tile_known,
    next_enemy_id,
)
from world.biome import Biome
from world.construction import CONSTRUCTION_CLASSES, available_constructions
from world.technology import TECH_TREE
from world.tile import Tile
from world.unit import Unit, UnitType, UNIT_CLASS_MAP, Soldier,Archer,Colon, Cavalry, Plane

RESOURCE_COLORS = {
    "food": (120, 200, 90),
    "wood": (160, 120, 60),
    "stone": (160, 160, 170),
    "iron": (180, 180, 200),
    "gold": (210, 175, 90),
}


_RES_ICON_SCALE = 2  # agrandissement des icônes de ressources de la sidebar

# --- Context menu ---
_CTX_HEADER_H = 20  # hauteur du bandeau de catégorie
_CTX_ITEM_H = 40  # hauteur d'un item (bouton)
_CTX_LABEL_OFFSET_Y = -8  # remonte le libellé pour laisser la place au coût
_CTX_ITEM_GAP = 4  # espace entre items d'une même catégorie
_CTX_CAT_GAP = 8  # espace de chaque côté du séparateur inter-catégorie
_CTX_OUTER_PAD = 8  # padding haut/bas du menu
_CTX_WIDTH = 210  # largeur du menu
_CTX_INNER_PAD = 8  # padding gauche/droite intérieur
_CTX_SCREEN_MARGIN = 4  # écart minimal avec les bords de la zone de carte

_CAT_BUILD_COLOR = (70, 130, 180)  # bleu acier : construction
_CAT_UNITS_COLOR = (180, 35, 45)  # vert        : unités
_CAT_TERRITORY_COLOR = (200, 160, 70)  # or     : territoire
_CAT_CITY_COLOR = (90, 160, 90)  # vert   : gestion de la ville

_UNIT_BUY_OPTIONS = [
    (UnitType.SOLDIER, "Soldat", GameEngine.unit_cost(UnitType.SOLDIER)),
    (UnitType.ARCHER, "Archer", GameEngine.unit_cost(UnitType.ARCHER)),
    (UnitType.CAVALRY, "Cavalerie", GameEngine.unit_cost(UnitType.CAVALRY)),
    (UnitType.ARTILLERY, "Artillerie", GameEngine.unit_cost(UnitType.ARTILLERY)),
    (UnitType.COLON, "Colon", GameEngine.unit_cost(UnitType.COLON)),
    (UnitType.PLANE, "Avion", GameEngine.unit_cost(UnitType.PLANE)),
    (UnitType.BOAT, "Bateau", GameEngine.unit_cost(UnitType.BOAT)),
    (UnitType.MERCHANT, "Marchand", GameEngine.unit_cost(UnitType.MERCHANT)),
]
_TILE_BUY_COST = gc.TILE_BUY_COST
_PAYER_CHARS = 36  # longueur de l'énumération des villes qui paient

# --- Boutons de la sidebar ---
_SIDE_BTN_X = 12
_SIDE_BTN_W = gc.SIDEBAR_WIDTH - 2 * _SIDE_BTN_X
_SIDE_BTN_H = 24
_SIDE_BTN_PITCH = 28  # écart vertical : la recherche et 5 rangées tiennent à 888x500
_RESEARCH_BTN_H = 36  # bouton de recherche, sur deux lignes
_SIDE_BTN_GAP = 6  # espace entre deux boutons d'une même rangée

_KINGDOM_ZOOM = 3.0  # zoom de la caméra centrée sur un royaume


def _lerp_color(a, b, t):
    """
    Author : Victor
    """
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _draw_separator(surface, x1, y, x2, color=C_BORDER):
    """
    Author : Victor
    """
    pygame.draw.line(surface, color, (x1, y), (x2, y), 1)


class UIManager:
    """
    Gestionnaire centralisé de tous les boutons UI.

    Permet de gérer facilement plusieurs boutons sans dupliquer du code.
    """

    def __init__(self, game_engine: GameEngine, renderer: RenderPipeline, font, camera: Camera):
        """
        Crée tous les boutons UI
        Author : Victor and Xavier"""
        self._game_engine = game_engine
        self.renderer = renderer
        self.font = font
        self.screen_width = gc.SCREEN_WIDTH
        self.screen_height = gc.SCREEN_HEIGHT
        self.camera = camera

        self.resource_images = {}
        self.load_resource_images()

        #  Fonts
        pygame.font.init()
        self._fnt_tiny = pygame.font.SysFont("consolas,monospace", 13)
        self._fnt_small = pygame.font.SysFont("consolas,monospace", 15)
        self._fnt_normal = pygame.font.SysFont("consolas,monospace", 17)
        self._fnt_big = pygame.font.SysFont("consolas,monospace", 20, bold=True)
        self._fnt_title = pygame.font.SysFont("consolas,monospace", 22, bold=True)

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
                font=self._fnt_small,
                is_toggleable=is_toggleable,
            )

        half_w = (_SIDE_BTN_W - _SIDE_BTN_GAP) // 2
        self.research_button = sidebar_button("", is_toggleable=False)
        self.research_button.set_size(_SIDE_BTN_W, _RESEARCH_BTN_H)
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
            width=160,
            height=42,
            text="Fin du tour",
            primary=True,
            font=self._fnt_big,
            is_toggleable=False,
        )
        self._end_turn_confirmation = False

        #  Bouton Quitter
        self.quit_button = Button(
            x=0,
            y=0,
            width=90,
            height=26,
            text="Quitter",
            font=self._fnt_small,
            is_toggleable=False,
        )

        #  Pulse animation fin de tour
        self._pulse_t = 0.0

        # Hovered tile info (set depuis main)
        self.hovered_tile = None
        self.selected_unit = None  # pour afficher le coût de déplacement qui la concerne
        self.attackable_tiles = set()  # et l'issue prévue de ses attaques
        self.tooltip = Tooltip(self._fnt_normal, self._fnt_tiny)
        self.notifications = Notifications(self._fnt_tiny)
        self.research_panel = ResearchPanel()
        self.city_panel = CityPanel()
        self.handoff = HandoffScreen()
        self.fps_value = 60.0

        # --- Surface de fond de la sidebar (statique entre fin de tour et resize) ---
        # Les boutons et éléments dynamiques (hover, pulse) sont dessinés
        # directement sur l'écran par-dessus cette surface.
        self._sidebar_bg_sf: pygame.Surface | None = None
        self._sidebar_dirty = True
        # Dimensions ayant servi au dernier build (pour détecter un resize)
        self._sidebar_built_size: tuple[int, int] = (0, 0)

        # Menu contextuel (clic droit sur tuile)
        self._context_menu_visible = False
        self._context_menu_tile: Tile | None = None
        self._context_menu_pos = (0, 0)
        self._context_menu_anchor_world: tuple[float, float] | None = None
        # [[cat_name, cat_color, (header_x, header_y), [(btn, action_type, payload, cost)]]]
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
        self._enemy_owner = None
        self.notifications.clear()
        self.cancel_end_turn_confirmation()
        self.renderer.clear_effects()
        self._apply_visibility()

    def _listen(self) -> None:
        """Fait animer par le rendu les actions du moteur de la partie affichée."""
        engine, animator = self._game_engine, self.renderer.animator
        engine.on_action = lambda action: animator.play(engine.state, action)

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
            x, y = state.map.tiles[tile_ids[0]].center
            tile_size = compute_tile_size(window_w, window_h)
            self.camera.center_on(
                x * tile_size, y * tile_size, window_w, window_h, _KINGDOM_ZOOM
            )

    def notify_round(self) -> None:
        """Annonce au joueur courant ce que le dernier round lui a apporté."""
        self.notify_completed_research()
        self.notify_events()
        self.notify_eliminations()

    def confirm_end_turn(self) -> bool:
        """Demande au joueur de confirmer la fin du tour sans recherche."""
        state = self.game_engine.state
        kingdom = state.get_kingdom(state.current_player)
        if (
            not self._end_turn_confirmation
            and state.phase is TurnPhase.PLAYER_TURN
            and kingdom is not None
            and not kingdom.is_ai
            and kingdom.current_research is None
            and Research.available(kingdom)
        ):
            self._end_turn_confirmation = True
            self.next_turn_button.set_text("Confirmer")
            return False
        self.cancel_end_turn_confirmation()
        return True

    def cancel_end_turn_confirmation(self) -> None:
        """Oublie une demande de confirmation quand le joueur agit autrement."""
        if self._end_turn_confirmation:
            self._end_turn_confirmation = False
            self.next_turn_button.set_text("Fin du tour")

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
                self.notifications.push(
                    f"Technologie acquise : {tech.name} ({tech.description})", "success"
                )

    def notify_events(self) -> None:
        """Annonce les événements du dernier round que le joueur subit ou peut voir."""
        for event in visible_events(self.game_engine.state, self.game_engine.last_events):
            self.notifications.push(f"{event.title} : {event.description}", event.level)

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
        self.enemy_kingdom_button.set_text(f"→ {kingdom.name}" if kingdom else "→ nouveau royaume")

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

    def _sidebar_buttons(self) -> list:
        """Boutons de la sidebar disponibles dans le mode courant."""
        if self.view_mode is ViewMode.ADMIN:
            return [self.research_button, self.view_mode_button, *self._admin_buttons]
        return [self.research_button, self.view_mode_button]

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
        self.research_button.set_position(btn_x, self._resource_section_end() + 20)
        self.view_mode_button.set_position(btn_x, self._sidebar_action_y(0))
        self.placement_button.set_position(btn_x, self._sidebar_action_y(1))
        self.placement_button_enn.set_position(btn_x, self._sidebar_action_y(2))
        self.enemy_kingdom_button.set_position(btn_x, self._sidebar_action_y(3))
        self.toogle_fow_button.set_position(btn_x, self._sidebar_action_y(4))
        self.toogle_TI_button.set_position(
            self.toogle_fow_button.rect.right + _SIDE_BTN_GAP, self._sidebar_action_y(4)
        )

        self.research_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))
        self.city_panel.set_bounds((gc.SIDEBAR_WIDTH, 0, sw, sh - gc.STATUS_H))

        # Fin du tour, bas droite
        self.next_turn_button.set_position(
            sw - self.next_turn_button.rect.width - 16,
            sh - self.next_turn_button.rect.height - 16 - gc.STATUS_H,
        )

        # Quitter, bas droite, au-dessus
        self.quit_button.set_position(
            sw - self.quit_button.rect.width - 16,
            sh
            - self.next_turn_button.rect.height
            - self.quit_button.rect.height
            - 24
            - gc.STATUS_H,
        )

    def _sidebar_action_y(self, index):
        """
        Y pour les boutons d'action dans la sidebar.
        Author : Victor
        """
        base_y = self._resource_section_end() + 20 + _RESEARCH_BTN_H + 4
        return base_y + index * _SIDE_BTN_PITCH

    def _resource_section_end(self):
        """
        Y de fin de la section ressources (pour positionner les boutons en dessous).
        Author : Victor
        """
        n = len(self._get_resources())
        return 60 + n * 36 + 8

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

        # Mettre à jour les boutons
        for button in self._sidebar_buttons():
            button.update(mouse_pos, dt)
        self.next_turn_button.update(mouse_pos, dt)
        self.quit_button.update(mouse_pos, dt)

        # Mettre à jour les boutons du menu contextuel
        if self._context_menu_visible:
            if self._context_menu_anchor_world is not None:
                self._update_context_buttons_pos()
            for btn, _, _, _ in self._context_all_btns:
                btn.update(mouse_pos, dt)

        self.tooltip.update(self._tooltip_key(mouse_pos), dt)
        self.notifications.update(dt)

        # Pulse bouton fin de tour
        self._pulse_t += dt * 2.0

    # Dessin
    def draw(self, screen, selected_unit_type, mouse_pos):
        """Author : Victor, completed by Xavier"""
        cw = int(self._sidebar_cur_w)
        sw, sh = self.screen_width, self.screen_height

        # --- Sidebar : rebuild uniquement si dirty ou resize ---
        if self._sidebar_dirty or self._sidebar_built_size != (cw, sh):
            self._rebuild_sidebar_bg(cw, sh)
        screen.blit(self._sidebar_bg_sf, (0, 0))

        # --- Status bar : toujours redessinée (contient fps, tuile survolée) ---
        # Aucune allocation SRCALPHA dedans, le coût est négligeable.
        self._draw_status_bar(screen, cw, sw, sh, selected_unit_type)

        # --- Éléments dynamiques dessinés par-dessus ---
        # Indicateur de tour (pulse animé)
        self._draw_turn_indicator(screen, sw)

        # Boutons : hover + active state changent à chaque frame
        for button in self._sidebar_buttons():
            button.draw(screen)
        self._draw_research_status(screen)
        self.next_turn_button.draw(screen)
        self.quit_button.draw(screen)

        # Menu contextuel, au-dessus des boutons qu'il peut recouvrir
        self._draw_context_menu(screen)

        # Inventaire d'une ville, tant que le joueur la possède
        city = self.city_panel.city
        state = self.game_engine.state
        if city is not None and (city not in state.cities or city.owner != state.current_player):
            self.city_panel.close()
        self.city_panel.draw(screen, mouse_pos, self._draw_cost)

        # Arbre des technologies, par-dessus la carte et ses boutons
        self.research_panel.draw(screen, self.game_engine.state, mouse_pos)

        # Notifications, en haut de la carte, à gauche de l'indicateur de tour
        self.notifications.draw(
            screen, (cw + 12, 12, self._turn_indicator_rect().left - 12, sh - gc.STATUS_H - 12)
        )

        # Infobulle, au-dessus de tout le reste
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
            return ("tech", tech_id)
        # Ne pas masquer le menu ouvert avec l'infobulle des tuiles voisines
        if self._context_menu_visible or self.is_mouse_over_ui(mouse_pos):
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
            if not cost:
                return [TooltipSection(btn.text, (("Inventaire, conversion en or et entrepôt", C_TEXT),))]
            stock = self._paying_stock(action_type, payload)
            if isinstance(stock, Network):
                extra = (*extra, (self._payer_label(stock, cost), C_TEXT_DIM))
            return [cost_section(btn.text, cost, stock, extra)]
        state = self.game_engine.state
        tech_id = self.research_panel.tech_at(mouse_pos)
        if tech_id is not None:
            kingdom = state.get_kingdom(state.current_player)
            return [technology_section(state, kingdom, TECH_TREE[tech_id])]
        if self.hovered_tile is None:
            return []
        sections = hover_sections(
            state,
            self.hovered_tile,
            self.view_mode,
            self.selected_unit,
            is_out_of_supply=lambda unit: self.renderer.is_out_of_supply(state, unit),
        )
        if self.selected_unit is not None and self.hovered_tile.id in self.attackable_tiles:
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
        state = self.game_engine.state
        player = state.current_player
        owning_city = self._get_city_owning_tile(tile.id)
        owned_by_player = owning_city is not None and owning_city.owner == player
        owned_by_nobody = owning_city is None

        raw_cats = []  # [(name, color, [(action, payload, cost, label)])]
        if owned_by_player:
            label = f"Gérer {owning_city.name}"
            raw_cats.append(("Ville", _CAT_CITY_COLOR, [("manage_city", owning_city, None, label)]))
        if tile.biome != Biome.WATER and (owned_by_player or owned_by_nobody):
            opts = self._construction_options(tile)
            if opts:
                raw_cats.append(("Construction", _CAT_BUILD_COLOR, opts))
        if self.game_engine.can_recruit_at(tile.id, player):
            opts = self._buy_unit_options(tile)
            if opts:
                raw_cats.append(("Unités", _CAT_UNITS_COLOR, opts))
        if owned_by_nobody:
            adj_city = self._get_adjacent_player_city(tile.id)
            if adj_city is not None and tile.biome != Biome.WATER:
                opts = self._buy_tile_option(tile, adj_city)
                if opts:
                    raw_cats.append(("Territoire", _CAT_TERRITORY_COLOR, opts))

        self._context_menu_tile = tile
        self._context_menu_pos = pos
        self._context_categories = []
        self._context_all_btns = []
        if not raw_cats:
            return

        btn_w = _CTX_WIDTH - 2 * _CTX_INNER_PAD
        for cat_name, cat_color, items_data in raw_cats:
            btns = []
            for action_type, payload, cost, label in items_data:
                btn = Button(
                    x=0,
                    y=0,
                    width=btn_w,
                    height=_CTX_ITEM_H,
                    text=label,
                    font=self._fnt_normal,
                    is_toggleable=False,
                )
                if cost:
                    btn.text_offset_y = _CTX_LABEL_OFFSET_Y
                entry = (btn, action_type, payload, cost)
                btns.append(entry)
                self._context_all_btns.append(entry)
            self._context_categories.append([cat_name, cat_color, (0, 0), btns])
        self._layout_context_menu()

    def _get_city_owning_tile(self, tile_id: int):
        """Retourne la ville dont tile_id fait partie du territoire, ou None."""
        for city in self.game_engine.state.cities:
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
        return next((
            city for city in self.game_engine.state.get_cities_by_owner(player)
            if tile.neighbors & city.tile_ids
            and map_.dist(city.center_tile_id, tile_id) <= gc.CITY_EXTENSION_RADIUS
        ), None)

    def _construction_options(self, tile: Tile) -> list:
        """Constructions autorisées par le moteur sur la tuile."""
        names = {cls: name for name, cls in CONSTRUCTION_CLASSES.items()}
        return [
            ("build", names[cls], cls.COST, names[cls])
            for cls in available_constructions(tile, self._get_city_owning_tile(tile.id))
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
            _CTX_HEADER_H + _CTX_ITEM_GAP + len(cat[3]) * (_CTX_ITEM_H + _CTX_ITEM_GAP)
            for cat in categories
        )
        return 2 * _CTX_OUTER_PAD + gaps + items

    def _context_columns(self) -> list[list]:
        """Répartit les catégories : une seule colonne, ou une chacune si la fenêtre est trop basse."""
        categories = self._context_categories
        available = self.screen_height - gc.STATUS_H - 2 * _CTX_SCREEN_MARGIN
        if self._context_column_height(categories) <= available:
            return [categories]
        return [[cat] for cat in categories]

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
                cat[2] = (x, y)
                y += _CTX_HEADER_H + _CTX_ITEM_GAP
                for entry in cat[3]:
                    entry[0].set_position(x + _CTX_INNER_PAD, y)
                    y += _CTX_ITEM_H + _CTX_ITEM_GAP
                y += _CTX_CAT_GAP * 2 + 1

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

    #  Sidebar (dessine sur la surface passée en argument — écran ou cache)
    def _draw_sidebar(self, screen, cw, sh):
        """Author : Victor"""
        # Fond principal
        sidebar_rect = pygame.Rect(0, 0, cw, sh)
        _draw_panel(screen, sidebar_rect, bg=C_PANEL_BG, border=C_BORDER)

        # Ligne de bordure droite plus visible
        pygame.draw.line(screen, C_BORDER_LIT, (cw, 0), (cw, sh), 1)

        alpha_content = 255

        #  Titre / joueur
        self._draw_player_header(screen, cw, alpha_content)

        #  Section ressources
        self._draw_resource_section(screen, cw, alpha_content)

        # Note : les boutons (placement_button, placement_button_enn) sont dessinés
        # directement sur l'écran dans draw() — pas dans le cache.

    def _draw_context_menu(self, screen) -> None:
        """
        Dessine le menu contextuel multi-catégories.
        Author : Victor
        """
        if not self._context_menu_visible or not self._context_categories:
            return

        bg_rect = self._get_context_menu_rect()
        _draw_panel(screen, bg_rect, bg=C_PANEL_BG2, border=C_BORDER_LIT)

        for cat_name, cat_color, (header_x, header_y), btns in self._context_categories:
            # Séparateur avec la catégorie du dessus
            if header_y > bg_rect.y + _CTX_OUTER_PAD:
                sep_y = header_y - _CTX_CAT_GAP - 1
                _draw_separator(screen, header_x + 6, sep_y, header_x + _CTX_WIDTH - 6)

            hdr_rect = pygame.Rect(header_x + _CTX_INNER_PAD, header_y,
                                   _CTX_WIDTH - 2 * _CTX_INNER_PAD, _CTX_HEADER_H)
            pygame.draw.rect(screen, C_PANEL_BG, hdr_rect)
            pygame.draw.rect(screen, cat_color, (hdr_rect.x, header_y, 3, _CTX_HEADER_H))
            lbl = self._fnt_tiny.render(cat_name.upper(), True, C_TEXT_BRIGHT)
            screen.blit(lbl, (hdr_rect.x + 6, hdr_rect.y + (_CTX_HEADER_H - lbl.get_height()) // 2))

            # Items
            for btn, action_type, payload, cost in btns:
                btn.draw(screen)
                if cost:
                    self._draw_cost(screen, btn.rect, cost, self._paying_stock(action_type, payload))

    def _paying_stock(self, action_type, payload):
        """Inventaire commun (Network) qui paierait une entrée du menu, ou la bourse de départ."""
        state = self.game_engine.state
        if action_type == "buy_tile":
            return network_of(state, payload[1])
        network = self.game_engine.paying_network(self._context_menu_tile.id, state.current_player)
        return self._get_resources() if network is None else network

    @staticmethod
    def _payer_label(network, cost) -> str:
        """Qui paie un prix : le trésor pour l'or seul, sinon les villes du réseau."""
        if set(cost) <= {"gold"}:
            return "Payé par le trésor du royaume"
        return f"Payé par {names_label([city.name for city in network.cities], _PAYER_CHARS)}"

    def _draw_cost(self, screen, rect, cost, stock):
        """Signaler uniquement les matériaux manquants dans les prix composés."""
        missing = missing_resources(cost, stock)
        parts = []
        for name, amount in cost.items():
            color = C_RED if name in missing else C_TEXT
            icon = load_image(f"resources/{name}1", name)
            value = self._fnt_tiny.render(str(amount), True, color)
            parts.append((icon, value))
        width = sum(icon.get_width() + 3 + value.get_width() for icon, value in parts)
        x = rect.centerx - (width + 12 * (len(parts) - 1)) // 2
        for icon, value in parts:
            screen.blit(icon, icon.get_rect(midleft=(x, rect.bottom - 12)))
            x += icon.get_width() + 3
            screen.blit(value, value.get_rect(midleft=(x, rect.bottom - 12)))
            x += value.get_width() + 12

    def _draw_player_header(self, screen, cw, alpha):
        """Author : Victor"""
        state = self.game_engine.state
        player = state.current_player
        turn = state.turn

        # Bande colorée joueur — opaque, pas besoin de SRCALPHA
        kingdom = state.get_kingdom(player)
        pygame.draw.rect(screen, kingdom.color if kingdom else C_BORDER_LIT, (0, 8, 4, 44))
        title = self._fnt_title.render(f"JOUEUR  {player + 1}", True, C_TEXT_BRIGHT)
        screen.blit(title, (14, 12))
        sub = self._fnt_tiny.render(f"Tour {turn}", True, C_TEXT_DIM)
        screen.blit(sub, (14, 36))
        _draw_separator(screen, 0, 54, cw)

    def _draw_resource_section(self, screen, cw, alpha):
        """Author : Victor"""
        resources = self._get_resources()
        y = 62
        label = self._fnt_tiny.render("RESSOURCES", True, C_GOLD)
        screen.blit(label, (14, y))
        y += 18
        for name, amount in resources.items():
            self._draw_resource_row(screen, cw, name, amount, y)
            y += 36

        # Séparateur après ressources
        _draw_separator(screen, 0, y, cw)

    def _draw_resource_row(self, screen, panel_w, name, real, y):
        """Author : Victor"""
        # Fond de la rangée : opaque, pas besoin de SRCALPHA
        row_rect = pygame.Rect(4, y, panel_w - 8, 30)
        pygame.draw.rect(screen, C_PANEL_BG2, row_rect)
        pygame.draw.rect(screen, C_BORDER, row_rect, 1)

        # Icône
        icon = self.resource_images.get(name)
        if icon is not None:
            screen.blit(icon, icon.get_rect(center=(20, y + 15)))

        # Nom ressource
        name_surf = self._fnt_small.render(resource_label(name), True, C_TEXT)
        screen.blit(name_surf, (36, y + 7))

        # Valeur (droite alignée)
        val_color = C_TEXT_BRIGHT if real >= 0 else C_RED
        right = panel_w - 12
        limit = self._get_resources().capacity(name)
        if limit:  # nul tant que le royaume n'a pas de ville
            cap = self._fnt_small.render(f"/{limit}", True, C_TEXT_DIM)
            right -= cap.get_width()
            screen.blit(cap, cap.get_rect(midleft=(right, row_rect.centery)))
            if real >= limit:
                val_color = C_GOLD
        value = self._fnt_big.render(f"{real:g}", True, val_color)
        if right - value.get_width() < 36 + name_surf.get_width() + 6:  # ne pas toucher le nom
            value = self._fnt_small.render(f"{real:g}", True, val_color)
        screen.blit(value, value.get_rect(midright=(right, row_rect.centery)))

    def _draw_research_status(self, screen):
        """Écrit la recherche en cours et sa progression sur le bouton de recherche."""
        state = self.game_engine.state
        kingdom = state.get_kingdom(state.current_player)
        rect = self.research_button.rect
        tech = TECH_TREE.get(kingdom.current_research)
        if tech is not None:
            science = Research.science_per_turn(state, kingdom.kingdom_id)
            turns = estimated_turns(remaining_science(kingdom, tech), science)
            texts = (turns_label(turns), tech.name, f"{int(kingdom.research_progress)}/{tech.cost}")
            color = C_TEXT_BRIGHT
        elif Research.available(kingdom):
            texts, color = ("", "Aucune en cours !", ""), C_GOLD
        else:
            texts, color = ("", "Arbre terminé", ""), C_GREEN

        # (texte, couleur, ligne, aligné à droite)
        for text, text_color, line, to_right in (
            ("Recherche (T)", C_TEXT, 0, False),
            (texts[0], C_TEXT_DIM, 0, True),
            (texts[1], color, 1, False),
            (texts[2], C_BLUE_ACC, 1, True),
        ):
            surf = self._fnt_tiny.render(text, True, text_color)
            x = rect.right - 6 - surf.get_width() if to_right else rect.x + 6
            screen.blit(surf, (x, rect.y + 2 + line * 15))
        if tech is not None:
            ratio = min(1.0, kingdom.research_progress / tech.cost)
            bar = pygame.Rect(rect.x, rect.bottom - 3, int(rect.width * ratio), 3)
            pygame.draw.rect(screen, C_BLUE_ACC, bar)

    #  Barre de statut
    def _draw_status_bar(self, screen, cw, sw, sh, selected_unit_type):
        """
        Dessine la barre de statut directement sur l'écran (coordonnées absolues).
        Author : Victor
        """
        y_offset = sh - gc.STATUS_H
        bar_rect = pygame.Rect(0, y_offset, sw, gc.STATUS_H)
        _draw_panel(screen, bar_rect, bg=C_PANEL_BG, border=C_BORDER)
        pygame.draw.line(screen, C_BORDER_LIT, (0, y_offset), (sw, y_offset), 1)

        left, right = cw + 12, sw - 12

        # Ligne 1 : confirmation de fin de tour ou infos de la tuile survolée
        if self._end_turn_confirmation:
            choose = "Cliquez une carte" if self.research_panel.visible else "T pour choisir"
            warning = self._fnt_small.render(
                f"Aucune recherche en cours. {choose}, Espace pour confirmer.",
                True, C_GOLD,
            )
            screen.blit(warning, (left, y_offset + 8))
        elif self.hovered_tile:
            x_cur = left
            for text, color in tile_segments(self.game_engine.state, self.hovered_tile):
                s = self._fnt_small.render(text, True, color)
                if x_cur + s.get_width() > right:
                    break
                screen.blit(s, (x_cur, y_offset + 8))
                x_cur += s.get_width() + 14

        # Ligne 2 : informations techniques à gauche, raccourcis clavier à droite
        text_y = y_offset + 31
        tech = (
            f"FPS {self.fps_value:.0f}  Zoom {self.camera.zoom:.1f}"
            f"  Seed {self.game_engine.state.map.seed}"
        )
        tech_s = self._fnt_tiny.render(tech, True, C_TEXT_DIM)
        screen.blit(tech_s, (left, text_y))

        hint = fit_hints(
            status_hints(self.view_mode, unit_label(selected_unit_type)),
            right - left - tech_s.get_width() - 24,
            lambda text: self._fnt_tiny.size(text)[0],
        )
        hint_s = self._fnt_tiny.render(hint, True, C_TEXT_DIM)
        screen.blit(hint_s, (right - hint_s.get_width(), text_y))

    #  Panneau infos tuile
    def _draw_tile_info(self, screen, cw, sh):
        """Author : Victor"""
        pass  # Intégré dans la status bar

    #  Indicateur tour
    def _turn_indicator_rect(self) -> pygame.Rect:
        """Emprise de l'indicateur de tour, en haut à droite."""
        return pygame.Rect(self.screen_width - 200 - 16, 12, 200, 52)

    def _draw_turn_indicator(self, screen, sw):
        """Author : Victor"""
        state = self.game_engine.state
        turn = state.turn
        is_ai_turn = state.phase == TurnPhase.AI_TURN

        panel_rect = self._turn_indicator_rect()
        panel_x, panel_y = panel_rect.topleft
        _draw_panel(screen, panel_rect, bg=C_PANEL_BG, border=C_BORDER_LIT)

        if is_ai_turn:
            # Bordure rouge pulsée pendant le tour IA
            pulse = (math.sin(self._pulse_t * 3) + 1) / 2
            pb = _lerp_color(C_BORDER, C_RED, pulse * 0.7)
        else:
            # Bordure bleue pulsée pendant le tour joueur
            pulse = (math.sin(self._pulse_t) + 1) / 2
            pb = _lerp_color(C_BORDER, C_BLUE_ACC, pulse * 0.5)
        pygame.draw.rect(screen, pb, panel_rect, 1)

        t1 = self._fnt_big.render(f"Tour  {turn}", True, C_TEXT_BRIGHT)
        screen.blit(t1, (panel_x + 12, panel_y + 6))

        if is_ai_turn:
            # Afficher le nom du royaume IA en train de jouer
            active_kingdom = state.get_kingdom(state.active_kingdom_id)
            kingdom_name = active_kingdom.name if active_kingdom else "IA"
            kingdom_color = active_kingdom.color if active_kingdom else (210, 80, 70)
            t2 = self._fnt_tiny.render(f"Tour IA : {kingdom_name}", True, kingdom_color)
        else:
            player = state.current_player
            active_kingdom = state.get_kingdom(player)
            kingdom_color = active_kingdom.color if active_kingdom else (80, 130, 210)
            kingdom_name = active_kingdom.name if active_kingdom else f"Joueur {player + 1}"
            t2 = self._fnt_tiny.render(kingdom_name, True, kingdom_color)
        screen.blit(t2, (panel_x + 12, panel_y + 32))

    # Gestion des clics
    def handle_click(self, mouse_pos, game_map, selected_unit_type):
        """Author : Victor, enhanced by Xavier then modified multiple times by both"""
        # Languette toggle sidebar
        cw = int(self._sidebar_cur_w)
        sh = self.screen_height

        # Arbre des technologies : dessiné au-dessus de tout le reste
        if self.research_panel.contains(mouse_pos):
            self._click_research_panel(mouse_pos)
            return "research_panel"

        if self.city_panel.visible:
            if self.city_panel.contains(mouse_pos):
                self._click_city_panel(mouse_pos)
                return "city_panel"
            self.city_panel.close()
            if not self._is_over_fixed_ui(mouse_pos):
                return "city_panel"  # cliquer à côté ferme le panneau, sans agir sur la carte

        # Menu contextuel, en premier car il est dessiné au-dessus des boutons
        if self._context_menu_visible:
            menu_rect = self._get_context_menu_rect()
            if menu_rect and menu_rect.collidepoint(mouse_pos):
                for btn, action_type, payload, cost in self._context_all_btns:
                    if btn.is_clicked(mouse_pos):
                        self._context_menu_visible = False
                        if action_type == "build":
                            return ("build", payload, self._context_menu_tile)
                        elif action_type == "buy_unit":
                            return ("buy_unit", payload, self._context_menu_tile, cost)
                        elif action_type == "buy_tile":
                            tile_id, city = payload
                            return ("buy_tile", tile_id, city, cost)
                        elif action_type == "manage_city":
                            self.city_panel.open(payload)
                            return "city_panel"
                return None  # clic sur le fond du menu : consommer sans action
            else:
                self._context_menu_visible = False

        if self.research_button.is_clicked(mouse_pos):
            self.toggle_research_panel()
            return "research_panel"

        # Bouton de point de vue Joueur / Admin
        if self.view_mode_button.is_clicked(mouse_pos):
            return "toggle_view_mode"

        if self.view_mode is ViewMode.ADMIN and self._handle_admin_click(mouse_pos):
            return None

        # Fin du tour
        if self.next_turn_button.is_clicked(mouse_pos):
            return "next_turn"

        # Quitter
        if self.quit_button.is_clicked(mouse_pos):
            return "quit"

        # Cliquer sur la carte autour du panneau le ferme, sans agir sur la carte
        if self.research_panel.visible and not self._is_over_fixed_ui(mouse_pos):
            self.research_panel.close()
            return "research_panel"

        return None

    def toggle_research_panel(self) -> None:
        """Ouvre ou ferme l'arbre des technologies."""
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
        elif action is not None:
            _, resource, amount = action
            self.game_engine.set_reserve(city, resource, amount, player)

    def _click_research_panel(self, mouse_pos) -> None:
        """Lance la recherche cliquée si elle est disponible, ou ferme le panneau."""
        if self.research_panel.scroll_at(mouse_pos):
            return
        if self.research_panel.is_on_close_button(mouse_pos):
            self.research_panel.close()
            return
        tech_id = self.research_panel.tech_at(mouse_pos)
        if tech_id is not None:
            # Le moteur refuse les technologies acquises ou verrouillées
            if self.game_engine.start_research(self.game_engine.state.current_player, tech_id):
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
        technologies est ouvert : il bloque toute la carte.
        Author : Victor
        """
        return self.research_panel.visible or self._is_over_fixed_ui(mouse_pos)

    def _is_over_fixed_ui(self, mouse_pos):
        """Comme is_mouse_over_ui, sans tenir compte de l'arbre des technologies."""
        cw = int(self._sidebar_cur_w)
        sh = self.screen_height

        # Sidebar
        if mouse_pos[0] < cw:
            return True

        # Languette
        tab_rect = pygame.Rect(cw, sh // 2 - 24, 14, 48)
        if tab_rect.collidepoint(mouse_pos):
            return True

        # Barre de statut bas
        if mouse_pos[1] > sh - gc.STATUS_H:
            return True

        # Boutons droite
        if self.next_turn_button.rect.collidepoint(mouse_pos):
            return True
        if self.quit_button.rect.collidepoint(mouse_pos):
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

        ts = compute_tile_size(self.screen_width, self.screen_height)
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

    # Compat legacy (main.py utilise ces attributs directement)

    # Exposer toggle_sidebar_button comme no-op pour éviter les AttributeError
    class _NoOpButton:
        rect = pygame.Rect(0, 0, 0, 0)
        is_active = False

        def is_clicked(self, _):
            return False

        def draw(self, _):
            pass

        def update(self, *_):
            pass

    toggle_sidebar_button = _NoOpButton()
