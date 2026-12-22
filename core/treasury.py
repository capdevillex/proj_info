"""
Stock d'un royaume, vu comme la somme de ce que gardent ses villes.

Chaque ville garde une part des ressources (City.stock) ; core/systems/networks.py dit lesquelles
sont mises en commun. GameState.player_resources[royaume]
reste la façon simple de lire un total ; ce n'est qu'une vue, qui ne stocke rien. Seul un
royaume sans ville garde ses ressources dans une bourse, versée à sa première ville.
"""

from collections.abc import Mapping, MutableMapping
from typing import Dict, Iterator, List

MATERIALS = ("food", "wood", "stone", "iron")  # tout ce qui n'est pas la monnaie
RESOURCES = (*MATERIALS, "gold")


def shares(total: float, weights: List[int]) -> List[float]:
    """Partage un total entier en parts entières, proportionnelles aux poids."""
    parts, given, weight = [], 0, 0
    for w in weights:
        weight += w
        reached = total * weight // sum(weights)
        parts.append(reached - given)
        given = reached
    parts[-1] += total - given  # fraction d'un total qui ne serait pas entier
    return parts


def withdraw_shared(cities: List, resource: str, amount: float) -> float:
    """Prélève une ressource sur plusieurs villes, à proportion de ce que chacune possède.

    Returns:
        Ce qui n'a pas pu être prélevé.
    """
    total = sum(city.stock[resource] for city in cities)
    if amount >= total:
        for city in cities:
            city.stock[resource] = 0
        return amount - total
    missing = amount
    for city in cities:
        share = min(missing, int(amount * city.stock[resource] / total))
        city.stock[resource] -= share
        missing -= share
    # Reste des arrondis : aux plus riches
    for city in sorted(cities, key=lambda c: -c.stock[resource]):
        share = min(missing, city.stock[resource])
        city.stock[resource] -= share
        missing -= share
    return 0


class KingdomStock(MutableMapping):
    """Ressources d'un royaume : {ressource: total}."""

    def __init__(self, state, owner: int):
        self._state = state
        self._owner = owner
        self._purse: Dict[str, float] = dict.fromkeys(RESOURCES, 0)

    def settle(self) -> List:
        """Verse la bourse à la première ville, s'il y en a une ; retourne les villes."""
        cities = [city for city in self._state.cities if city.owner == self._owner]
        if cities and any(self._purse.values()):
            for resource, amount in self._purse.items():
                cities[0].stock[resource] += amount
                self._purse[resource] = 0
        return cities

    def __getitem__(self, resource: str) -> float:
        cities = self.settle()
        if cities:
            return sum(city.stock[resource] for city in cities)
        return self._purse[resource]

    def __setitem__(self, resource: str, amount: float) -> None:
        """Fixe un total : une hausse va à la première ville, une baisse est répartie."""
        cities = self.settle()
        if not cities:
            self._purse[resource] = amount
            return
        change = amount - sum(city.stock[resource] for city in cities)
        if change >= 0:
            cities[0].stock[resource] += change
        else:
            withdraw_shared(cities, resource, -change)

    def __delitem__(self, resource: str) -> None:
        raise TypeError("Une ressource ne peut pas être retirée du stock d'un royaume")

    def __iter__(self) -> Iterator[str]:
        return iter(RESOURCES)

    def __len__(self) -> int:
        return len(RESOURCES)

    def capacity(self, resource: str) -> int:
        """Total que les villes du royaume peuvent garder."""
        return sum(city.capacity(resource) for city in self.settle())

    def __repr__(self) -> str:
        return f"KingdomStock({self._owner}, {dict(self)})"


class Treasury(MutableMapping):
    """Stocks de tous les royaumes : {kingdom_id: KingdomStock}."""

    def __init__(self, state, amounts: Mapping = {}):
        self._state = state
        self._stocks: Dict[int, KingdomStock] = {}
        for owner, stock in amounts.items():
            self[owner] = stock

    def __getitem__(self, owner: int) -> KingdomStock:
        return self._stocks[owner]

    def __setitem__(self, owner: int, amounts: Mapping) -> None:
        amounts = {resource: amounts.get(resource, 0) for resource in RESOURCES}
        stock = self._stocks.setdefault(owner, KingdomStock(self._state, owner))
        stock.update(amounts)

    def __delitem__(self, owner: int) -> None:
        del self._stocks[owner]

    def __iter__(self) -> Iterator[int]:
        return iter(self._stocks)

    def __len__(self) -> int:
        return len(self._stocks)


class TreasuryHolder:
    """Donne à un état de jeu l'attribut player_resources, qu'on peut aussi affecter."""

    @property
    def player_resources(self) -> Treasury:
        return self._treasury

    @player_resources.setter
    def player_resources(self, amounts: Mapping) -> None:
        self._treasury = Treasury(self, amounts)
