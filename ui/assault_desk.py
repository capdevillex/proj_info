"""
Attaque de groupe à l'écran : prévision au survol, une seule confirmation, puis les coups.

Un clic du groupe sur une tuile tenue par l'unité visible d'un autre royaume est toujours une
attaque, jamais une destination. Les règles sont dans core/systems/assault.py. En paix, la
confirmation est celle de la déclaration de guerre, complétée par la prévision.
"""

from collections import Counter

from core.relations import are_hostile
from core.systems import diplomacy as rules
from core.systems.assault import forecast, strike
from core.systems.combat import Combat
from ui.blows import BlowReport
from ui.labels import unit_label
from ui.palette import C_GREEN, C_RED, C_TEXT, C_TEXT_DIM
from ui.tooltip_content import TooltipSection
from ui.ui_utils import compute_tile_size
from ui.view_mode import is_tile_visible, visible_units


def _units(count: int) -> str:
    return f"{count} unité{'s' if count > 1 else ''}"


class AssaultDesk:
    """Ce que le groupe sélectionné peut attaquer."""

    def __init__(self, ui_manager):
        self._ui = ui_manager
        self._key = self._forecast = None

    @property
    def _state(self):
        return self._ui.game_engine.state

    def defender(self, tile):
        """Unité étrangère visible que viserait un clic du groupe, None sinon."""
        for unit in visible_units(self._state, tile)[:1]:
            return unit if unit.owner != self._state.current_player else None
        return None

    def forecast(self, group, tile):
        """Prévision, gardée tant que rien ne change. None si aucun ennemi n'est visé."""
        if len(group) < 2 or tile is None:
            return None
        key = self._ui.renderer.version, tuple(unit.id for unit in group), tile.id
        if key != self._key:
            found = self.defender(tile) is not None
            self._key = key
            self._forecast = forecast(self._state, group, tile.id) if found else None
        return self._forecast

    # ---------- Textes ----------

    @staticmethod
    def _refusal(plan) -> str:
        """Pourquoi personne ne peut frapper, vide sinon."""
        if plan.blows:
            return ""
        if plan.far:
            return "Aucune unité à portée : approchez d'abord"
        if plan.spent:
            return "Ces unités ont déjà attaqué ce tour-ci"
        return "Ces unités n'ont pas d'arme"

    def _zone_victims(self, plan) -> int:
        """Autres ennemis visibles que toucheraient les tirs de zone."""
        state = self._state
        return len({
            victim for blow in plan.blows
            for victim, _ in Combat.compute_splash(state, blow.attacker, plan.defender)
            if is_tile_visible(state, victim.tile_id)
        })

    def _lines(self, plan) -> list:
        """Issue prévue, puis unités qui ne frapperont pas."""
        lines, count = [], len(plan.blows)
        if count:
            blows = f"{count} coup{'s' if count > 1 else ''}"
            if plan.remaining:
                lines.append((f"{blows} : il lui resterait {max(1, round(plan.remaining))} PV sur "
                              f"{max(1, round(plan.defender.hp))}", C_TEXT))
            else:
                lines.append((f"{blows} : la cible tombe", C_GREEN))
            counter = sum(min(blow.counter, blow.attacker.hp) for blow in plan.blows)
            if counter:
                lines.append((f"Riposte : {max(1, round(counter))} dégâts en tout", C_TEXT))
            else:
                lines.append(("Riposte : aucune", C_GREEN))
            if plan.losses:
                lost = Counter(unit_label(unit.unit_type) for unit in plan.losses)
                names = ", ".join(f"{n} × {name}" for name, n in lost.items())
                lines.append((f"Pertes prévues : {names}", C_RED))
            victims = self._zone_victims(plan)
            if victims:
                lines.append((f"Dégâts de zone : {_units(victims)} autour", C_TEXT))
        idle = [
            (plan.spared, "ne frapperont que si besoin" if len(plan.spared) > 1
             else "ne frappera que si besoin"),
            (plan.far, "hors de portée"), (plan.spent, "ayant déjà attaqué"),
            (plan.unarmed, "sans arme"),
        ]
        lines += [(f"{_units(len(units))} {why}", C_TEXT_DIM) for units, why in idle if units]
        return lines

    def tooltip(self, group, tile) -> list:
        """Section d'infobulle, vide si aucun ennemi n'est visé."""
        plan = self.forecast(group, tile)
        if plan is None:
            return []
        refusal, lines = self._refusal(plan), []
        if refusal:
            lines.append((refusal, C_RED))
        elif not are_hostile(self._state, self._state.current_player, plan.defender.owner):
            error = rules.war_error(self._state, self._state.current_player, plan.defender.owner)
            lines.append((error or "Il faudrait déclarer la guerre", C_RED))
        else:
            count = len(plan.blows) + len(plan.spared)
            lines.append((f"Clic gauche : attaquer, {_units(count)} à portée", C_GREEN))
        return [TooltipSection("Attaque de groupe", tuple(lines + self._lines(plan)), C_RED)]

    # ---------- Actions ----------

    def click(self, group, tile) -> bool:
        """Clic gauche du groupe. True s'il vise une unité étrangère, donc s'il est traité ici."""
        plan, ui, state = self.forecast(group, tile), self._ui, self._state
        if plan is None:
            return False
        refusal, player = self._refusal(plan), state.current_player
        if refusal:
            ui.audio.play("refuse")
            ui.notifications.push(refusal, "info")
            return True
        group, lines = list(group), self._lines(plan)

        def attack():
            self._attack(group, tile.id)

        if are_hostile(state, player, plan.defender.owner):
            who = unit_label(plan.defender.unit_type)
            name = rules.known_name(state, player, plan.defender.owner)
            ui.diplomacy.dialog.ask(f"Attaquer ensemble : {who} ({name}) ?", lines, "Attaquer", attack)
        else:
            ui.diplomacy.ask_war(player, plan.defender.owner, attack, lines)
        return True

    def _attack(self, group, tile_id: int) -> None:
        """Porte tous les coups, et garde les survivants sélectionnés."""
        ui, report = self._ui, BlowReport(self._ui)
        count, fallen, lost = 0, False, 0
        for attacker, origin, result in strike(ui.game_engine, group, tile_id):
            report.add(attacker, origin, tile_id, result)
            count += 1
            fallen = result["defender_killed"]
            lost += result["attacker_killed"]
        report.show(compute_tile_size(ui.screen_width, ui.screen_height, self._state.map))
        text = f"Attaque de groupe : {'cible détruite' if fallen else 'la cible résiste'}"
        if lost:
            text += f", {_units(lost)} perdue{'s' if lost > 1 else ''}"
        if count:
            ui.notifications.push(text, "danger" if lost else "info")
        ui.marches.select([unit for unit in group if unit in self._state.units])
        ui.renderer.clear_cache()
