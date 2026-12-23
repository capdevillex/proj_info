"""Ce que gouverneurs et généraux ont en commun pour lever des troupes."""

from typing import Optional, Tuple

from core.ai.relief import relieve
from core.characters.model import LIMITS
from core.systems.forecast import gold_change
from world.unit import UNIT_CLASS_MAP, UnitType

_EMERGENCY_GOLD = 40  # trésor qui permet de lever une troupe à perte quand le danger presse


def strength(units) -> float:
    """Nombre de troupes en bonne santé que représentent ces unités."""
    return sum(unit.RANKS * unit.hp / unit.BASE_HP for unit in units)


def wanted_type(turn, character, tile_id: int, urgent: bool) -> Tuple[Optional[UnitType], str]:
    """Type à recruter parmi ceux permis, le moins représenté d'abord ; sinon, pourquoi aucun."""
    settings, engine = character.settings, turn.engine
    mine = [u.unit_type for u in turn.state.units if u.id in character.units]
    names = settings["troops"]
    if not names:
        return None, "aucun type d'unité n'est permis"
    ordered = sorted(names, key=lambda n: (mine.count(UnitType[n]), names.index(n)))
    if urgent and "SOLDIER" in names:
        ordered = ["SOLDIER", *(n for n in ordered if n != "SOLDIER")]
    reason = ""
    for name in ordered:
        unit_type = UnitType[name]
        cost = engine.unit_cost(unit_type)
        if settings["recruit"] == LIMITS and cost["gold"] > settings["limit_price"]:
            reason = reason or "prix au-dessus de la limite"
            continue
        refused = turn.hand.refusal(cost, engine.paying_network(tile_id, character.owner))
        if refused is None:
            return unit_type, ""
        reason = reason or refused
    return None, reason


def affordable_upkeep(turn, character, unit_type: UnitType, urgent: bool) -> bool:
    """Le royaume peut entretenir une unité de plus sans courir à la faillite."""
    state, settings = turn.state, character.settings
    upkeep = UNIT_CLASS_MAP[unit_type].UPKEEP_COST
    if settings["recruit"] == LIMITS:
        total = sum(u.upkeep_cost for u in state.units if u.id in character.units)
        if total + upkeep > settings["limit_upkeep"]:
            return False
    if gold_change(state, character.owner) - upkeep >= 0:
        return True
    return urgent and state.player_resources[character.owner]["gold"] >= _EMERGENCY_GOLD


def deliver(turn, character, units, cities=None) -> set:
    """Lance ses unités contre ceux qui occupent ces villes, même à perte : au tour de
    l'occupant, la ville serait prise. Rend les unités employées."""
    view = turn.view
    return relieve(
        turn.state, turn.hand, character.owner, units, view.reach, view.move,
        lambda unit, tile_id: view.step(unit, view.field([tile_id], unit.unit_type)),
        view.refresh, cities,
    )
