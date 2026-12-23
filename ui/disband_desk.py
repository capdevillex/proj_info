"""
Démobilisation côté interface : la demande de confirmation, puis l'ordre donné au moteur.

Deux entrées : le clic droit sur une tuile, et la touche Suppr pour la sélection. Les règles et
leurs refus viennent de core/systems/disband.py.
"""

from collections import Counter

from ui.labels import resource_label, unit_label
from ui.palette import C_GOLD, C_GREEN, C_RED, C_TEXT, C_TEXT_DIM
from ui.tooltip_content import TooltipSection


def _plural(count: int, word: str) -> str:
    return f"{count} {word}{'s' if count > 1 else ''}"


def _named(units) -> str:
    """« Soldat », ou « 3 unités »."""
    return unit_label(units[0].unit_type) if len(units) == 1 else _plural(len(units), "unité")


def _materials_line(plan) -> tuple:
    if not plan.materials:
        return "Aucun matériau rendu", C_TEXT_DIM
    amounts = ", ".join(f"{n} {resource_label(name).lower()}" for name, n in plan.materials.items())
    return f"Matériaux rendus : {amounts}", C_GREEN


def plan_lines(state, plan) -> list:
    """Conséquences d'une démobilisation : [(texte, couleur)]."""
    lines = []
    if len(plan.units) > 1:
        kinds = Counter(unit_label(unit.unit_type) for unit in plan.units)
        lines.append((", ".join(f"{n} × {name}" for name, n in kinds.most_common()), C_TEXT))
    lines += [
        (f"Entretien : {plan.upkeep:g} or de moins par tour", C_GREEN)
        if plan.upkeep else ("Aucun entretien à économiser", C_TEXT_DIM),
        _materials_line(plan),
        ("L'or du recrutement est perdu", C_TEXT),
    ]
    tiles = {unit.tile_id for unit in plan.units}
    for city in state.cities:
        if city.center_tile_id in tiles:
            lines.append((f"{city.name} restera sans garnison", C_RED))
    for reason, count in Counter(plan.refused.values()).items():
        lines.append((f"{_plural(count, 'unité')} de côté : {reason[0].lower()}{reason[1:]}", C_GOLD))
    return lines


class DisbandDesk:
    """Renvoi d'unités par le joueur."""

    def __init__(self, ui_manager):
        self._ui = ui_manager

    def _plan(self, units):
        # En mode Admin, on agit au nom du royaume des unités
        return self._ui.game_engine.disband_plan(units, units[0].owner)

    def candidates(self, units) -> list:
        """Unités de la liste que l'on peut faire agir, d'un même royaume."""
        units = [unit for unit in units if self._ui.can_control(unit.owner)]
        return [unit for unit in units if unit.owner == units[0].owner]

    def refusal(self, units) -> str | None:
        """Pourquoi aucune de ces unités ne peut partir, None si l'une au moins le peut."""
        plan = self._plan(units)
        return None if plan.units else next(iter(plan.refused.values()))

    def tooltip(self, units) -> TooltipSection:
        """Infobulle de l'entrée du menu."""
        plan = self._plan(units)
        if not plan.units:
            return TooltipSection("Démobiliser", ((next(iter(plan.refused.values())), C_RED),))
        return TooltipSection("Démobiliser", tuple(plan_lines(self._ui.game_engine.state, plan)))

    def ask(self, units) -> None:
        """Demande confirmation pour renvoyer des unités, ou dit pourquoi c'est impossible."""
        ui, units = self._ui, self.candidates(units)
        if not units:
            ui.notifications.push("Démobiliser : sélectionnez d'abord vos unités", "info")
            return
        plan = self._plan(units)
        if not plan.units:
            ui.audio.play("refuse")
            ui.notifications.push(f"Démobiliser : {next(iter(plan.refused.values()))}", "danger")
            return
        ui.diplomacy.dialog.ask(
            f"Démobiliser : {_named(plan.units)} ?", plan_lines(ui.game_engine.state, plan),
            "Démobiliser", lambda: self._disband(plan.units), icon="flag",
        )

    def _disband(self, units) -> None:
        ui = self._ui
        done = ui.game_engine.disband_units(units, units[0].owner)
        if not done.units:
            return
        ended = "e" * (len(done.units) > 1) + "s" * (len(done.units) > 1)
        saved = f" : {done.upkeep:g} or économisé par tour" if done.upkeep else ""
        ui.notifications.push(f"{_named(done.units)} démobilisé{ended}{saved}", "info")
        ui.diplomacy.mark_changed()
        ui.mark_dirty()
