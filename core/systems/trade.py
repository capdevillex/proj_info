"""
Commerce intérieur : les marchands équilibrent d'eux-mêmes les réseaux de villes.

Les villes reliées par la route ou la mer partagent déjà leurs matériaux, et tout le royaume
son or : un marchand ne sert qu'entre des réseaux séparés, et reste inactif s'il n'y en a qu'un.
L'équilibre visé est un même taux de remplissage partout : un réseau est en surplus d'une
ressource quand il est plus rempli que la moyenne du royaume, en manque sinon. Un
marchand sans cargaison choisit le trajet qui déplace le plus de ressources par tour, va
charger, puis livre. Il charge et livre depuis n'importe quelle tuile d'une ville.
"""

import itertools
import math
from typing import Callable, Dict, List, Optional, Tuple

from config import GameConfig as gc
from core.game_state import GameState
from core.systems.movement import Movement
from core.systems.networks import Network, city_networks
from core.treasury import MATERIALS
from world.city import City
from world.unit import Merchant, UnitType

FIELD_LIFETIME = 10  # tours pendant lesquels une carte des distances reste valable


class Trade:
    """Déplacements automatiques des marchands de tous les royaumes, en fin de round."""

    def __init__(self):
        self._fields: Dict[int, Tuple[int, Dict[int, float]]] = {}  # centre -> (tour, distances)
        self._on_move: Optional[Callable] = None

    def update(self, state: GameState, on_move: Optional[Callable] = None) -> None:
        """Fait jouer les marchands qui n'ont pas été déplacés à la main ce tour-ci.

        `on_move(marchand, tuile de départ)` est appelé après chaque déplacement.
        """
        self._on_move = on_move
        merchants: Dict[int, List[Merchant]] = {}
        for unit in state.units:
            if isinstance(unit, Merchant):
                merchants.setdefault(unit.owner, []).append(unit)
        for owner, units in merchants.items():
            networks = city_networks(state, owner)
            if networks:
                for unit in units:
                    self._play(state, unit, units, networks)

    def _play(self, state, unit: Merchant, merchants: List[Merchant], networks: List[Network]) -> None:
        cities = [city for network in networks for city in network.cities]
        by_id = {city.id: city for city in cities}
        if unit.cargo:
            if unit.target_id not in by_id:  # destination perdue : livrer au plus près
                unit.target_id = min(cities, key=lambda c: (self._cost(state, unit.tile_id, c), c.id)).id
        elif not self._plan(state, unit, merchants, networks):
            return

        # Au plus : arriver, charger, puis repartir s'il reste du mouvement
        for _ in range(3):
            city = by_id[unit.target_id if unit.cargo else unit.source_id]
            if unit.tile_id in city.tile_ids:
                if unit.cargo:
                    self._unload(unit, city)
                    return
                if not self._load(unit, merchants, networks):
                    unit.source_id = unit.target_id = None
                    return
            elif not self._advance(state, unit, city, cities):
                return

    # ---------- Choix du trajet ----------

    def _plan(self, state, unit: Merchant, merchants, networks) -> bool:
        """Choisit d'où et vers où transporter. False s'il n'y a rien d'utile à faire."""
        unit.source_id = unit.target_id = None
        best, best_rate = None, 0.0
        speed = unit.max_distance
        fill = self._average_fill(merchants, networks)
        for giver, receiver in itertools.permutations(networks, 2):
            amount = sum(self._transfer(giver, receiver, merchants, fill).values())
            if amount < gc.MERCHANT_MIN_LOAD:
                continue
            for source, target in itertools.product(giver.cities, receiver.cities):
                trip = self._cost(state, unit.tile_id, source)
                trip += self._cost(state, source.center_tile_id, target)
                rate = amount / (1 + trip / speed)  # nul si le trajet est impossible
                if rate > best_rate:
                    best, best_rate = (source.id, target.id), rate
        if best is None:
            return False
        unit.source_id, unit.target_id = best
        return True

    @staticmethod
    def _average_fill(merchants, networks) -> Dict[str, float]:
        """Taux de remplissage moyen du royaume pour chaque matériau, cargaisons comprises."""
        fill = {}
        for resource in MATERIALS:
            total = sum(m.cargo.get(resource, 0) for m in merchants)
            total += sum(network[resource] for network in networks)
            fill[resource] = min(1.0, total / sum(n.capacity(resource) for n in networks))
        return fill

    @staticmethod
    def _transfer(giver: Network, receiver: Network, merchants, fill) -> Dict[str, int]:
        """Chargement qui rapproche deux réseaux du taux de remplissage moyen `fill`."""
        load, room = {}, gc.MERCHANT_CAPACITY
        amounts = []
        targets = {city.id for city in receiver.cities}
        for resource in MATERIALS:
            coming = sum(m.cargo.get(resource, 0) for m in merchants if m.target_id in targets)
            ratio = fill[resource]
            surplus = giver[resource] - ratio * giver.capacity(resource)
            need = ratio * receiver.capacity(resource) - receiver[resource] - coming
            amounts.append((int(min(surplus, need)), resource))
        for amount, resource in sorted(amounts, reverse=True):
            amount = min(amount, room)
            if amount > 0:
                load[resource] = amount
                room -= amount
        return load

    # ---------- Transport ----------

    def _load(self, unit: Merchant, merchants, networks) -> bool:
        """Charge le marchand arrivé à sa source. False si le trajet n'en vaut plus la peine."""
        giver, receiver = (
            next(n for n in networks if any(city.id == city_id for city in n.cities))
            for city_id in (unit.source_id, unit.target_id)
        )
        load = self._transfer(giver, receiver, merchants, self._average_fill(merchants, networks))
        if sum(load.values()) < gc.MERCHANT_MIN_LOAD:
            return False
        giver.pay(load)
        unit.cargo = load
        return True

    @staticmethod
    def _unload(unit: Merchant, city: City) -> None:
        for resource, amount in unit.cargo.items():
            city.stock[resource] += amount
        unit.cargo = {}
        unit.source_id = unit.target_id = None

    def _advance(self, state, unit: Merchant, city: City, cities) -> bool:
        """Rapproche le marchand d'une ville. False s'il n'a pas pu bouger."""
        if not unit.can_move():
            return False
        field = self._field(state, city)
        here = field.get(unit.tile_id, math.inf)
        # Un marchand au centre d'une ville empêcherait d'y placer une garnison. Toute autre
        # tuile de son territoire convient, même plus loin du centre que la tuile actuelle
        centers = {c.center_tile_id for c in cities}
        options = [
            (t not in city.tile_ids, field[t], t) for t in Movement.get_reachable_tiles(state, unit)
            if t in field and t not in centers
        ]
        outside, cost, goal = min(options, default=(True, math.inf, None))
        if outside and cost >= here:
            return False
        origin = unit.tile_id
        moved = Movement.execute_move(state, unit, goal)
        if moved and self._on_move is not None:
            self._on_move(unit, origin)
        return moved

    def _cost(self, state, tile_id: int, city: City) -> float:
        return self._field(state, city).get(tile_id, math.inf)

    def _field(self, state, city: City) -> Dict[int, float]:
        """Coût de trajet entre le centre d'une ville et chaque tuile, sans compter les unités."""
        known: Optional[tuple] = self._fields.get(city.center_tile_id)
        if known is None or not 0 <= state.turn - known[0] < FIELD_LIFETIME:
            field = Movement.dijkstra_reachable(
                state.map, city.center_tile_id, math.inf, UnitType.MERCHANT
            )
            known = self._fields[city.center_tile_id] = (state.turn, field)
        return known[1]
