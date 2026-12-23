"""
Zone de contrôle : ce qui arrête les unités à côté d'un ennemi ou de l'un de ses forts.

Règles :
- Une unité armée contrôle les tuiles voisines de même milieu que la sienne : la terre depuis
  la terre, l'eau depuis l'eau. Une unité hostile peut y entrer, mais s'y arrête pour ce tour.
  Au tour suivant elle repart dans n'importe quelle direction, y compris vers une autre tuile
  contrôlée.
- Un fort contrôle de même les terres voisines, sans garnison, au profit du royaume dont une
  ville possède la tuile. En plus, une unité armée ne passe pas d'une tuile qu'il contrôle à
  une autre : il faut ressortir de sa zone, ou entrer dans le fort, ce qui prend le reste du
  tour. Une unité hostile et armée postée dans le fort le neutralise tant qu'elle y reste.
- Une unité qu'un fort laisserait sans issue passe quand même (voir Movement).
- Ni les colons ni les avions ne contrôlent de tuile ; les avions ignorent toute zone.
- Un royaume ne prévoit que ce qu'il sait : les unités qu'il voit et les forts des tuiles
  découvertes. Le reste l'arrête par surprise, pendant le déplacement.
- Seuls des royaumes en guerre s'opposent (core/relations.py). En paix, on traverse les unités,
  les forts et les villes de l'autre comme si de rien n'était, sans s'arrêter sur une unité ni
  au centre d'une ville.
"""

from copy import copy
from functools import cached_property
from typing import Callable, Dict, FrozenSet, Optional, Set

from config import GameConfig as gc
from core.relations import are_hostile, can_capture, closed_centers

FORT_NAME = "Fort"
ROAD_NAME = "Route"
EVERYTHING = -1  # masque de toutes les tuiles


def exerts_control(unit) -> bool:
    """Indique si une unité contrôle les tuiles voisines."""
    return gc.UNIT_CONTROL_ZONE and unit.BASE_ATTACK > 0 and not unit.FLY


def has_fort(tile) -> bool:
    """Indique si un fort est construit sur la tuile, quel que soit celui qui le tient."""
    for construction in tile.constructions:  # appelé très souvent : plus rapide que any()
        if construction.name == FORT_NAME:
            return True
    return False


def _without_road(tile):
    """La tuile telle qu'on la croit, sans la route qu'on n'y a pas vue."""
    ghost = copy(tile)
    ghost.constructions = [c for c in tile.constructions if c.name != ROAD_NAME]
    return ghost


class _Stale:
    """Fantômes des tuiles où le royaume n'a pas vu la route, établis à la demande : une zone
    est refaite après chaque geste des IA, et peu de tuiles y sont consultées."""

    def __init__(self, tiles, memory, visible: int):
        self._tiles, self._memory, self._visible = tiles, memory, visible
        self._ghosts = {}

    def get(self, tile_id, default=None):
        try:
            ghost = self._ghosts[tile_id]
        except KeyError:
            ghost = self._ghosts[tile_id] = self._ghost(tile_id)
        return default if ghost is None else ghost

    def _ghost(self, tile_id):
        tile = self._tiles[tile_id]
        if (not tile.constructions
                or ROAD_NAME in getattr(self._memory.tiles.get(tile_id), "constructions", ())
                or all(c.name != ROAD_NAME for c in tile.constructions)
                or self._visible >> tile_id & 1):
            return None
        return _without_road(tile)

    def every(self) -> dict:
        """Tous les fantômes, pour qui doit parcourir la carte entière."""
        return {t: ghost for t in self._tiles if (ghost := self.get(t)) is not None}


class ControlZone:
    """Unités et forts qui s'opposent aux déplacements d'un royaume, d'après ce qu'il en sait.

    À recréer après chaque action, guerre et paix comprises ; entre-temps, le partager évite de
    tout recalculer.
    """

    def __init__(self, state, owner: int, visible: Optional[int] = None):
        """
        Args:
            owner: royaume qui se déplace
            visible: masque des tuiles qu'il voit, s'il est déjà calculé
        """
        self.state, self.owner, self.tiles = state, owner, state.map.tiles
        self._stops: Dict[int, bool] = {}  # réponses déjà données par stops_at
        if visible is not None:
            self.visible = visible  # remplace la propriété calculée à la demande

    @classmethod
    def actual(cls, state, owner: int) -> "ControlZone":
        """Situation réelle, unités et forts cachés compris : réservée au moteur."""
        zone = cls(state, owner, EVERYTHING)
        zone.known = EVERYTHING
        zone.memory = None
        return zone

    # ---------- Connaissances ----------

    @cached_property
    def visible(self) -> int:
        """Masque des tuiles vues ; calculé seulement si une unité étrangère est proche."""
        state = self.state
        if self.owner != state.current_player:
            return state.get_kingdom_visibility(self.owner)
        return state.visibility if state.use_fow else EVERYTHING

    @cached_property
    def known(self) -> int:
        """Masque des tuiles découvertes, dont on connaît les constructions."""
        state = self.state
        if self.owner != state.current_player:
            return state.kingdom_discovered.get(self.owner, 0) | self.visible
        return state.discovered if state.use_ti else EVERYTHING

    @cached_property
    def memory(self):
        """Souvenirs du royaume, qui remplacent l'état réel hors de vue ; None sans brouillard."""
        state = self.state
        if self.owner == state.current_player and not getattr(state, "use_fow", False):
            return None
        return getattr(state, "memories", {}).get(self.owner)

    @cached_property
    def stale(self):
        """Tuiles hors de vue dont le royaume se souvient sans route, là où il y en a une.

        Se lit comme un dictionnaire {tuile: ce qu'il en croit}, par get().
        """
        memory = self.memory
        return {} if memory is None else _Stale(self.tiles, memory, self.visible)

    @cached_property
    def forts(self) -> Dict[int, int]:
        """Forts hostiles connus et tenus : {tuile: propriétaire}."""
        if not gc.FORT_CONTROL_ZONE:
            return {}
        memory = self.memory
        forts = {
            tile_id: city.owner
            for city in self.state.cities
            if are_hostile(self.state, self.owner, city.owner)
            for tile_id in city.tile_ids
            if has_fort(self.tiles[tile_id])
            and self.known >> tile_id & 1 and (memory is None or self.visible >> tile_id & 1)
            and not self._is_neutralised(tile_id, city.owner)
        }
        if memory is not None:  # hors de vue, les forts dont il se souvient
            forts.update(
                (tile_id, sight.owner) for tile_id, sight in memory.tiles.items()
                if FORT_NAME in sight.constructions and sight.owner is not None
                and are_hostile(self.state, self.owner, sight.owner) and not self.visible >> tile_id & 1
            )
        return forts

    @cached_property
    def closed(self) -> Set[int]:
        """Centres connus des villes étrangères où l'on ne peut pas s'arrêter."""
        state, memory = self.state, self.memory
        centers = {c for c in closed_centers(state, self.owner) if self.known >> c & 1}
        if memory is None:
            return centers
        # Hors de vue, seules les villes dont il se souvient, à leur propriétaire d'alors
        remembered = {
            city.center_tile_id for city in memory.cities.values()
            if city.center_seen and city.owner != self.owner
            and not can_capture(state, self.owner, city.owner)
        }
        return {c for c in centers | remembered
                if (c in centers if self.visible >> c & 1 else c in remembered)}

    def _is_neutralised(self, tile_id: int, fort_owner: int) -> bool:
        """Un ennemi du fort, armé et visible, l'occupe."""
        return any(
            exerts_control(unit) and are_hostile(self.state, unit.owner, fort_owner)
            for unit in self.tiles[tile_id].units
        ) and bool(self.visible >> tile_id & 1)

    def city_centers(self, owners: Callable[[int], bool]) -> Set[int]:
        """Centres qu'il sait tenus par les royaumes retenus, hors de vue comme en dernier."""
        memory = self.memory
        centers = {
            c.center_tile_id for c in self.state.cities
            if owners(c.owner) and (memory is None or self.visible >> c.center_tile_id & 1)
        }
        if memory is not None:
            centers |= {
                c.center_tile_id for c in memory.cities.values()
                if c.center_seen and owners(c.owner) and not self.visible >> c.center_tile_id & 1
            }
        return centers

    def territory(self, owners: Set[int]) -> Set[int]:
        """Tuiles connues qu'il sait tenues par ces royaumes, hors de vue comme en dernier."""
        memory = self.memory
        land = {
            t for c in self.state.cities if c.owner in owners for t in c.tile_ids
            if self.known >> t & 1 and (memory is None or self.visible >> t & 1)
        }
        if memory is not None:
            land |= {
                t for t, sight in memory.tiles.items()
                if sight.owner in owners and not self.visible >> t & 1
            }
        return land

    # ---------- Règles ----------

    def occupies(self, tile) -> bool:
        """Une unité ennemie visible tient la tuile, donc infranchissable."""
        for unit in tile.units:
            if are_hostile(self.state, self.owner, unit.owner):
                return bool(self.visible >> tile.id & 1)
        return False

    def forbids_stop(self, tile) -> bool:
        """On ne peut pas finir un trajet ici : unité connue, ou ville fermée (closed_centers)."""
        for unit in tile.units:
            if unit.owner == self.owner or self.visible >> tile.id & 1:
                return True
        return tile.id in self.closed

    def _is_controlled_by(self, unit, tile) -> bool:
        """Une unité posée sur une tuile voisine contrôle celle-ci."""
        return (
            unit.owner != self.owner
            and exerts_control(unit)
            and self.tiles[unit.tile_id].is_water() == tile.is_water()
            and bool(self.visible >> unit.tile_id & 1)
            and are_hostile(self.state, self.owner, unit.owner)
        )

    def units_controlling(self, tile) -> list:
        """Unités hostiles visibles qui contrôlent une tuile."""
        return [
            unit
            for neighbor_id in sorted(tile.neighbors)
            for unit in self.tiles[neighbor_id].units
            if self._is_controlled_by(unit, tile)
        ]

    def forts_controlling(self, tile) -> Set[int]:
        """Tuiles des forts hostiles connus qui contrôlent une tuile."""
        if tile.is_water():
            return set()
        # self.forts n'est calculé que si un fort est proche
        return {n for n in tile.neighbors if has_fort(self.tiles[n]) and n in self.forts}

    def stops_at(self, tile) -> bool:
        """Une unité qui entre sur cette tuile s'y arrête."""
        stops = self._stops.get(tile.id)
        if stops is None:
            stops = self._stops[tile.id] = self._find_stop(tile)
        return stops

    def _find_stop(self, tile) -> bool:
        tiles, owner = self.tiles, self.owner
        if tile.constructions and has_fort(tile) and tile.id in self.forts:
            return True
        for neighbor_id in tile.neighbors:  # presque toutes sont vides ou amies
            neighbor = tiles[neighbor_id]
            for unit in neighbor.units:
                if unit.owner != owner and self._is_controlled_by(unit, tile):
                    return True
            if (neighbor.constructions and has_fort(neighbor)
                    and not tile.is_water() and neighbor_id in self.forts):
                return True
        return False

    def barred_from(self, tile) -> Set[int]:
        """Voisines où les forts interdisent de passer depuis cette tuile, elle-même contrôlée."""
        forts = self.forts_controlling(tile)
        if not forts:
            return set()
        return {
            n for n in tile.neighbors
            if n not in self.forts and forts & self.forts_controlling(self.tiles[n])
        }

    # ---------- Vue d'ensemble ----------

    def fort_rings(self) -> Dict[int, FrozenSet[int]]:
        """Forts qui contrôlent chaque tuile : on ne passe pas entre deux tuiles d'un même fort.

        Les forts eux-mêmes, où l'on peut toujours entrer, n'y figurent pas.
        """
        rings: Dict[int, Set[int]] = {}
        for fort in self.forts:
            for neighbor_id in self.tiles[fort].neighbors:
                if neighbor_id not in self.forts and not self.tiles[neighbor_id].is_water():
                    rings.setdefault(neighbor_id, set()).add(fort)
        return {tile_id: frozenset(forts) for tile_id, forts in rings.items()}

    def tiles_held_by_units(self) -> Set[int]:
        """Tuiles contrôlées par les unités hostiles visibles."""
        return {
            neighbor_id
            for unit in self.state.units
            if unit.owner != self.owner
            and exerts_control(unit)
            and self.visible >> unit.tile_id & 1
            and are_hostile(self.state, self.owner, unit.owner)
            for neighbor_id in self.tiles[unit.tile_id].neighbors
            if self.tiles[neighbor_id].is_water() == self.tiles[unit.tile_id].is_water()
        }

    def tiles_held_by_forts(self) -> Set[int]:
        """Tuiles contrôlées par les forts hostiles connus, les leurs comprises."""
        return {
            n for fort in self.forts for n in (fort, *self.tiles[fort].neighbors)
            if not self.tiles[n].is_water()
        }
