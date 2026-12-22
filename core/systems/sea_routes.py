"""
Routes maritimes : deux ports d'un même royaume se relient d'eux-mêmes par la mer.

Il faut entre eux un trajet d'au plus SEA_ROUTE_RANGE tuiles d'eau. Un port appartient à la
ville dont le territoire porte sa tuile : une capture le donne donc au vainqueur, et il n'est
constructible nulle part ailleurs. Comme pour les réseaux de villes, rien n'est stocké.
"""

from typing import Dict, Iterator, List, NamedTuple, Tuple

from config import GameConfig as gc
from world.city import City
from world.tile import Tile


class SeaRoute(NamedTuple):
    """Liaison entre les ports de deux villes d'un même royaume."""

    cities: Tuple[City, City]
    ports: Tuple[int, int]
    water: Tuple[int, ...]  # tuiles d'eau traversées, du premier port au second

    @property
    def tile_ids(self) -> Tuple[int, ...]:
        """Tuiles du trajet, ports compris."""
        return self.ports[0], *self.water, self.ports[1]


def has_port(tile: Tile) -> bool:
    """Indique si un port est construit sur la tuile."""
    for construction in tile.constructions:  # appelé très souvent : plus rapide que any()
        if construction.name == "Port":
            return True
    return False


def sea_reach(tiles: Dict[int, Tile], start: int) -> Dict[int, Tuple[int, ...]]:
    """Côtes à portée d'un port : {tuile terrestre: tuiles d'eau du plus court trajet}."""
    reached, seen, ring = {}, {start}, [(start, ())]
    while ring:
        following = []
        for tile_id, water in ring:
            for n in sorted(tiles[tile_id].neighbors):
                if n in seen:
                    continue
                if tiles[n].is_water():
                    if len(water) < gc.SEA_ROUTE_RANGE:
                        seen.add(n)
                        following.append((n, (*water, n)))
                elif water:
                    seen.add(n)
                    reached[n] = water
        ring = following
    return reached


def sea_routes(state) -> List[SeaRoute]:
    """Routes maritimes de tous les royaumes, une seule fois chacune."""
    ports = _ports(state)
    return [
        route for port in sorted(ports) for route in _routes(state, ports, port)
        if port < route.ports[1]
    ]


def sea_routes_from(state, port: int) -> List[SeaRoute]:
    """Routes maritimes qui partent d'un port, vide s'il n'appartient à personne."""
    ports = _ports(state)
    return list(_routes(state, ports, port)) if port in ports else []


def _ports(state) -> Dict[int, City]:
    """Tuiles des ports et ville de chacun."""
    tiles = state.map.tiles
    return {
        t: city for city in state.cities for t in city.tile_ids if t in tiles and has_port(tiles[t])
    }


def _routes(state, ports: Dict[int, City], port: int) -> Iterator[SeaRoute]:
    """Routes d'un port vers ceux des autres villes du même royaume."""
    city = ports[port]
    for end, water in sea_reach(state.map.tiles, port).items():
        other = ports.get(end)
        if other is not None and other is not city and other.owner == city.owner:
            yield SeaRoute((city, other), (port, end), water)
