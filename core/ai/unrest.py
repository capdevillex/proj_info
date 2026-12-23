"""Apaisement des révoltes par les IA : payer quand la révolte coûterait plus cher."""

from config import GameConfig as gc
from core.systems.events import UNREST
from core.systems.networks import network_of
from core.systems.unrest import appease_cost, revolt_losses, revolt_turns, troubled_city, unrest_in

INHABITANT_VALUE = 5  # or que vaut l'habitant qu'une révolte ferait perdre
FULL_STOCK = 0.8  # part de la capacité au-delà de laquelle un matériau ne vaut que sa conversion


def revolt_price(state, city) -> float:
    """Équivalent en or de ce que la révolte d'une ville coûtera encore."""
    event, network = unrest_in(state, city), network_of(state, city)
    per_turn = 0.0
    for resource, amount in revolt_losses(state, city).items():
        if resource == "gold":
            per_turn += amount
        elif network[resource] >= FULL_STOCK * network.capacity(resource):
            per_turn += amount / gc.CITY_CONVERSION_RATE
        else:
            per_turn += amount * gc.EXCHANGE_PRICES[resource] / gc.EXCHANGE_LOT
    saves_inhabitant = event.kind == UNREST and city.population > 1
    return per_turn * revolt_turns(event) + INHABITANT_VALUE * saves_inhabitant


def calm_revolt(state, engine, kingdom_id: int) -> bool:
    """Apaise la ville troublée du royaume si cela rapporte plus que cela ne coûte."""
    city = troubled_city(state, kingdom_id)
    if city is None or revolt_price(state, city) <= appease_cost(state, city)["gold"]:
        return False
    return engine.appease_city(city, kingdom_id)
