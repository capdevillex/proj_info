"""
Phalange côté interface : pourquoi on peut ou non la former, la confirmation, puis l'ordre.

Deux entrées : le clic droit sur un soldat, qui appelle ses voisins, et le bouton du panneau de
sélection pour trois soldats choisis. Les règles et leurs refus viennent de
core/systems/formation.py.
"""

from ui.march_desk import choose_units
from ui.palette import C_GREEN, C_RED, C_TEXT, C_TEXT_DIM
from ui.tooltip_content import TooltipSection
from world.unit import Phalanx, UnitType

TITLE = "Former une phalange"


def plan_lines(state, plan) -> list:
    """Ce que sera la phalange : [(texte, couleur)]."""
    whole = plan.hp >= Phalanx.BASE_HP
    lines = [
        (f"PV : {plan.hp:.0f}/{Phalanx.BASE_HP}, ceux des {Phalanx.RANKS} soldats",
         C_GREEN if whole else C_TEXT),
        (f"Attaque {Phalanx.BASE_ATTACK}, défense {Phalanx.BASE_DEFENSE}, "
         f"mouvement {Phalanx.MAX_DISTANCE}", C_TEXT),
        (f"Entretien : {plan.upkeep:g} or par tour, comme avant", C_TEXT),
        ("Un seul coup par tour, sur une seule tuile", C_TEXT_DIM),
        ("Son tour sera fini ; elle ne se sépare plus", C_TEXT_DIM),
    ]
    left = {soldier.tile_id for soldier in plan.soldiers[1:]}
    lines += [
        (f"{city.name} restera sans garnison", C_RED)
        for city in state.cities if city.center_tile_id in left
    ]
    return lines


class FormationDesk:
    """Phalanges formées par le joueur."""

    def __init__(self, ui_manager):
        self._ui = ui_manager

    def candidates(self, units) -> list:
        """Soldats concernés par un clic droit sur ces unités, le premier donnant sa tuile.

        Un soldat d'une sélection de trois entraîne les deux autres ; sinon, il appelle ses voisins.
        """
        soldier = next((unit for unit in units if unit.unit_type is UnitType.SOLDIER
                        and self._ui.can_control(unit.owner)), None)
        if soldier is None:
            return []
        group = self._ui.marches.selector.group
        if soldier in group and self.is_choice(group):
            return [soldier, *(unit for unit in group if unit is not soldier)]
        return [soldier]

    @staticmethod
    def is_choice(group) -> bool:
        """La sélection compte exactement les soldats d'une phalange."""
        return len(group) == Phalanx.RANKS and all(u.unit_type is UnitType.SOLDIER for u in group)

    def _plan(self, soldiers):
        # En mode Admin, on agit au nom du royaume des soldats
        return self._ui.game_engine.phalanx_plan(soldiers, soldiers[0].owner, soldiers[0])

    def refusal(self, soldiers) -> str | None:
        """Pourquoi ces soldats ne peuvent pas se réunir, ou None."""
        return self._plan(soldiers).error

    def tooltip(self, soldiers) -> TooltipSection:
        """Infobulle de l'entrée du menu et du bouton."""
        plan = self._plan(soldiers)
        if plan.error is not None:
            return TooltipSection(TITLE, ((plan.error, C_RED),))
        return TooltipSection(TITLE, tuple(plan_lines(self._ui.game_engine.state, plan)))

    def ask(self, soldiers) -> None:
        """Demande confirmation, ou dit pourquoi c'est impossible."""
        ui, plan = self._ui, self._plan(soldiers)
        if plan.error is not None:
            ui.audio.play("refuse")
            ui.notifications.push(f"Phalange : {plan.error}", "danger")
            return
        ui.diplomacy.dialog.ask(
            f"{TITLE} ?", plan_lines(ui.game_engine.state, plan),
            "Former", lambda: self._form(plan.soldiers), icon="shield",
        )

    def _form(self, soldiers) -> None:
        ui = self._ui
        phalanx = ui.game_engine.form_phalanx(soldiers, soldiers[0].owner, soldiers[0])
        if phalanx is None:
            return
        choose_units(ui.marches.selector, [phalanx], ui.game_engine.state)
        ui.notifications.push(f"Phalange formée : {phalanx.hp:.0f} PV", "success")
        ui.mark_dirty()
