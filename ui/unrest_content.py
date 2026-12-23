"""Textes sur les révoltes : ville troublée, perte prévue et prix pour l'apaiser."""

from core.systems.events import UNREST
from core.systems.unrest import appease_cost, revolt_losses, revolt_turns, unrest_in
from ui.palette import C_GOLD, C_RED, C_TEXT


def turns_text(count: int) -> str:
    return f"{count} tour{'s' if count > 1 else ''}"


def unrest_label(state, city) -> str:
    """Situation d'une ville troublée, en deux mots."""
    event = unrest_in(state, city)
    if event.kind == UNREST:
        return "Révolte imminente"
    return f"Révolte : {turns_text(event.turns_left)}"


def unrest_title(state, city) -> str:
    """Situation d'une ville troublée, avec la durée de la révolte et l'habitant qu'elle emportera."""
    event = unrest_in(state, city)
    if event.kind == UNREST:
        lost = ", 1 habitant" if city.population > 1 else ""
        return f"Révolte à la fin de ce tour : {turns_text(revolt_turns(event))}{lost}"
    return f"En révolte, encore {turns_text(event.turns_left)}"


def loss_text(state, city) -> str:
    """Ce que la révolte coûte à chaque tour."""
    losses = revolt_losses(state, city)
    gold = losses.pop("gold", 0)
    parts = [f"{gold:g} or"] if gold else []
    if losses:
        total = sum(losses.values())
        parts.append(f"{total:g} matériau{'x' if total > 1 else ''}")
    return f"Perte : {' et '.join(parts) or 'rien'} par tour"


def unrest_lines(state, city) -> list:
    """Lignes d'infobulle d'une ville troublée, vides si elle est calme."""
    if unrest_in(state, city) is None:
        return []
    return [
        (unrest_title(state, city), C_RED),
        (loss_text(state, city), C_TEXT),
        (f"Clic droit pour l'apaiser : {appease_cost(state, city)['gold']} or", C_GOLD),
    ]
