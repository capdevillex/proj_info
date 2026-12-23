"""
Diplomatie côté interface : relie l'écran de diplomatie, les confirmations et la carte au moteur.

UIManager possède un DiplomacyDesk et lui transmet dessin, clics et annonces. Tout ce qui
change une relation passe par ici, puis par engine.diplomacy, seul à appliquer les règles.
"""

from core.relations import are_hostile
from core.systems import diplomacy as rules
from core.systems.diplomacy import EXCHANGE
from core.systems.movement import Movement
from ui.confirm_dialog import ConfirmDialog
from ui.diplomacy_content import break_lines, war_lines
from ui.diplomacy_panel import DiplomacyPanel
from ui.view_mode import is_tile_visible, visible_units


class DiplomacyDesk:
    """Ce que le joueur courant voit et fait de la diplomatie."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self.panel = DiplomacyPanel()
        self.dialog = ConfirmDialog()
        self._changed = False

    @property
    def engine(self):
        return self._ui.game_engine

    @property
    def _player(self) -> int:
        return self.engine.state.current_player

    def reset(self) -> None:
        """Change de partie ou de joueur."""
        self.panel.reset()
        self.dialog.close()

    def pending(self) -> int:
        """Nombre d'offres qui attendent la réponse du joueur courant."""
        return len(self.engine.diplomacy.received(self._player))

    def button_label(self) -> str:
        count = self.pending()
        if not count:
            return "Diplomatie (P)"
        return f"Diplomatie (P) : {count} offre{'s' if count > 1 else ''}"

    def pop_change(self) -> bool:
        """Vrai une seule fois après un acte diplomatique : portées et caches sont à refaire."""
        changed, self._changed = self._changed, False
        return changed

    def mark_changed(self) -> None:
        """Fait refaire portées et caches, comme après un acte diplomatique."""
        self._changed = True

    # ---------- Annonces ----------

    def notify(self) -> None:
        """Annonce au joueur courant les nouvelles qui l'attendaient."""
        for text, level in self.engine.diplomacy.pop_news(self._player):
            self._ui.notifications.push(text, level)

    def notify_round(self) -> None:
        """Début du tour : nouvelles, puis offres reçues, montrées d'elles-mêmes."""
        self.panel.invalidate()
        self.notify()
        if self.pending() and not self.engine.game_over_pending:
            self._ui.open_diplomacy_panel()

    def _after_action(self) -> None:
        self._changed = True
        self.panel.invalidate()
        self._ui.mark_dirty()
        self._ui.audio.follow(self.engine.state)
        self.notify()

    # ---------- Actions ----------

    def click_panel(self, pos) -> None:
        """Transmet au moteur ce que demande un clic dans le panneau."""
        action, *args = self.panel.click(pos) or (None,)
        if action == "close":
            self.panel.close()
        elif action == "answer":
            self._answer(*args)
        elif action == "act":
            self._act(*args)

    def _answer(self, proposal, accept: bool) -> None:
        error = self.engine.diplomacy.answer(proposal, accept)
        if error is not None:
            self.panel.reply = error, False
        else:
            self.panel.reply = ("Offre acceptée", True) if accept else ("Offre refusée", True)
        self._after_action()

    def _act(self, action, other: int) -> None:
        diplomacy, player = self.engine.diplomacy, self._player
        self.panel.reply = None
        if action.key == "war":
            self.ask_war(player, other)
            return
        if action.key == "break":
            state = self.engine.state
            self.dialog.ask(f"{action.label} ?", break_lines(state, player, other), "Rompre",
                            lambda: self._break(player, other))
            return
        if action.key == "propose":
            reply = diplomacy.propose(action.proposal)
            if reply.accepted:
                kind = "Échange conclu" if action.proposal.kind == EXCHANGE else "Offre acceptée"
                self.panel.reply = kind, True
            elif reply.accepted is None:
                self.panel.reply = reply.text, True
            else:
                name = rules.name_of(self.engine.state, other)
                self.panel.reply = f"Refus de {name} : {reply.text}", False
        elif action.key == "gift" and diplomacy.give(player, other):
            self.panel.reply = "Don accepté", True
        elif action.key == "end_trade" and diplomacy.end_trade(player, other):
            self.panel.reply = "Accord commercial rompu", True
        self._after_action()

    def _break(self, player: int, other: int) -> None:
        self.engine.diplomacy.break_alliance(player, other)
        self._after_action()

    def ask_war(self, kingdom_id: int, other: int, then=None, lines=()) -> None:
        """Demande confirmation, déclare la guerre, puis appelle `then` (l'attaque voulue).

        Args:
            lines: ce qu'il faut savoir de plus avant de confirmer, [(texte, couleur)]
        """
        state = self.engine.state
        error = rules.war_error(state, kingdom_id, other)
        name = rules.known_name(state, kingdom_id, other)
        if error is not None:
            self._ui.notifications.push(f"Attaque impossible contre {name} : {error}", "danger")
            return

        def declare():
            if self.engine.diplomacy.declare_war(kingdom_id, other) and then is not None:
                then()
            self._after_action()

        label = "Attaquer" if then is not None else "Déclarer"
        self.dialog.ask(f"Guerre contre {name} ?",
                        [*war_lines(state, kingdom_id, other), *lines], label, declare)

    def guard_attack(self, unit, tile, attack) -> bool:
        """Intercepte un clic qui attaquerait un royaume avec qui l'on n'est pas en guerre.

        Args:
            attack: appelée après la déclaration de guerre si une unité était visée
        Returns:
            True si le clic est traité : une confirmation est ouverte, ou l'attaque impossible.
        """
        target = self.peaceful_target(unit, tile)
        if target is None:
            return False
        self.ask_war(unit.owner, target, attack if tile.has_units() else None)
        return True

    def peaceful_target(self, unit, tile):
        """Royaume en paix que viserait ce clic, None si ce n'est pas une attaque."""
        state = self.engine.state

        def at_peace(owner):
            return owner != unit.owner and not are_hostile(state, unit.owner, owner)

        for defender in visible_units(state, tile)[:1]:
            within = unit.unit_can_attack() and tile.id in Movement.get_attackable_tiles(state.map, unit)
            return defender.owner if within and at_peace(defender.owner) else None
        if tile.has_units() or unit.FLY or not unit.can_move() or not unit.BASE_ATTACK:
            return None
        for city in state.cities:
            if city.center_tile_id == tile.id and at_peace(city.owner) and is_tile_visible(state, tile.id):
                return city.owner if Movement.comes_within_reach(state, unit, tile.id) else None
        return None
