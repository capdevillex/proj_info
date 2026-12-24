"""
Ce que le tutoriel encadre dans un panneau ou un menu, selon l'étape et ce qui est ouvert.

Les tuiles à montrer viennent de core/tutorial/ ; les boutons, qui n'existent qu'à l'écran, sont
ici. Chaque fonction rend le rectangle à encadrer, ou None, sans rien changer à la partie. Elle
peut faire défiler un panneau pour amener le bouton en vue, mais une seule fois : ensuite le
défilement reste au joueur.
"""

from core.characters.model import PROPOSE
from core.systems.diplomacy import ALLIANCE, EXCHANGE, MAP, PEACE, TRADE, VISION
from core.tutorial.kit import rival
from core.tutorial.stage import PLAYER, capital, city_state, suggested_technology
from ui.character_panel import RECRUIT


def _visible(rect):
    return rect if rect and rect.width and rect.height else None


class Targets:
    """Cherche, pour l'étape en cours, le bouton à encadrer."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self._revealed = set()  # défilements déjà faits pour le joueur

    def reset(self) -> None:
        self._revealed.clear()

    def find(self, tutorial):
        """Bouton de l'étape dans ce qui est ouvert, ou None."""
        find = getattr(self, f"_{tutorial.step.id}", None)
        return None if find is None else _visible(find(tutorial))

    # ---------- Panneaux communs ----------

    def _once(self, key) -> bool:
        first = key not in self._revealed
        self._revealed.add(key)
        return first

    def _character(self, wanted):
        """Une action de l'écran des personnages, amenée en vue la première fois."""
        panel = self._ui.characters.panel
        rect = panel.zone_rect(wanted)
        if not rect.height and self._once((wanted, panel.selected)):
            rect = panel.reveal(wanted)
        return rect

    def _offer(self, kingdom_id, kind):
        """Une offre envers un royaume : sa ligne, puis le bouton."""
        panel = self._ui.diplomacy.panel
        if not panel.visible or kingdom_id is None:
            return None
        return panel.offer_rect(kingdom_id, kind, self._once((kingdom_id, kind)))

    def _rival(self, kind):
        return self._offer(rival(self._ui.game_engine.state), kind)

    # ---------- Bases ----------

    def _recherche(self, tutorial):
        ui = self._ui
        tech = suggested_technology(ui.game_engine.state)
        return ui.research_panel.card_rect(tech.id) if ui.research_panel.visible and tech else None

    def _entrepot(self, tutorial):
        ui = self._ui
        if ui.inventory_panel.visible and capital(ui.game_engine.state) is not None:
            return ui.inventory_panel.warehouse_rect()
        return None

    def _conversion(self, tutorial):
        ui = self._ui
        if ui.inventory_panel.visible and capital(ui.game_engine.state) is not None:
            return ui.inventory_panel.zone_rect(("keep", "wood", 0.5))
        return None

    def _diplomatie(self, tutorial):
        ui, other = self._ui, city_state(self._ui.game_engine.state)
        if ui.diplomacy.panel.visible and other is not None:
            return ui.diplomacy.panel.action_rect(other, "gift")
        return None

    # ---------- Diplomatie ----------

    def _accord(self, tutorial):
        return self._rival(TRADE)

    def _echange(self, tutorial):
        return self._rival(EXCHANGE)

    def _renseignements(self, tutorial):
        (_, mapped), _ = tutorial.goals
        return self._rival(VISION if mapped else MAP)

    def _guerre(self, tutorial):
        return self._rival("war")

    def _paix(self, tutorial):
        return self._rival(PEACE)

    def _liens(self, tutorial):
        (_, allied), _ = tutorial.goals
        other = city_state(self._ui.game_engine.state) if allied else None
        return self._offer(other, ALLIANCE) if allied else self._rival(ALLIANCE)

    # ---------- Personnages ----------

    def _gouverneur(self, tutorial):
        ui = self._ui
        if ui.city_panel.visible:
            return ui.city_panel.governor_rect()
        if not ui.characters.panel.visible:
            return None
        context = ui.characters.panel.context
        if context is None or context[0] != "city":
            return None
        return self._appoint("appoint_city")

    def _appoint(self, action: str):
        """Nommer un personnage libre, à défaut recruter un candidat : sa ligne, puis le bouton."""
        panel = self._ui.characters.panel
        idle = next((c.id for c in self._mine() if c.post is None), RECRUIT)
        if panel.selected != idle:
            return self._character(("select", idle))
        return self._character((action,) if idle is not RECRUIT else ("hire",))

    def _consignes(self, tutorial):
        panel = self._ui.characters.panel
        governor = next((c for c in self._mine() if c.city is not None), None)
        if not panel.visible or governor is None:
            return None
        if panel.selected != governor.id:
            return self._character(("select", governor.id))
        return self._character(("set", governor.id, "activity", PROPOSE))

    def _avis(self, tutorial):
        panel = self._ui.characters.panel
        adviser = next((c for c in self._mine() if c.proposals), None)
        if not panel.visible or adviser is None:
            return None
        if panel.selected != adviser.id:
            return self._character(("select", adviser.id))
        return self._character(("accept",))

    def _general(self, tutorial):
        ui = self._ui
        if ui.characters.panel.visible:
            context = ui.characters.panel.context
            if context is None or context[0] != "group":
                return None
            return self._appoint("appoint_group")
        return ui.marches.leader_button.rect if len(ui.marches.selector.group) >= 2 else None

    def _urgence(self, tutorial):
        panel = self._ui.characters.panel
        return panel.zone_rect(("emergency", "defend")) if panel.visible else None

    def _reprendre(self, tutorial):
        ui = self._ui
        led = any(ui.characters.leader_of(u) for u in ui.marches.selector.chosen)
        return ui.marches.leader_button.rect if led and ui.marches.rect.width else None

    def _mine(self) -> list:
        return self._ui.game_engine.characters.of(PLAYER)

    # ---------- Gouverner ----------

    def _revolte(self, tutorial):
        return self._ui.city_panel.appease_rect() if self._ui.city_panel.visible else None

    def _file(self, tutorial):
        ui = self._ui
        return ui.research_panel.card_rect("urbanisme") if ui.research_panel.visible else None
