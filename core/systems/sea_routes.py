"""
Routes maritimes : deux ports d'un même royaume se relient d'eux-mêmes par la mer.

Il faut entre eux un trajet d'au plus SEA_ROUTE_RANGE tuiles d'eau. Un port appartient à la
ville dont le territoire porte sa tuile : une capture le donne donc au vainqueur, et il n'est
constructible nulle part ailleurs. Comme pour les réseaux de villes, rien n'est stocké.

Blocus : un navire de guerre ferme sa tuile d'eau aux royaumes avec qui il est en guerre. La
liaison passe alors par un autre trajet libre, s'il y en a un à portée ; sinon elle est coupée,
tant que le navire y reste. Une tuile n'accueille qu'une unité : un navire posté sur la route
la garde donc ouverte. Avions et troupes embarquées ne bloquent rien.
"""

from typing import Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.relations import are_hostile
from world.city import City
from world.tile import Tile


class SeaRoute(NamedTuple):
    """Liaison entre les ports de deux villes d'un même royaume."""

    cities: Tuple[City, City]
    ports: Tuple[int, int]
    water: Tuple[int, ...]  # tuiles d'eau traversées, du premier port au second
    blockers: Tuple = ()  # navires qui la coupent, sur le trajet le plus court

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


def closed_waters(state, owner: int, sees: Optional[Callable] = None) -> Callable[[int], bool]:
    """Test d'une tuile d'eau : un navire de guerre la ferme-t-il à ce royaume ?

    Args:
        sees: tuiles dont on connaît les navires, toutes par défaut.
    """
    tiles = state.map.tiles

    def closed(tile_id: int) -> bool:
        units = tiles[tile_id].units
        return bool(units) and (sees is None or sees(tile_id)) and any(
            unit.is_boat and unit.BASE_ATTACK > 0 and are_hostile(state, owner, unit.owner)
            for unit in units
        )

    return closed


def sea_reach(
    tiles: Dict[int, Tile], start: int, closed: Optional[Callable[[int], bool]] = None
) -> Dict[int, Tuple[int, ...]]:
    """Côtes à portée d'un port : {tuile terrestre: tuiles d'eau du plus court trajet}.

    Args:
        closed: tuiles d'eau infranchissables (voir closed_waters), aucune par défaut.
    """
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
                        if closed is None or not closed(n):
                            following.append((n, (*water, n)))
                elif water:
                    seen.add(n)
                    reached[n] = water
        ring = following
    return reached


def sea_routes(state) -> List[SeaRoute]:
    """Routes maritimes ouvertes de tous les royaumes, une seule fois chacune."""
    return [route for route in all_sea_routes(state) if not route.blockers]


def cut_routes(state) -> List[SeaRoute]:
    """Liaisons coupées par un blocus, une seule fois chacune."""
    return [route for route in all_sea_routes(state) if route.blockers]


def all_sea_routes(state, sees: Optional[Callable] = None) -> List[SeaRoute]:
    """Liaisons de tous les royaumes, une seule fois chacune ; `blockers` dit si l'une est coupée.

    Args:
        sees: tuiles dont on connaît les navires, toutes par défaut. Les autres semblent libres.
    """
    ports = _ports(state)
    return [
        route for port in sorted(ports) for route in _routes(state, ports, port, sees)
        if port < route.ports[1]
    ]


def sea_routes_from(state, port: int, sees: Optional[Callable] = None) -> List[SeaRoute]:
    """Liaisons qui partent d'un port, coupées ou non, vide s'il n'appartient à personne."""
    ports = _ports(state)
    return list(_routes(state, ports, port, sees)) if port in ports else []


def _ports(state) -> Dict[int, City]:
    """Tuiles des ports et ville de chacun."""
    tiles = state.map.tiles
    return {
        t: city for city in state.cities for t in city.tile_ids if t in tiles and has_port(tiles[t])
    }


def _routes(
    state, ports: Dict[int, City], port: int, sees: Optional[Callable]
) -> Iterator[SeaRoute]:
    """Liaisons d'un port vers ceux des autres villes du même royaume."""
    city, tiles = ports[port], state.map.tiles
    ends = {}
    for end, water in sea_reach(tiles, port).items():
        other = ports.get(end)
        if other is not None and other is not city and other.owner == city.owner:
            ends[end] = water
    if not ends:
        return
    closed = closed_waters(state, city.owner, sees)
    # Sans navire dans les parages, le trajet le plus court est forcément libre
    open_ends = ends
    if any(tiles[t].units and closed(t) for water in ends.values() for t in water):
        open_ends = sea_reach(tiles, port, closed)
    for end, water in ends.items():
        cities, tips = (city, ports[end]), (port, end)
        if end in open_ends:
            yield SeaRoute(cities, tips, open_ends[end])
        else:
            yield SeaRoute(cities, tips, water, tuple(
                unit for t in water if closed(t) for unit in tiles[t].units
            ))
