"""
Les personnages côté interface : relie leur écran, la désignation sur la carte et les portraits
posés près des villes et des groupes au moteur.

UIManager possède un CharacterDesk. Tout ce qui change un personnage passe par
engine.characters. Seul le joueur courant voit les siens.
"""

import pygame

from core.characters.model import COMBAT, PATROL
from core.memory import known_cities
from core.relations import are_hostile
from ui.camera import world_to_screen
from ui.character_panel import RECRUIT, CharacterPanel
from ui.fonts import draw_text, text_width
from ui.frames import panel
from ui.palette import C_GOLD, C_PANEL_BG2, C_TEXT, C_TEXT_BRIGHT, SHADOW
from ui.portraits import face_badge
from ui.terrain import PIXELS_PER_CELL
from ui.tooltip_content import TooltipSection
from ui.ui_utils import compute_tile_size
from world.unit import UnitType

# Actions qui ne concernent qu'un personnage : nom dans l'interface -> méthode du service
_DIRECT = {"relieve": "relieve", "clear_target": "clear_target", "accept": "accept",
           "reject": "reject", "mission": "set_mission", "preset": "apply_preset",
           "set": "set_setting"}


class CharacterDesk:
    """Ce que le joueur courant voit et fait de ses personnages."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.panel = CharacterPanel()
        self.designating = None  # personnage dont on désigne la cible sur la carte

    @property
    def engine(self):
        return self._ui.game_engine

    @property
    def _player(self) -> int:
        return self.engine.state.current_player

    @property
    def _mine(self) -> list:
        kingdom = self.engine.state.get_kingdom(self._player)
        if kingdom is None or kingdom.is_ai:
            return []
        return self.engine.characters.of(self._player)

    def reset(self) -> None:
        """Change de partie ou de joueur."""
        self.panel.reset()
        self.designating = None

    def button_label(self) -> str:
        count = sum(len(c.proposals) for c in self._mine)
        return f"Personnages (O) : {count} avis" if count else "Personnages (O)"

    def has_proposals(self) -> bool:
        return any(c.proposals for c in self._mine)

    # ---------- Ouverture ----------

    def open(self, context=None, selected=None) -> None:
        """Ouvre l'écran à la place des autres panneaux."""
        ui = self._ui
        ui.close_panel()
        ui.close_construction_menu()
        ui.cancel_end_turn_confirmation()
        ui.update_positions(ui.screen_width, ui.screen_height)
        self.designating = None
        self.panel.open(self.engine, context, selected)

    def toggle(self) -> None:
        if self.panel.visible:
            self.panel.close()
        else:
            self.open()

    def appoint_city(self, city) -> None:
        """Depuis le panneau d'une ville : montrer son gouverneur, ou en choisir un."""
        governor = self.engine.characters.roster.of_city(city.id)
        if governor is not None and governor.owner == self._player:
            self.open(selected=governor.id)
        else:
            self.open(context=("city", city.id))

    def appoint_group(self, units) -> None:
        """Depuis une sélection : choisir qui la mène."""
        self.open(context=("group", tuple(unit.id for unit in units)))

    def take_back(self, units) -> None:
        """Le joueur reprend ces unités à leurs chefs."""
        count = self.engine.characters.remove_units(units, self._player)
        if count:
            what = "1 unité reprise" if count == 1 else f"{count} unités reprises"
            self._ui.notifications.push(f"{what} : à vos ordres", "info")
            self._ui.tutorial.note("take_back")
            self._changed()

    def leader_of(self, unit):
        leader = self.engine.characters.roster.of_unit(unit.id)
        return leader if leader is not None and leader.owner == self._player else None

    # ---------- Clics dans l'écran ----------

    def click_panel(self, pos) -> None:
        action = self.panel.click(pos)
        if action is not None:
            self._act(action)

    def _changed(self) -> None:
        self.panel.invalidate()
        self._ui.renderer.clear_cache()
        self._ui.mark_dirty()

    def _act(self, action) -> None:
        kind, args = action[0], action[1:]
        characters, player = self.engine.characters, self._player
        self._ui.audio.play("click")
        if kind == "close":
            self.panel.close()
            return
        if kind == "no_context":
            self.panel.context = None
        elif kind == "toggle":
            self.panel.expanded = not self.panel.expanded
        elif kind == "emergency":
            characters.emergency(player, args[0])
        elif kind == "recruit":
            character = characters.recruit(player, args[0])
            if character is not None:
                self.panel.select(character.id)
        elif kind == "hire":
            character = characters.recruit(player, args[0])
            if character is not None:
                self.panel.select(character.id)
                self._appoint(character.id)
        elif kind in ("appoint_city", "appoint_group"):
            self._appoint(args[0])
        elif kind == "dismiss":
            self._ask_dismiss(args[0])
        elif kind == "show":
            self._show(characters.get(args[0]))
        elif kind == "goto":
            self.panel.close()
            self._ui.show_tile(args[0])
        elif kind == "target":
            self.designating = args[0]
            self.panel.close()
            self._ui.notifications.clear()
        else:
            done = getattr(characters, _DIRECT[kind])(*args, player)
            if done and kind in ("accept", "reject"):
                self._ui.tutorial.note("answered")
        self._changed()

    def _appoint(self, character_id: int) -> None:
        """Nomme un personnage au poste pour lequel l'écran a été ouvert."""
        context, characters = self.panel.context, self.engine.characters
        if context is None:
            return
        kind, value = context
        character = characters.get(character_id)
        if kind == "city":
            city = self.engine.state.get_city_by_id(value)
            done = city is not None and characters.appoint_city(character_id, city, self._player)
            post = f"gouverne {city.name}" if done else ""
        else:
            units = [u for u in self.engine.state.units
                     if u.id in value or u.id in character.units]
            done = characters.appoint_group(character_id, units, self._player)
            post = f"mène {len(units)} unité{'s' if len(units) > 1 else ''}"
        if done:
            self.panel.context = None
            self._ui.notifications.push(f"{character.name} {post}", "success")

    def _ask_dismiss(self, character_id: int) -> None:
        c = self.engine.characters.get(character_id)
        lines = [("Congédier ne coûte rien, mais son expérience est perdue.", C_TEXT),
                 (f"Vos villes et vos unités restent à vous. {c.agree('Il', 'Elle')} ne "
                  "reviendra pas.", C_TEXT)]
        self._ui.diplomacy.dialog.ask(
            f"Congédier {c.name} ?", lines, "Congédier",
            lambda: self._dismiss(character_id), icon="cross",
        )

    def _dismiss(self, character_id: int) -> None:
        self.engine.characters.dismiss(character_id, self._player)
        self.panel.select(RECRUIT)
        self._changed()

    def _show(self, character) -> None:
        """Centre la carte sur le poste d'un personnage."""
        state = self.engine.state
        if character.city is not None:
            tile = state.get_city_by_id(character.city).center_tile_id
        else:
            tile = next((u.tile_id for u in state.units if u.id in character.units), None)
        self.panel.close()
        if tile is not None:
            self._ui.show_tile(tile)

    # ---------- Désignation sur la carte ----------

    def click_map(self, tile) -> bool:
        """Prend la tuile cliquée comme cible. True si le clic servait à désigner."""
        if self.designating is None:
            return False
        character = self.engine.characters.get(self.designating)
        if character is None or not character.units:
            self.designating = None
            return True
        if character.mission == COMBAT and not self._enemy_city(tile.id):
            self._ui.audio.play("refuse")
            self._ui.notifications.push(
                "Désignez une ville d'un royaume avec qui vous êtes en guerre", "info")
            return True
        self.engine.characters.set_target(character.id, tile.id, self._player)
        self._ui.audio.play("click")
        if character.mission != PATROL:
            self.stop_designating()
        return True

    def _enemy_city(self, tile_id: int) -> bool:
        state = self.engine.state
        return any(city.center_tile_id == tile_id
                   and are_hostile(state, self._player, city.owner)
                   for city in known_cities(state))

    def stop_designating(self) -> bool:
        """Termine la désignation et revient à l'écran. False s'il n'y en avait pas."""
        if self.designating is None:
            return False
        selected, self.designating = self.designating, None
        self.open(selected=selected)
        return True

    def draw_banner(self, screen, bounds) -> int:
        """Consigne affichée en haut de la carte pendant qu'on désigne. Rend la place prise."""
        character = None
        if self.designating is not None:
            character = self.engine.characters.get(self.designating)
        if character is None:
            return 0
        if character.mission == PATROL:
            text = f"Parcours : {len(character.patrol)} point(s). Clic droit ou Échap : finir"
        else:
            text = "Cliquez la tuile visée. Clic droit ou Échap : annuler"
        left, top, right, _ = bounds
        box = pygame.Rect(0, 0, min(right - left, text_width(text) + 28), 30)
        box.midtop = (left + right) // 2, top
        panel(screen, box, bg=C_PANEL_BG2, border=C_GOLD)
        draw_text(screen, text, C_TEXT_BRIGHT, max_width=box.width - 16, center=box.center)
        return box.height + 6

    # ---------- Carte ----------

    def draw_map(self, screen) -> None:
        """Portrait près de chaque ville gouvernée et de chaque groupe mené, et ses cibles."""
        mine = self._mine
        if not mine:
            return
        ui, state = self._ui, self.engine.state
        size = compute_tile_size(ui.screen_width, ui.screen_height, state.map)
        factor = max(1, round(size * ui.camera.zoom / PIXELS_PER_CELL))

        def place(tile_id):
            x, y = state.map.tiles[tile_id].center
            return world_to_screen(x * size, y * size, ui.camera.x, ui.camera.y, ui.camera.zoom)

        units = {unit.id: unit for unit in state.units if unit.owner == self._player}
        badge_factor = max(1, factor // 2)
        for character in mine:
            if character.city is not None:
                city = state.get_city_by_id(character.city)
                if city is None or city.owner != self._player:
                    continue
                x, y = place(city.center_tile_id)
                badge = face_badge(character, badge_factor)
                screen.blit(badge, badge.get_rect(midright=(x - 9 * factor, y - 2 * factor)))
                continue
            led = [units[i] for i in character.units if i in units]
            if not led:
                continue
            x, y = place(led[0].tile_id)
            badge = face_badge(character, badge_factor)
            screen.blit(badge, badge.get_rect(midbottom=(x + 9 * factor, y - 6 * factor)))
            for unit in led[1:]:
                x, y = place(unit.tile_id)
                mark = pygame.Rect(0, 0, 3 * factor, 3 * factor)
                mark.center = x + 8 * factor, y - 8 * factor
                pygame.draw.rect(screen, SHADOW, mark.inflate(2, 2))
                pygame.draw.rect(screen, C_GOLD, mark)
            if ui.marches.selector.group and led[0] in ui.marches.selector.group:
                for tile_id in [*character.patrol, character.target]:
                    if tile_id is not None:
                        pygame.draw.circle(screen, C_GOLD, place(tile_id), 6 * factor, factor)

    def tooltip(self, tile) -> list:
        """Qui gouverne la ville survolée, ou mène les unités qui s'y trouvent."""
        state, mine = self.engine.state, self._mine
        lines = []
        for character in mine:
            city = state.get_city_by_id(character.city) if character.city is not None else None
            if city is not None and city.center_tile_id == tile.id:
                lines.append((f"{character.title} : {character.name}", C_TEXT))
        here = {u.id for u in tile.units
                if u.owner == self._player and u.unit_type is not UnitType.COLON}
        # On parcourt les personnages, non les unités : chacun n'est nommé qu'une fois
        for character in sorted(mine, key=lambda c: c.id):
            if here.intersection(character.units):
                lines.append((f"Mené par {character.name}", C_TEXT))
        return [TooltipSection("Personnages", tuple(lines), C_GOLD)] if lines else []
