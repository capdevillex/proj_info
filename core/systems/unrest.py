"""
Apaisement d'une ville révoltée, ou sur le point de l'être.

Payer met fin aux troubles sur-le-champ : la ville produit de nouveau dès la fin du tour. Payer
pendant l'alerte évite toute la révolte, habitant perdu compris. Le prix dépend des tours de
révolte évités et de la taille de la ville, pas de ce qu'elle produit : il est proche de la perte
moyenne, si bien qu'apaiser une ville riche rapporte et qu'apaiser une ville pauvre coûte.
"""

from typing import Dict, Optional

from config import GameConfig as gc
from core.systems.economy import CRAFTED_MATERIALS
from core.systems.events import REVOLT, UNREST, ActiveEvent
from world.city import City


def unrest_in(state, city: City) -> Optional[ActiveEvent]:
    """Révolte en cours ou imminente d'une ville, None si elle est calme."""
    return next((
        event for event in getattr(state, "active_events", ())
        if event.kind in (REVOLT, UNREST) and event.city_id == city.id
        and event.kingdom_id == city.owner
    ), None)


def troubled_city(state, kingdom_id: int) -> Optional[City]:
    """Ville révoltée ou sur le point de l'être ; un royaume n'en a jamais plus d'une."""
    for event in getattr(state, "active_events", ()):
        if event.kind in (REVOLT, UNREST) and event.kingdom_id == kingdom_id:
            city = state.get_city_by_id(event.city_id)
            if city is not None and city.owner == kingdom_id:
                return city
    return None


def revolt_turns(event: ActiveEvent) -> int:
    """Productions que la révolte fera perdre si personne n'intervient."""
    return gc.EVENT_DURATIONS[REVOLT] if event.kind == UNREST else event.turns_left


def appease_cost(state, city: City) -> Optional[Dict[str, int]]:
    """Prix pour apaiser une ville, None si elle est calme."""
    event = unrest_in(state, city)
    if event is None:
        return None
    per_turn = gc.APPEASE_BASE_GOLD + city.population // gc.APPEASE_INHABITANTS_PER_GOLD
    return {"gold": revolt_turns(event) * per_turn}


def revolt_losses(state, city: City) -> Dict[str, float]:
    """Production que la ville perd à chaque tour de révolte, par ressource."""
    shown = city.production
    city.calculate_production(state.map)  # celle d'une ville calme
    normal, city.production = city.production, shown
    losses = {}
    for resource, amount in normal.items():
        least = 1 if resource in CRAFTED_MATERIALS else 0
        left = amount if resource == "food" else int(amount * gc.EVENT_REVOLT_FACTOR)
        lost = max(least, amount) - max(least, left)
        if lost > 0:
            losses[resource] = lost
    return losses
