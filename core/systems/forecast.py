"""
Prévisions des inventaires d'un royaume : ce que le prochain tour changera, sans rien modifier.

Les règles sont celles de core/systems/economy.py, avec les productions du dernier tour : un
événement ou un chantier peut encore changer le résultat.
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from config import GameConfig as gc
from core.systems.diplomacy import income as diplomatic_income
from core.systems.economy import Economy
from core.systems.networks import Network, city_networks
from core.treasury import MATERIALS
from world.city import City

FAMINE_HORIZON = 10  # tours sur lesquels une pénurie est annoncée


def material_change(network: Network, resource: str) -> float:
    """Production d'un réseau par tour, nourriture des habitants déduite."""
    produced = sum(city.production.get(resource, 0) for city in network.cities)
    if resource == "food":
        produced -= sum(city.food_consumption for city in network.cities)
    return produced


def gold_change(state, owner: int) -> float:
    """Or que gagne un royaume par tour, diplomatie comprise et entretien déduit.

    Les surplus convertis n'y sont pas."""
    produced = sum(city.production.get("gold", 0) for city in state.get_cities_by_owner(owner))
    if state.diplomacy.relations:
        produced += diplomatic_income(state, owner)
    roster = getattr(state, "roster", None)
    salaries = roster.salaries(owner) if roster else 0
    return produced - Economy.upkeep_by_kingdom(state).get(owner, 0) - salaries


@dataclass(frozen=True)
class NetworkForecast:
    """Prochain tour d'un réseau de villes."""

    network: Network
    change: Dict[str, float]  # production nette de chaque matériau
    converted: Dict[str, int]  # unités changées en or
    lost: Dict[str, float]  # unités perdues faute de place, sans les ressources épargnées
    famine_in: Optional[int]  # tours avant la famine, None si elle n'est pas en vue

    @property
    def gold(self) -> int:
        """Pièces d'or que donnera le surplus converti."""
        units = sum(city.converted for city in self.network.cities) + sum(self.converted.values())
        return units // gc.CITY_CONVERSION_RATE


def forecast(network: Network) -> NetworkForecast:
    """Prévoit le prochain tour d'un réseau, et la famine s'il puise dans sa nourriture."""
    change = {resource: material_change(network, resource) for resource in MATERIALS}
    stock = {resource: network[resource] for resource in MATERIALS}
    famine_in = None
    if change["food"] < 0:
        left = stock
        for turn in range(1, FAMINE_HORIZON + 1):
            if left["food"] + change["food"] < 0:
                famine_in = turn
                break
            left, _, _ = _next_turn(network, left, change)
    _, converted, lost = _next_turn(network, stock, change)
    return NetworkForecast(network, change, converted, lost, famine_in)


def _next_turn(network: Network, stock: dict, change: dict) -> Tuple[dict, dict, dict]:
    """Un tour de production, de conversion et de stockage : (stock, converti, perdu)."""
    produced = {name: max(0, stock[name] + change[name]) for name in MATERIALS}
    converted = network.planned_conversion(produced)
    kept, lost = {}, {}
    for name in MATERIALS:
        amount = produced[name] - converted[name]
        kept[name] = min(amount, network.capacity(name))
        if amount > kept[name]:
            lost[name] = amount - kept[name]
    return kept, converted, lost


@dataclass(frozen=True)
class KingdomForecast:
    """Prochain tour de tous les inventaires d'un royaume."""

    networks: List[NetworkForecast]
    gold: float
    gold_capacity: int
    gold_change: float  # production moins entretien

    @property
    def gold_converted(self) -> int:
        """Or que donneront les surplus de matériaux."""
        return sum(network.gold for network in self.networks)

    @property
    def gold_unpaid(self) -> float:
        """Part de l'entretien que le trésor ne pourra pas payer."""
        return max(0, -(self.gold + self.gold_change))

    @property
    def gold_lost(self) -> float:
        """Or perdu faute de place dans le trésor."""
        paid = max(0, self.gold + self.gold_change)
        return max(0, paid + self.gold_converted - self.gold_capacity)


def kingdom_forecast(state, owner: int) -> KingdomForecast:
    """Prévoit le prochain tour de tous les réseaux d'un royaume, et de son trésor."""
    networks = [forecast(network) for network in city_networks(state, owner)]
    if not networks:
        return KingdomForecast([], state.player_resources[owner]["gold"], 0, 0)
    first = networks[0].network
    return KingdomForecast(
        networks, first["gold"], first.capacity("gold"), gold_change(state, owner)
    )


def warehouse_plan(state, owner: int) -> Tuple[List[City], Dict[str, int]]:
    """Entrepôts que le royaume peut améliorer d'un niveau en une fois, et leur prix total.

    Chaque réseau paie les siens et l'or est commun. Les entrepôts les plus petits, qui sont
    les moins chers, passent en premier ; à niveau égal, l'ordre de fondation décide.
    """
    networks = city_networks(state, owner)
    stocks = {city.id: stock for network in networks
              for stock in [dict(network)] for city in network.cities}
    gold = networks[0]["gold"] if networks else 0
    chosen, total = [], {}
    cities = [city for city in state.cities if city.owner == owner and city.warehouse_cost]
    for city in sorted(cities, key=lambda c: c.warehouse):
        cost, stock = city.warehouse_cost, stocks[city.id]
        available = {**stock, "gold": gold}
        if any(available[name] < amount for name, amount in cost.items()):
            continue
        chosen.append(city)
        for name, amount in cost.items():
            total[name] = total.get(name, 0) + amount
            if name == "gold":
                gold -= amount
            else:
                stock[name] -= amount
    return chosen, total
