"""
Ce qu'un royaume sait des tuiles qu'il ne voit plus : leur dernier état vu.

Une tuile en vue se lit telle qu'elle est. Hors de vue, elle montre ce que le royaume y a
vu en dernier : propriétaire, ville, constructions (les ruines ont leur propre mémoire, voir
core/ruins.py). Une tuile jamais vue, même dessinée sur une carte achetée, ne montre que son
terrain.

known_cities() et known_state() donnent le monde tel qu'un royaume le connaît : c'est ce que
l'interface et les IA lisent, jamais l'état réel des tuiles hors de vue.
"""

from copy import copy
from dataclasses import astuple, dataclass
from typing import Dict, List, NamedTuple, Optional, Tuple

from world.construction import CONSTRUCTION_CLASSES
from world.tile import Tile


class Sighting(NamedTuple):
    """Dernier état vu d'une tuile qui portait quelque chose."""

    owner: Optional[int]  # royaume qui la tenait, None si elle n'était à personne
    city: Optional[int]  # identifiant de la ville dont elle faisait partie
    constructions: Tuple[str, ...]


@dataclass
class SeenCity:
    """Ville telle que vue en dernier."""

    id: int
    name: str
    owner: int
    center_tile_id: int
    population: int
    center_seen: bool = False  # son centre a été vu, pas seulement son territoire


def _names(tile) -> Tuple[str, ...]:
    if not tile.constructions:
        return ()
    return tuple([construction.name for construction in tile.constructions])


def _ids(mask: int) -> list:
    """Identifiants des tuiles d'un masque, dans l'ordre."""
    return [tile_id for tile_id, bit in enumerate(bin(mask)[:1:-1]) if bit == "1"]


class Memory:
    """Souvenirs d'un royaume."""

    def __init__(self):
        self.tiles: Dict[int, Sighting] = {}
        self.cities: Dict[int, SeenCity] = {}

    def observe(self, state, visible: int) -> None:
        """Remplace le souvenir des tuiles que le royaume a sous les yeux.

        Args:
            visible: masque des tuiles vues.
        """
        tiles, current = state.map.tiles, {}
        seen = _ids(visible & ((1 << (max(tiles) + 1)) - 1))
        in_sight = set(seen)  # appelé après chaque geste des IA : ne parcourir que ce qu'il voit
        for city in state.cities:
            center = city.center_tile_id in in_sight
            land = [t for t in city.tile_ids if t in in_sight]
            for tile_id in land:
                current[tile_id] = Sighting(city.owner, city.id, _names(tiles[tile_id]))
            if center or land:
                self._note(city, center)
        for tile_id in seen:
            if tile_id not in current:
                tile = tiles.get(tile_id)
                if tile is not None and tile.constructions:
                    current[tile_id] = Sighting(None, None, _names(tile))
                else:
                    self.tiles.pop(tile_id, None)
        self.tiles.update(current)

    def _note(self, city, center: bool) -> None:
        old = self.cities.get(city.id)
        # La taille d'une ville se lit sur son centre : sans le voir, on garde l'ancienne
        population = city.population if center or old is None else old.population
        self.cities[city.id] = SeenCity(
            city.id, city.name, city.owner, city.center_tile_id, population,
            center or (old is not None and old.center_seen),
        )

    def learn_capture(self, city) -> None:
        """Un royaume sait qu'il a perdu une ville, même s'il ne la voit plus."""
        for tile_id in city.tile_ids:
            seen = self.tiles.get(tile_id)
            constructions = seen.constructions if seen else ()
            self.tiles[tile_id] = Sighting(city.owner, city.id, constructions)
        old = self.cities.get(city.id)
        self._note(city, False)
        self.cities[city.id].center_seen = True if old is None else old.center_seen

    def serialize(self) -> dict:
        return {
            "tiles": [[tile_id, s.owner, s.city, list(s.constructions)]
                      for tile_id, s in sorted(self.tiles.items())],
            "cities": [list(astuple(city)) for _, city in sorted(self.cities.items())],
        }

    @classmethod
    def deserialize(cls, data: dict) -> "Memory":
        memory = cls()
        memory.tiles = {
            tile_id: Sighting(owner, city, tuple(names))
            for tile_id, owner, city, names in data["tiles"]
        }
        memory.cities = {values[0]: SeenCity(*values) for values in data["cities"]}
        return memory


def observe(state, kingdom_id: int, visible: int) -> None:
    """Retient ce qu'un royaume a sous les yeux."""
    memories = getattr(state, "memories", None)
    if memories is not None:
        memories.setdefault(kingdom_id, Memory()).observe(state, visible)


def known_cities(state) -> List:
    """Villes dont le joueur courant connaît le centre, comme il les a vues en dernier."""
    if not getattr(state, "use_fow", False):
        return state.cities
    me, visible = state.current_player, state.visibility
    memory = state.memories.get(me) or Memory()
    cities = []
    for city in state.cities:
        if city.owner == me or visible >> city.center_tile_id & 1:
            cities.append(city)
            continue
        seen = memory.cities.get(city.id)
        if seen is not None and seen.center_seen:
            cities.append(seen)
    return cities


class KnownCity(NamedTuple):
    """Part d'une ville telle qu'un royaume la connaît : des tuiles d'un même propriétaire."""

    id: int
    name: str
    owner: int
    center_tile_id: int
    population: int
    center_seen: bool  # son centre est connu et se trouve dans cette part
    tile_ids: set


class _KnownMap:
    def __init__(self, map_, tiles):
        self._map, self.tiles = map_, tiles

    def __getattr__(self, name):
        return getattr(self._map, name)


class KnownState:
    """État de la partie tel qu'un royaume le connaît, pour le lire seulement.

    Ses villes et les constructions de sa carte sont celles de ses souvenirs hors de vue ;
    tout le reste est celui de la partie.
    """

    def __init__(self, state, cities: list, tiles: dict):
        self._state, self.cities = state, cities
        self.map = _KnownMap(state.map, tiles)

    def __getattr__(self, name):
        return getattr(self._state, name)

    def get_cities_by_owner(self, owner: int) -> list:
        return [city for city in self.cities if city.owner == owner]

    def get_city_at_tile(self, tile_id: int):
        return next((c for c in self.cities if c.center_tile_id == tile_id and c.center_seen), None)


def known_state(state, kingdom_id: Optional[int] = None, visible: Optional[int] = None):
    """La partie telle qu'un royaume la connaît, celui du joueur courant par défaut.

    Sans brouillard (mode Admin, option), le joueur courant lit la partie elle-même.

    Args:
        visible: masque des tuiles que voit le royaume, s'il est déjà calculé.
    """
    if isinstance(state, KnownState):
        return state
    if kingdom_id is None or kingdom_id == state.current_player:
        if not getattr(state, "use_fow", False):
            return state
        kingdom_id = state.current_player
        visible = state.visibility if visible is None else visible
    elif visible is None:
        visible = state.get_kingdom_visibility(kingdom_id)
    memory = getattr(state, "memories", {}).get(kingdom_id) or Memory()
    for city in state.cities:  # ses propres terres se lisent toujours telles qu'elles sont
        if city.owner == kingdom_id:
            visible |= sum(1 << tile_id for tile_id in city.tile_ids)
    return KnownState(state, _cities(state, memory, kingdom_id, visible),
                      _tiles(state, memory, visible))


def _cities(state, memory: Memory, me: int, visible: int) -> list:
    """Ses propres villes, et pour les autres leurs tuiles par ville et par propriétaire vu."""
    mine, parts, real = [], {}, {}
    for city in state.cities:
        if city.owner == me:
            mine.append(city)
            continue
        real[city.id] = city
        seen = [t for t in city.tile_ids if visible >> t & 1]
        if seen:
            parts.setdefault((city.id, city.owner), set()).update(seen)
    for tile_id, sight in memory.tiles.items():
        if sight.city is not None and sight.owner != me and not visible >> tile_id & 1:
            parts.setdefault((sight.city, sight.owner), set()).add(tile_id)

    cities = mine
    for (city_id, owner), tile_ids in sorted(parts.items()):
        city, info = real.get(city_id), memory.cities.get(city_id)
        if city is not None and city.owner == owner and visible >> city.center_tile_id & 1:
            info, centered = city, True
        elif info is not None:
            centered = info.center_seen and info.owner == owner
        else:
            info, centered = city, False  # vue en ce moment, pas encore retenue
        if info is None:
            continue
        cities.append(KnownCity(city_id, info.name, owner, info.center_tile_id,
                                info.population, centered, tile_ids))
    return cities


def _tiles(state, memory: Memory, visible: int) -> dict:
    """Tuiles de la carte ; hors de vue, avec les constructions dont on se souvient."""
    tiles = state.map.tiles
    known = dict(tiles)
    for tile_id, tile in tiles.items():
        sight = memory.tiles.get(tile_id)
        names = sight.constructions if sight else ()
        if (tile.constructions or names) and not visible >> tile_id & 1 and _names(tile) != names:
            known[tile_id] = _remembered(tile, names)
    return known


def _remembered(tile, names: tuple):
    """Copie d'une tuile avec d'autres constructions ; unités et voisines restent les mêmes."""
    ghost = Tile.__new__(type(tile))
    ghost.__dict__.update(tile.__dict__)
    ghost.constructions = [CONSTRUCTION_CLASSES[name](ghost) for name in names]
    return ghost
