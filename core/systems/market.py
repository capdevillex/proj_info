"""
Ce que vaut un lot de matériau pour un royaume : les prix auxquels une IA vend et achète.

Le prix suit les stocks par rapport à la capacité et les besoins réels : famine, constructions et
entrepôts à venir, or et entretien. Il ne prend que quelques valeurs (PRICE_LEVELS), pour ne pas
trahir les chiffres exacts d'un royaume. Une IA vend toujours plus cher qu'elle n'achète, et un
royaume ne peut pas revendre aussitôt ce qu'il vient d'acheter (voir diplomacy.py) : acheter ici
pour revendre là ne rapporte donc rien le même tour.

Fonctions pures : l'interface montre ces prix avant toute offre, les IA s'y tiennent.
"""

import math
from typing import Optional

from config import GameConfig as gc
from core.systems.economy import Economy
from world.biome import Biome
from world.construction import Farm, Mine, Scierie
from world.resources import Resource

PRICE_LEVELS = (0.6, 0.8, 1.0, 1.4, 2.0, 3.0)  # multiples du prix de référence


def _food_balance(state, kingdom_id: int) -> float:
    """Nourriture que gagne le royaume par tour, habitants nourris ; négative s'il puise."""
    return sum(
        city.production.get("food", 0) - city.food_consumption
        for city in state.get_cities_by_owner(kingdom_id)
    )


def _planned(state, kingdom_id: int, resource: str) -> int:
    """Matériau que demandent les bâtiments à élever sur ses tuiles et le prochain entrepôt."""
    total, upgrades = 0, []
    for city in state.get_cities_by_owner(kingdom_id):
        if city.warehouse_cost is not None:
            upgrades.append(city.warehouse_cost.get(resource, 0))
        for tile_id in city.tile_ids:
            tile = state.map.tiles[tile_id]
            if tile.building is not None or tile.is_water() or tile.resource is Resource.NONE:
                continue
            kind = tile.resource.name[:-1]
            if kind == "WOOD" and tile.biome is Biome.FOREST:
                total += Scierie.COST.get(resource, 0)
            elif kind == "FOOD" and tile.biome in (Biome.PLAIN, Biome.FOREST):
                total += Farm.COST.get(resource, 0)
            elif kind in ("STONE", "IRON", "GOLD"):
                total += Mine.COST.get(resource, 0)
    return min(total, gc.MARKET_PLANNED_MAX) + min(upgrades, default=0)


def need(state, kingdom_id: int, resource: str) -> float:
    """Quantité qu'un royaume veut garder, sans dépasser ce qu'il peut stocker."""
    wanted = gc.MARKET_NEEDS[resource]
    if resource == "food":
        wanted += max(0, -_food_balance(state, kingdom_id)) * gc.MARKET_FOOD_HORIZON
    else:
        wanted += _planned(state, kingdom_id, resource)
    return min(wanted, 0.6 * state.player_resources[kingdom_id].capacity(resource))


def starving(state, kingdom_id: int) -> bool:
    """Les réserves de nourriture ne couvrent plus les prochains tours."""
    balance = _food_balance(state, kingdom_id)
    stock = state.player_resources[kingdom_id]["food"]
    return balance < 0 and stock < -balance * gc.MARKET_FAMINE_TURNS


def short_of_gold(state, kingdom_id: int) -> bool:
    """Le trésor ne couvre pas quelques tours d'entretien."""
    upkeep = Economy.upkeep_by_kingdom(state).get(kingdom_id, 0)
    return state.player_resources[kingdom_id]["gold"] < upkeep * gc.MARKET_UPKEEP_TURNS


def level(state, kingdom_id: int, resource: str) -> float:
    """Multiple du prix de référence que ce royaume attache à un matériau."""
    if resource == "food" and starving(state, kingdom_id):
        return PRICE_LEVELS[-1]
    stock = state.player_resources[kingdom_id]
    wanted = need(state, kingdom_id, resource)
    shortage = max(0.0, 1 - stock[resource] / wanted) if wanted else 0.0
    fill = stock[resource] / max(1, stock.capacity(resource))
    value = 1 + 2 * shortage - max(0.0, fill - 0.4)
    return min(PRICE_LEVELS, key=lambda step: abs(step - value))


def quote(state, kingdom_id: int, resource: str, sells: bool) -> int:
    """Or qu'une IA demande (sells) ou offre pour un lot."""
    value = gc.EXCHANGE_PRICES[resource] * level(state, kingdom_id, resource)
    if sells:
        price = math.ceil(value * (1 + gc.MARKET_MARGIN) - 1e-9)
        # Qui manque d'or brade ce qu'il a en trop
        if short_of_gold(state, kingdom_id):
            price = math.ceil(price * (1 - gc.MARKET_MARGIN) - 1e-9)
        return max(2, price)
    return max(1, math.floor(value * (1 - gc.MARKET_MARGIN) + 1e-9))


def refusal(state, kingdom_id: int, resource: str, sells: bool, price: int) -> Optional[str]:
    """Raison, sans chiffre, pour laquelle une IA ne conclut pas cet échange ; None sinon."""
    stock = state.player_resources[kingdom_id]
    capacity = max(1, stock.capacity(resource))
    wanted = need(state, kingdom_id, resource)
    if sells:
        if resource == "food" and starving(state, kingdom_id):
            return "Notre peuple a faim : nous n'avons rien à vendre"
        left = stock[resource] - gc.EXCHANGE_LOT
        if left < 0.5 * wanted or left < 0.25 * capacity:
            return "Nous en avons besoin nous-mêmes"
        return None
    if resource == "food" and starving(state, kingdom_id):
        return None
    if stock[resource] >= wanted and stock[resource] >= 0.5 * capacity:
        return "Nos réserves en regorgent"
    if stock["gold"] - price < Economy.upkeep_by_kingdom(state).get(kingdom_id, 0):
        return "Nos caisses sont trop maigres"
    return None
