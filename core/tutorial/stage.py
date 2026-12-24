"""
La partie du tutoriel : une petite carte connue, des voisins qui dorment, et un régisseur.

La seed est fixe et aucun royaume IA ne joue ni aucun événement ne survient tant que le tutoriel
dure. Le régisseur (Stage) prépare chaque étape à partir de la situation réelle, où que le joueur
soit allé et quoi qu'il ait déjà fait : il offre la ressource, la ville ou l'adversaire qui
manque. C'est ce qui garantit qu'aucune étape ne bloque.
"""

from typing import Dict, List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.new_game import Difficulty, GameSettings, add_kingdoms
from core.placement import hop_distances, hops_by_land, resource_level
from core.relations import are_hostile
from core.systems.control_zone import exerts_control
from core.systems.diplomacy import in_play
from core.systems.movement import Movement
from core.systems.networks import city_networks
from core.systems.research import Research
from world.construction import Road, available_constructions, is_coastal
from world.unit import UnitType

# Départ en plaine, avec forêt et pierre à côté, loin des deux voisins
SETTINGS = GameSettings(
    ai_kingdoms=1, city_states=1, seed=27, difficulty=Difficulty.EASY, map_size=MapSize.MEDIUM,
)
PLAYER = 0
SISTER_NAME = "Cousinville"
_SISTER_SEARCH = 4  # tuiles au-delà de l'écart minimal où chercher la place d'une seconde ville
_ROADS_LEFT = 2  # tuiles de route laissées au joueur
_MARAUDER_HP = 0.15  # part de sa vie qui reste au maraudeur, pour que l'on gagne à coup sûr


class _NoEvents:
    """Remplace le hasard des événements : aucun tirage n'est assez bas pour en déclencher un."""

    @staticmethod
    def random() -> float:
        return 1.0


def create_game() -> GameEngine:
    """Crée la partie du tutoriel. Les royaumes IA n'y ont pas de contrôleur : ils attendent."""
    state = GameState(
        *SETTINGS.map_size.dimensions, SETTINGS.seed, tile_area=gc.TILE_AVG_AREA, log=False
    )
    add_kingdoms(state, SETTINGS)
    engine = GameEngine(state, event_rng=_NoEvents())
    engine.setup_start_units()
    engine.setup_city_states(SETTINGS.city_states)
    for unit in [u for u in state.units if u.owner != PLAYER and u.unit_type is UnitType.COLON]:
        engine.found_city(unit)  # un royaume endormi garde au moins sa capitale
    return engine


def wake_up(engine: GameEngine) -> None:
    """Rend la partie ordinaire : les IA jouent et les événements reprennent."""
    register_controllers(engine)
    engine.events.rng = engine.state.rng


# ---------- Lecture de la partie ----------


def capital(state):
    """Plus ancienne ville du joueur, None s'il n'en a pas."""
    return next(iter(state.get_cities_by_owner(PLAYER)), None)


def armed_units(state) -> list:
    """Unités du joueur qui se battent à terre."""
    return [
        u for u in state.units
        if u.owner == PLAYER and exerts_control(u) and u.land_affinity
    ]


def city_state(state) -> Optional[int]:
    """Cité-état encore en jeu, ou None."""
    return next((
        k.kingdom_id for k in state.kingdoms if k.is_city_state and in_play(state, k.kingdom_id)
    ), None)


def _colon(state):
    return next((
        u for u in state.units if u.owner == PLAYER and u.unit_type is UnitType.COLON
    ), None)


def marauder(state):
    """Ennemi à terre que voit le joueur, le plus proche de ses troupes, ou None."""
    foes = {
        u.tile_id: u for u in state.units
        if are_hostile(state, PLAYER, u.owner) and exerts_control(u) and u.land_affinity
        and state.visibility >> u.tile_id & 1
    }
    distances = _known_hops(state, [u.tile_id for u in armed_units(state)])
    near = [t for t in foes if t in distances]
    return foes[min(near, key=lambda t: (distances[t], t))] if near else None


def _known_hops(state, sources) -> Dict[int, int]:
    """Distances par les terres découvertes."""
    tiles = state.map.tiles
    return hop_distances(
        state.map, sources,
        passable=lambda t: not tiles[t].is_water() and bool(state.discovered >> t & 1),
    )


def suggested_building(state) -> Optional[Tuple[int, type]]:
    """(tuile, classe) du bâtiment le plus productif qu'une ville du joueur puisse accueillir."""
    options = []
    for city in state.get_cities_by_owner(PLAYER):
        for tile_id in sorted(city.tile_ids, key=lambda t: (t != city.center_tile_id, t)):
            tile = state.map.tiles[tile_id]
            for cls in available_constructions(tile, city, is_coastal(tile, state.map.tiles)):
                # Seul ce qui tient dans une ville sans entrepôt peut être conseillé
                if cls.IS_BUILDING and max(cls.COST.values()) <= gc.CITY_STORAGE:
                    options.append((tile_id, cls))

    def harvest(option):
        boost = option[1](state.map.tiles[option[0]]).boost
        return sum(boost.get(resource, 0) for resource in gc.CITY_BASE_PRODUCTION)

    return max(options, key=harvest, default=None)


def suggested_technology(state):
    """Technologie disponible la moins chère, None si l'arbre est complet."""
    available = Research.available(state.get_kingdom(PLAYER))
    return min(available, key=lambda tech: tech.cost, default=None)


def _pair_to_link(state) -> list:
    """Deux villes du joueur les plus proches par la terre et encore sans inventaire commun."""
    networks = city_networks(state, PLAYER)
    best, choice = None, []
    for i, network in enumerate(networks):
        others = {c.center_tile_id: c for other in networks[i + 1:] for c in other.cities}
        for city in network.cities:
            distances = hops_by_land(state.map, [city.center_tile_id])
            for tile_id, other in others.items():
                distance = distances.get(tile_id)
                if distance is not None and (best is None or distance < best):
                    best, choice = distance, [city, other]
    return choice


def missing_roads(state) -> List[int]:
    """Tuiles où il manque une route entre les deux villes à relier, de l'une à l'autre."""
    pair = _pair_to_link(state)
    if not pair:
        return []
    start, end = pair
    foreign = {t for c in state.cities if c.owner != PLAYER for t in c.tile_ids}
    tiles = state.map.tiles
    distances = hop_distances(
        state.map, [end.center_tile_id],
        passable=lambda t: not tiles[t].is_water() and t not in foreign,
    )
    if start.center_tile_id not in distances:
        return []
    path = [start.center_tile_id]
    while path[-1] != end.center_tile_id:
        path.append(min(tiles[path[-1]].neighbors, key=lambda n: (distances.get(n, 999), n)))
    # Une route suffit dès qu'elle entre dans chacun des deux territoires
    first = max(i for i, t in enumerate(path) if t in start.tile_ids)
    last = min(i for i, t in enumerate(path) if i > first and t in end.tile_ids)
    return [t for t in path[first:last + 1] if not Movement.has_road(tiles[t])]


# ---------- Ce qu'il faut montrer ----------


class Pointer(NamedTuple):
    """Ce que désignent les flèches du tutoriel."""

    tiles: Tuple[int, ...] = ()
    button: Optional[str] = None  # bouton de l'interface
    hint: Optional[str] = None  # clé de steps.HINTS : ce qui retarde l'étape


_WAIT = Pointer(button="end_turn", hint="tired")


def point_at(engine: GameEngine, target: Optional[str], selected=None) -> Pointer:
    """Ce qu'il faut désigner pour une étape, selon l'unité que le joueur a sélectionnée."""
    find = _POINTERS.get(target)
    if find is None:
        return Pointer(button=target)
    return find(engine, selected)


def _point_at_unit(engine, selected) -> Pointer:
    state = engine.state
    colon = _colon(state)
    if colon is None:
        return Pointer()
    return Pointer((colon.tile_id,)) if colon.can_move() else _WAIT


def _point_at_walk(engine, selected) -> Pointer:
    state = engine.state
    colon = _colon(state)
    if colon is None or selected is not colon:
        return _point_at_unit(engine, selected)
    reachable = Movement.get_reachable_tiles(state, colon)
    dry = [t for t in reachable if not state.map.tiles[t].is_water()]
    best = max(dry or reachable, key=lambda t: (resource_level(state.map.tiles[t]), -t), default=None)
    return Pointer() if best is None else Pointer((best,))


def _site_near(engine, tile_id: int) -> Optional[int]:
    """Tuile la plus proche où une ville peut être fondée, celle-ci comprise."""
    tiles = engine.state.map.tiles
    return next((
        t for t in hop_distances(engine.state.map, [tile_id])
        if engine.can_found_city(t) and (t == tile_id or not tiles[t].has_units())
    ), None)


def _point_at_site(engine, selected) -> Pointer:
    state = engine.state
    colon = _colon(state)
    if colon is None:
        return Pointer()
    if engine.can_found_city(colon.tile_id):
        return Pointer((colon.tile_id,))
    if not colon.can_move():
        return Pointer(button="end_turn", hint="bad_site")
    site = _site_near(engine, colon.tile_id)
    if selected is not colon or site is None:
        return Pointer((colon.tile_id,), hint="bad_site")
    return Pointer((site,), hint="bad_site")


def _point_at_building(engine, selected) -> Pointer:
    state = engine.state
    building = suggested_building(state)
    return Pointer() if building is None else Pointer((building[0],))


def _free_territory(state) -> List[int]:
    return [
        t for city in state.get_cities_by_owner(PLAYER)
        for t in sorted(city.tile_ids, key=lambda t: (t != city.center_tile_id, t))
        if not state.map.tiles[t].has_units()
    ]


def _point_at_recruit(engine, selected) -> Pointer:
    state = engine.state
    free = _free_territory(state)
    if free:
        return Pointer((free[0],))
    city = capital(state)
    return Pointer() if city is None else Pointer((city.center_tile_id,), hint="crowded")


def _ready_unit(state, foe):
    """Unité du joueur la mieux placée pour rejoindre un ennemi, reposée de préférence."""
    distances = _known_hops(state, [foe.tile_id])
    return min(
        (u for u in armed_units(state) if u.tile_id in distances),
        key=lambda u: (not u.can_move(), distances[u.tile_id], u.id), default=None,
    )


def _point_at_foe(engine, selected, attack: bool) -> Pointer:
    """L'unité à choisir, puis où l'envoyer ou, si elle est à portée, sa cible."""
    state = engine.state
    foe = marauder(state)
    unit = selected if selected in armed_units(state) else foe and _ready_unit(state, foe)
    if foe is None or unit is None:
        return Pointer()
    if not unit.can_move():
        return _WAIT
    if attack and foe.tile_id in Movement.get_attackable_tiles(state.map, unit):
        return Pointer((foe.tile_id,) if unit is selected else (unit.tile_id,))
    if unit is not selected:
        return Pointer((unit.tile_id,))
    distances = _known_hops(state, [foe.tile_id])
    reachable = [t for t in Movement.get_reachable_tiles(state, unit) if t in distances]
    best = min(reachable, key=lambda t: (distances[t], t), default=None)
    if best is None:
        return _WAIT
    return Pointer((best,), hint=None if distances[best] <= 1 else "far")


_POINTERS = {
    "unit": _point_at_unit,
    "walk": _point_at_walk,
    "site": _point_at_site,
    "build": _point_at_building,
    "recruit": _point_at_recruit,
    "roads": lambda engine, selected: Pointer(tuple(missing_roads(engine.state))),
    "approach": lambda engine, selected: _point_at_foe(engine, selected, False),
    "attack": lambda engine, selected: _point_at_foe(engine, selected, True),
}


# ---------- Régie ----------


class Stage:
    """Prépare les étapes. Sans effet quand rien ne manque : on peut l'appeler à tout moment."""

    def __init__(self, engine: GameEngine, needs: Optional[dict] = None):
        self.engine = engine
        self.state = engine.state
        self.gifts = 0  # nombre de fois où la régie a donné ou changé quelque chose
        self.memo = {}  # ce qu'un chapitre retient de ses mises en place
        self.words = {}  # noms que ses textes citent
        self.chosen = []  # unités que le joueur a sélectionnées
        self._needs = needs or {}  # celles d'un chapitre, en plus de celles des bases

    def prepare(self, need: Optional[str]) -> bool:
        """Rend une étape faisable. False si c'est impossible : il faut alors la passer."""
        if need is None:
            return True
        before = self._inventory()
        ready = (self._needs.get(need) or self._PREPARE[need])(self)
        if self._inventory() != before:
            self.engine.needs_ui_update = True
        return ready

    def _inventory(self) -> tuple:
        """Ce que la régie peut ajouter, pour ne redessiner que si elle l'a fait."""
        return self.gifts, len(self.state.units), len(self.state.cities), self.state.discovered

    def changed(self) -> None:
        """Signale un changement que ni le nombre d'unités ni celui des villes ne montrent."""
        self.gifts += 1

    def supply(self, cost: Dict[str, int]) -> None:
        """Complète chaque inventaire du joueur jusqu'à pouvoir payer ce coût."""
        for network in city_networks(self.state, PLAYER):
            for resource, amount in cost.items():
                missing = amount - network[resource]
                if missing > 0:
                    network.cities[0].stock[resource] += missing
                    self.gifts += 1

    def _colon(self) -> bool:
        """Un colon tant qu'il n'y a pas de ville."""
        if capital(self.state) is not None or _colon(self.state) is not None:
            return True
        tiles = self.state.map.tiles
        known = [t for t in tiles if self.state.discovered >> t & 1]
        site = _site_near(self.engine, min(known, default=0))
        return site is not None and self.engine.spawn_unit(UnitType.COLON, site, PLAYER) is not None

    def _city(self) -> bool:
        """Une capitale, fondée d'office si le joueur a passé l'étape."""
        if capital(self.state) is not None:
            return True
        if not self._colon():
            return False
        colon = _colon(self.state)
        if not self.engine.can_found_city(colon.tile_id):
            site = _site_near(self.engine, colon.tile_id)
            if site is None:
                return False
            colon = self.engine.spawn_unit(UnitType.COLON, site, PLAYER)
        return self.engine.found_city(colon)

    def _building(self) -> bool:
        if not self._city():
            return False
        building = suggested_building(self.state)
        if building is not None:
            self.supply(building[1].COST)
        return building is not None

    def _recruit(self) -> bool:
        if not self._city():
            return False
        self.supply(self.engine.unit_cost(UnitType.SOLDIER))
        return True

    def _link(self) -> bool:
        """Une seconde ville, et de quoi achever la route."""
        if not self._city():
            return False
        if len(self.state.get_cities_by_owner(PLAYER)) < 2 and not self._found_sister():
            return False
        roads = missing_roads(self.state)
        if roads:
            self._reveal(roads)
            self.supply(self._road_cost(len(roads)))
        # Rien à relier : soit c'est fait, soit aucune route n'est possible
        return bool(roads) or len(city_networks(self.state, PLAYER)) == 1

    def _reveal(self, tile_ids) -> None:
        """Découvre des tuiles : on ne bâtit ni ne s'arrête en terre inconnue."""
        for tile_id in tile_ids:
            self.state.discovered |= 1 << tile_id

    @staticmethod
    def _road_cost(count: int) -> Dict[str, int]:
        return {
            resource: min(gc.CITY_STORAGE, amount * count) for resource, amount in Road.COST.items()
        }

    def _found_sister(self) -> bool:
        state, center = self.state, capital(self.state).center_tile_id
        distances = hops_by_land(state.map, [center], limit=gc.CITY_MIN_SPACING + _SISTER_SEARCH)
        sites = [
            t for t in distances
            if self.engine.can_found_city(t) and not state.map.tiles[t].has_units()
        ]
        if not sites:
            return False
        site = min(sites, key=lambda t: (distances[t], -resource_level(state.map.tiles[t]), t))
        self.engine.found_city(self.engine.spawn_unit(UnitType.COLON, site, PLAYER), SISTER_NAME)
        roads = missing_roads(state)
        self._reveal(roads)
        for tile_id in roads[_ROADS_LEFT:]:
            self.supply(self._road_cost(1))
            self.engine.build_construction(state.map.tiles[tile_id], "Route", PLAYER)
        return True

    def _warehouse(self) -> bool:
        if not self._city():
            return False
        self.supply(gc.WAREHOUSE_COSTS[0])
        return True

    def _soldier(self) -> bool:
        """Au moins une unité armée : un volontaire se présente s'il n'y en a pas."""
        if armed_units(self.state):
            return True
        if not self._city():
            return False
        tiles = self.state.map.tiles
        near = hops_by_land(self.state.map, [capital(self.state).center_tile_id])
        free = next((t for t in near if not tiles[t].has_units()), None)
        return free is not None and self.engine.spawn_unit(
            UnitType.SOLDIER, free, PLAYER) is not None

    def _marauder(self, closest: int = 1) -> bool:
        """Un ennemi affaibli, visible et accessible, à deux tuiles au moins si possible."""
        if not self._soldier():
            return False
        state = self.state
        if marauder(state) is not None:
            return True
        rival = self._hostile_rival()
        if rival is None:
            return False
        tiles = state.map.tiles
        centers = {city.center_tile_id for city in state.cities}
        # De préférence là où une ville le verra toujours, où qu'aillent les troupes
        watched = 0
        for city in state.get_cities_by_owner(PLAYER):
            watched |= city.get_visibility_mask(state.map)
        distances = _known_hops(state, [u.tile_id for u in armed_units(state)])
        sites = [
            t for t, distance in distances.items()
            if distance >= closest and state.visibility >> t & 1
            and t not in centers and not tiles[t].has_units()
        ]
        if not sites:
            return False
        site = min(
            sites, key=lambda t: (distances[t] < 2, not watched >> t & 1, distances[t], t)
        )
        foe = self.engine.spawn_unit(UnitType.SOLDIER, site, rival)
        foe.hp = max(1, round(foe.BASE_HP * _MARAUDER_HP))
        self.engine.diplomacy.look(PLAYER, state.visibility)
        return True

    def _hostile_rival(self) -> Optional[int]:
        """Grand royaume en guerre avec le joueur ; à défaut, l'un d'eux la lui déclare."""
        state = self.state
        rivals = [k.kingdom_id for k in state.kingdoms if k.is_ai and not k.is_city_state]
        rival = next((k for k in rivals if are_hostile(state, PLAYER, k)), None)
        if rival is not None:
            return rival
        for k in rivals:
            state.diplomacy.met.setdefault(k, set()).add(PLAYER)
            if self.engine.diplomacy.declare_war(k, PLAYER):
                state.diplomacy.met.setdefault(PLAYER, set()).add(k)
                return k
        return None

    def _zone(self) -> bool:
        return gc.UNIT_CONTROL_ZONE and self._marauder(closest=2)

    def _envoy(self) -> bool:
        """La cité-état se présente, et le trésor permet un don."""
        other = city_state(self.state)
        if not self._city() or other is None or are_hostile(self.state, PLAYER, other):
            return False
        met = self.state.diplomacy.met
        met.setdefault(PLAYER, set()).add(other)
        met.setdefault(other, set()).add(PLAYER)
        self.supply({"gold": gc.GIFT_GOLD})
        return True

    _PREPARE = {
        "colon": _colon,
        "city": _city,
        "building": _building,
        "recruit": _recruit,
        "link": _link,
        "warehouse": _warehouse,
        "marauder": _marauder,
        "zone": _zone,
        "envoy": _envoy,
    }
