"""
Réseaux de villes : celles d'un royaume que la route ou la mer relie partagent leurs matériaux.

Deux villes sont reliées par une suite de tuiles voisines portant une route, dont une au
moins dans le territoire de chacune, et de proche en proche par les autres villes du
réseau. Un port vaut une route, et touche de plus les ports du royaume que la mer met à sa
portée (voir sea_routes.py), sauf blocus. Une route dans le territoire d'un autre royaume ne relie rien.
L'or, lui, est commun à tout le royaume.

Rien n'est stocké ici : un réseau est une vue sur les City.stock de ses villes. Ces parts
sont rééquilibrées à chaque tour selon les capacités (Network.balance), si bien qu'un réseau
coupé partage naturellement ses ressources, et que deux réseaux reliés les additionnent.
"""

from collections.abc import Mapping
from typing import Dict, Iterator, List

from config import GameConfig as gc
from core.systems.movement import Movement
from core.systems.sea_routes import closed_waters, has_port, sea_reach
from core.treasury import MATERIALS, RESOURCES, shares, withdraw_shared
from world.city import City


class Network(Mapping):
    """Inventaire commun à des villes reliées : {ressource: total}, or du royaume compris."""

    def __init__(self, cities: List[City], kingdom_cities: List[City]):
        """
        Args:
            cities: villes reliées, qui partagent leurs matériaux.
            kingdom_cities: toutes les villes du royaume, qui partagent l'or.
        """
        self.cities = cities
        self._kingdom_cities = kingdom_cities

    def _holders(self, resource: str) -> List[City]:
        return self._kingdom_cities if resource == "gold" else self.cities

    def __getitem__(self, resource: str) -> float:
        return sum(city.stock[resource] for city in self._holders(resource))

    def __iter__(self) -> Iterator[str]:
        return iter(RESOURCES)

    def __len__(self) -> int:
        return len(RESOURCES)

    def capacity(self, resource: str) -> int:
        """Quantité d'une ressource que l'inventaire commun garde d'un tour à l'autre."""
        return sum(city.capacity(resource) for city in self._holders(resource))

    # ---------- Paiement ----------

    def can_pay(self, cost: Dict[str, int]) -> bool:
        """Indique si l'inventaire commun couvre un coût."""
        return all(self[resource] >= amount for resource, amount in cost.items())

    def pay(self, cost: Dict[str, int]) -> None:
        """Débite un coût déjà validé par can_pay()."""
        for resource, amount in cost.items():
            withdraw_shared(self._holders(resource), resource, amount)

    def deposit(self, resource: str, amount: int) -> None:
        """Verse une ressource, partagée selon la place qui reste dans chaque ville.

        Une ville n'en reçoit trop que si le réseau est plein : le couper ensuite ne perd rien.
        """
        holders = self._holders(resource)
        rooms = [max(0, city.capacity(resource) - city.stock[resource]) for city in holders]
        if amount > sum(rooms):
            rooms = [city.capacity(resource) for city in holders]
        for city, part in zip(holders, shares(amount, rooms)):
            city.stock[resource] += part

    # ---------- Minimums et conversion en or ----------

    def reserve(self, resource: str) -> int:
        """Quantité en dessous de laquelle le réseau ne convertit pas une ressource."""
        return sum(city.reserve(resource) for city in self.cities)

    def set_reserve(self, resource: str, amount: int) -> None:
        """Choisit le minimum à garder ; toute la capacité revient au réglage par défaut.

        Chaque ville en retient sa part, que le réseau pourra perdre ou gagner avec elle.
        """
        capacities = [city.capacity(resource) for city in self.cities]
        if amount >= sum(capacities):
            for city in self.cities:
                city.reserves.pop(resource, None)
            return
        for city, share in zip(self.cities, shares(max(0, amount), capacities)):
            city.reserves[resource] = share

    @property
    def conversion_limit(self) -> int:
        """Unités de ressources que les habitants du réseau peuvent changer en or par tour."""
        return sum(city.population for city in self.cities) * gc.CITY_CONVERSION_PER_INHABITANT

    def planned_conversion(self, stock: Mapping) -> Dict[str, int]:
        """Unités qu'un tour changerait en or avec ce stock, les plus abondantes d'abord."""
        surplus = {name: int(stock[name] - self.reserve(name)) for name in MATERIALS}
        taken = dict.fromkeys(MATERIALS, 0)
        for _ in range(self.conversion_limit):
            resource = max(surplus, key=surplus.get)
            if surplus[resource] <= 0:
                break
            surplus[resource] -= 1
            taken[resource] += 1
        return taken

    def convert_surplus(self) -> int:
        """Transforme en or les ressources au-delà des minimums, les plus abondantes d'abord.

        Returns:
            L'or gagné. Un reste inférieur à une pièce compte pour le tour suivant.
        """
        taken = self.planned_conversion(self)
        self.pay(taken)
        units = sum(city.converted for city in self.cities) + sum(taken.values())
        for city in self.cities:
            city.converted = 0
        gold, self.cities[0].converted = divmod(units, gc.CITY_CONVERSION_RATE)
        self.cities[0].stock["gold"] += gold
        return gold

    # ---------- Stockage ----------

    def discard_overflow(self) -> None:
        """Perd ce qui dépasse la capacité commune."""
        for resource in RESOURCES:
            overflow = self[resource] - self.capacity(resource)
            if overflow > 0:
                self.pay({resource: overflow})

    def balance(self) -> None:
        """Répartit l'inventaire entre les villes, à proportion de leurs capacités."""
        for resource in RESOURCES:
            cities = self._holders(resource)
            parts = shares(self[resource], [city.capacity(resource) for city in cities])
            for city, part in zip(cities, parts):
                city.stock[resource] = part

    def __repr__(self) -> str:
        return f"Network({[city.name for city in self.cities]}, {dict(self)})"


def city_networks(state, owner: int) -> List[Network]:
    """Réseaux d'un royaume, dans l'ordre de fondation de leur première ville."""
    kingdom = [city for city in state.cities if city.owner == owner]
    networks, placed = [], set()
    for city in kingdom:
        if city.id not in placed:
            network = Network(_linked_cities(state, city, kingdom), kingdom)
            placed.update(c.id for c in network.cities)
            networks.append(network)
    return networks


def network_of(state, city: City) -> Network:
    """Réseau d'une ville du jeu."""
    kingdom = [other for other in state.cities if other.owner == city.owner]
    return Network(_linked_cities(state, city, kingdom), kingdom)


def all_networks(state) -> List[Network]:
    """Réseaux de tous les royaumes."""
    owners = dict.fromkeys(city.owner for city in state.cities)
    return [network for owner in owners for network in city_networks(state, owner)]


def _linked_cities(state, start: City, kingdom: List[City]) -> List[City]:
    """Villes du royaume que la route ou la mer relie à l'une d'elles, celle-ci comprise.

    Recalculé à chaque demande : le parcours ne visite que les liens du réseau, et rien
    n'est à tenir à jour quand une route, un territoire ou une ville change.
    """
    if len(kingdom) == 1:
        return kingdom
    tiles = state.map.tiles

    def links_of(city):
        return [t for t in city.tile_ids if t in tiles and _is_link(tiles[t])]

    links = links_of(start)
    if not links:
        return [start]
    city_at = {t: city for city in state.cities for t in city.tile_ids}
    closed = closed_waters(state, start.owner)
    linked, seen = {start.id}, set(links)
    while links:
        link = links.pop()
        nearby = [n for n in tiles[link].neighbors if _is_link(tiles[n])]
        if link in city_at and has_port(tiles[link]):
            nearby += [n for n in sea_reach(tiles, link, closed) if n in city_at and has_port(tiles[n])]
        for tile_id in nearby:
            if tile_id in seen:
                continue
            city = city_at.get(tile_id)
            if city is None:
                if not Movement.has_road(tiles[tile_id]):
                    continue  # un port hors de tout territoire n'est à personne
            elif city.owner != start.owner:
                continue
            reached = [tile_id]
            if city is not None and city.id not in linked:
                linked.add(city.id)  # ses autres liens comptent, même séparés de celui-ci
                reached += [t for t in links_of(city) if t not in seen]
            seen.update(reached)
            links += reached
    return [city for city in kingdom if city.id in linked]


def _is_link(tile) -> bool:
    """Indique si la tuile porte une route ou un port."""
    return Movement.has_road(tile) or has_port(tile)
