"""
Événements aléatoires : âge d'or, famine, révolte, tempête et incendie de forêt.

À chaque fin de round, chaque royaume (joueur, IA ou cité-état) a la même probabilité
d'être frappé. Fréquence, durées et intensités se règlent dans config.py (EVENT_*).

Aucun événement ne peut détruire un royaume : une tempête ne tue pas d'unité, une
révolte ou une famine n'enlèvent jamais le dernier habitant, et aucune ville ne change
de mains. Rien ne se produit par ailleurs pendant les tours de grâce.

Une révolte est tirée un tour à l'avance : sa ville gronde d'abord (UNREST), et son royaume,
seul prévenu, peut encore l'apaiser (voir core/systems/unrest.py).

Les événements à durée sont dans GameState.active_events. Leurs effets sont recalculés
à chaque production des villes (voir apply_to_production) : il n'y a rien à annuler
quand ils expirent.
"""

import math
import random
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Tuple

from config import GameConfig as gc
from core.game_state import GameState
from core.placement import hop_distances
from world.biome import Biome
from world.city import City
from world.construction import Scierie
from world.resources import Resource

# Niveaux d'un événement, du point de vue du royaume concerné
INFO = "info"
SUCCESS = "success"
DANGER = "danger"

GOLDEN_AGE = "golden_age"
FAMINE = "famine"
REVOLT = "revolt"
UNREST = "unrest"  # alerte, le tour qui précède une révolte
STORM = "storm"
FIRE = "fire"

_END_TITLES = {
    GOLDEN_AGE: "Fin de l'âge d'or",
    FAMINE: "Fin de la famine",
    REVOLT: "Fin de la révolte",
}


@dataclass(frozen=True)
class GameEvent:
    """Annonce d'un événement survenu à la fin d'un round."""

    kind: str
    title: str
    description: str
    kingdom_id: int  # royaume frappé
    level: str  # INFO, SUCCESS ou DANGER
    tile_id: Optional[int] = None  # lieu, None si tout le royaume est concerné
    affected: FrozenSet[int] = frozenset()  # autres royaumes touchés


@dataclass
class ActiveEvent:
    """Événement à durée en cours."""

    kind: str
    kingdom_id: int
    turns_left: int
    city_id: Optional[int] = None  # ville touchée, None pour tout le royaume


def visible_events(
    state: GameState, events: Iterable[GameEvent], player: Optional[int] = None
) -> List[GameEvent]:
    """Événements à annoncer à un joueur (le courant par défaut) : ceux qui le touchent ou
    qu'il voit.

    Un événement étranger n'est visible que s'il a un lieu, découvert et hors du
    brouillard : l'âge d'or ou la famine d'un rival restent ignorés. Seul un royaume sait
    qu'une révolte couve chez lui.
    """
    if player is None or player == state.current_player:
        player, discovered, visibility = state.current_player, state.discovered, state.visibility
    else:
        discovered = state.kingdom_discovered.get(player, 0)
        visibility = state.get_kingdom_visibility(player)
    visible = (discovered if state.use_ti else -1) & (visibility if state.use_fow else -1)
    return [
        event
        for event in events
        if player == event.kingdom_id
        or player in event.affected
        or (event.tile_id is not None and event.kind != UNREST and visible >> event.tile_id & 1)
    ]


def apply_to_production(state: GameState, city: City) -> None:
    """Applique à la production du tour d'une ville les événements qui la concernent."""
    for event in getattr(state, "active_events", ()):
        if event.kingdom_id != city.owner or event.city_id not in (None, city.id):
            continue
        for resource, amount in city.production.items():
            if event.kind == GOLDEN_AGE:
                city.production[resource] = math.ceil(amount * gc.EVENT_GOLDEN_AGE_FACTOR)
            elif event.kind == FAMINE and resource == "food":
                city.production[resource] = math.floor(amount * gc.EVENT_FAMINE_FOOD_FACTOR)
            elif event.kind == REVOLT and resource != "food":
                city.production[resource] = math.floor(amount * gc.EVENT_REVOLT_FACTOR)


class Events:
    """Tire les événements et fait vivre ceux qui durent."""

    def __init__(self, rng: Optional[random.Random] = None):
        """
        Args:
            rng: générateur des tirages, le générateur global par défaut.
        """
        self.rng = rng or random
        self._triggers: Dict[str, Callable[[GameState, int], Optional[GameEvent]]] = {
            GOLDEN_AGE: self._golden_age,
            FAMINE: self._famine,
            REVOLT: self._revolt,
            UNREST: self._unrest,
            STORM: self._storm,
            FIRE: self._fire,
        }

    def update(self, state: GameState) -> List[GameEvent]:
        """Fait passer un round : fait expirer les événements en cours puis en tire d'autres.

        À appeler après l'économie, pour qu'un événement de n tours pèse sur n productions.
        """
        kingdoms = getattr(state, "kingdoms", ())
        if not kingdoms:
            return []

        events = self._expire(state)
        if state.turn < gc.EVENT_GRACE_TURNS:
            return events
        for kingdom in kingdoms:
            if self.rng.random() < gc.EVENT_CHANCE:
                event = self._draw(state, kingdom.kingdom_id)
                if event is not None:
                    events.append(event)
        return events

    def trigger(self, state: GameState, kind: str, kingdom_id: int) -> Optional[GameEvent]:
        """Déclenche un événement précis, ou retourne None s'il n'a rien à frapper."""
        return self._triggers[kind](state, kingdom_id)

    def _draw(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        """Tire un type d'événement parmi ceux qui ont une cible dans le royaume."""
        weights = dict(gc.EVENT_WEIGHTS)
        while weights:
            [kind] = self.rng.choices(list(weights), list(weights.values()))
            event = self.trigger(state, UNREST if kind == REVOLT else kind, kingdom_id)
            if event is not None:
                return event
            del weights[kind]
        return None

    @staticmethod
    def _expire(state: GameState) -> List[GameEvent]:
        """Décompte un tour aux événements en cours et annonce ceux qui se terminent.

        Une ville qui gronde encore à la fin du tour d'alerte se soulève.
        """
        ended, remaining = [], []
        for active in state.active_events:
            city = state.get_city_by_id(active.city_id) if active.city_id is not None else None
            if active.city_id is not None and (city is None or city.owner != active.kingdom_id):
                continue  # la ville révoltée a changé de mains : la révolte n'a plus d'objet
            active.turns_left -= 1
            if active.turns_left > 0:
                remaining.append(active)
                continue
            if active.kind == UNREST:
                remaining.append(_revolt_in(city))
                ended.append(_break_out(city))
                continue
            where = f"La ville {city.name}" if city else _kingdom_name(state, active.kingdom_id)
            ended.append(GameEvent(
                active.kind, _END_TITLES[active.kind], f"{where} retrouve son cours normal.",
                active.kingdom_id, INFO, city.center_tile_id if city else None,
            ))
        state.active_events = remaining
        return ended

    @staticmethod
    def _start(
        state: GameState, kind: str, kingdom_id: int, city_id: Optional[int] = None
    ) -> Optional[int]:
        """Démarre un événement à durée et retourne celle-ci.

        Un royaume n'en subit qu'un à la fois : retourne None s'il en a déjà un.
        """
        if any(active.kingdom_id == kingdom_id for active in state.active_events):
            return None
        turns = gc.EVENT_DURATIONS[kind]
        state.active_events.append(ActiveEvent(kind, kingdom_id, turns, city_id))
        return turns

    # Déclencheurs : appliquent l'événement, ou retournent None s'il n'a pas de cible

    def _golden_age(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        if not state.get_cities_by_owner(kingdom_id):
            return None
        turns = self._start(state, GOLDEN_AGE, kingdom_id)
        if turns is None:
            return None
        percent = round((gc.EVENT_GOLDEN_AGE_FACTOR - 1) * 100)
        return GameEvent(
            GOLDEN_AGE, "Âge d'or",
            f"{_kingdom_name(state, kingdom_id)} prospère : "
            f"+{percent} % de production pendant {turns} tours.",
            kingdom_id, SUCCESS,
        )

    def _famine(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        if not state.get_cities_by_owner(kingdom_id):
            return None
        turns = self._start(state, FAMINE, kingdom_id)
        if turns is None:
            return None
        percent = round((1 - gc.EVENT_FAMINE_FOOD_FACTOR) * 100)
        return GameEvent(
            FAMINE, "Famine",
            f"Mauvaises récoltes pour {_kingdom_name(state, kingdom_id)} : "
            f"-{percent} % de nourriture pendant {turns} tours.",
            kingdom_id, DANGER,
        )

    def _strike_city(self, state: GameState, kind: str, kingdom_id: int) -> Optional[City]:
        """Démarre un événement dans une ville du royaume tirée au sort, None si c'est impossible."""
        cities = state.get_cities_by_owner(kingdom_id)
        if not cities:
            return None
        city = self.rng.choice(cities)
        return None if self._start(state, kind, kingdom_id, city.id) is None else city

    def _unrest(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        """Annonce au royaume qu'une ville se soulèvera à la fin du prochain tour."""
        city = self._strike_city(state, UNREST, kingdom_id)
        return city and GameEvent(
            UNREST, "Révolte imminente",
            f"{city.name} se soulèvera à la fin de ce tour si vous ne l'apaisez pas.",
            kingdom_id, DANGER, city.center_tile_id,
        )

    def _revolt(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        """Révolte sans alerte ; celles que tire le jeu passent par _unrest()."""
        city = self._strike_city(state, REVOLT, kingdom_id)
        return city and _break_out(city)

    def _storm(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        """Blesse toutes les unités, amies ou non, autour d'une unité du royaume."""
        targets = [unit.tile_id for unit in state.units if unit.owner == kingdom_id]
        if not targets:
            return None
        center = self.rng.choice(targets)
        zone = hop_distances(state.map, [center], limit=gc.EVENT_STORM_RADIUS)
        victims = [unit for unit in state.units if unit.tile_id in zone]
        for unit in victims:
            damaged = unit.hp - unit.BASE_HP * gc.EVENT_STORM_DAMAGE_RATIO
            unit.hp = max(min(unit.hp, gc.EVENT_STORM_MIN_HP), damaged)
        count = f"{len(victims)} unités touchées" if len(victims) > 1 else "une unité touchée"
        return GameEvent(
            STORM, "Tempête", f"Une tempête s'abat sur la région : {count}.",
            kingdom_id, DANGER, center,
            frozenset(unit.owner for unit in victims) - {kingdom_id},
        )

    def _fire(self, state: GameState, kingdom_id: int) -> Optional[GameEvent]:
        """Transforme en plaine une forêt du territoire, avec son bois et sa scierie."""
        forests = sorted(self._forests(state, kingdom_id))
        if not forests:
            return None
        tile_id, city_name = self.rng.choice(forests)
        tile = state.map.tiles[tile_id]
        had_sawmill = any(isinstance(c, Scierie) for c in tile.constructions)
        tile.constructions = [c for c in tile.constructions if not isinstance(c, Scierie)]
        burnt_wood = tile.resource.name.startswith("WOOD")
        state.change_tile(tile_id, Biome.PLAIN, Resource.NONE if burnt_wood else tile.resource)
        lost = " Sa scierie est détruite." if had_sawmill else ""
        return GameEvent(
            FIRE, "Incendie de forêt",
            f"Une forêt de la ville {city_name} a brûlé et laisse place à une plaine.{lost}",
            kingdom_id, DANGER, tile_id,
        )

    @staticmethod
    def _forests(state: GameState, kingdom_id: int) -> List[Tuple[int, str]]:
        """Forêts du territoire, avec le nom de leur ville."""
        return [
            (tile_id, city.name)
            for city in state.get_cities_by_owner(kingdom_id)
            for tile_id in city.tile_ids
            if tile_id in state.map.tiles and state.map.tiles[tile_id].biome == Biome.FOREST
        ]


def _revolt_in(city: City) -> ActiveEvent:
    return ActiveEvent(REVOLT, city.owner, gc.EVENT_DURATIONS[REVOLT], city.id)


def _break_out(city: City) -> GameEvent:
    """Fait éclater une révolte : un habitant est perdu, sauf si c'est le dernier."""
    percent = round((1 - gc.EVENT_REVOLT_FACTOR) * 100)
    effect = f"-{percent} % d'or et de matériaux pendant {gc.EVENT_DURATIONS[REVOLT]} tours"
    if city.population > 1:
        city.population -= 1
        effect = f"un habitant perdu, {effect}"
    return GameEvent(
        REVOLT, "Révolte", f"La ville {city.name} se soulève : {effect}.",
        city.owner, DANGER, city.center_tile_id,
    )


def _kingdom_name(state: GameState, kingdom_id: int) -> str:
    kingdom = state.get_kingdom(kingdom_id)
    return kingdom.name if kingdom else f"Royaume {kingdom_id}"
