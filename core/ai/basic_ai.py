"""
IA de base d'un royaume : colonise, explore, se défend et attaque ce qu'elle voit.

Elle n'agit qu'à travers le moteur et ne raisonne que sur ce que son royaume voit ou a
déjà découvert. Chaque décision tient dans une petite méthode, surchargeable par une
sous-classe (voir CityStateAI).

Poids lus dans params, tous dans [0, 1] :
    aggression  : taille de groupe requise pour attaquer, risque accepté, armée visée
    exploration : part des unités libres envoyées en exploration
    expansion   : nombre de villes visé, priorité aux colons et aux tuiles
    defense     : part des villes gardées, armée visée
"""

import heapq
import math
import random
from typing import Callable, Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple

from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.ai.diplomat import BASIC, Diplomat
from core.ai.formation import form_phalanxes, headcount
from core.ai.local_economy import link_cities, recruit, upgrade_warehouses
from core.ai.unrest import calm_revolt
from core.placement import hop_distances, resource_level
from core.relations import are_hostile, can_capture, friends_of
from core.ai.relief import relieve
from core.systems.combat import Combat
from core.memory import Memory
from core.systems.control_zone import ControlZone
from core.systems.movement import Movement
from world.biome import Biome
from world.city import extension_radius
from world.resources import Resource
from world.unit import UNIT_CLASS_MAP, UnitType

DEFAULT_PARAMS = {"aggression": 0.5, "exploration": 0.5, "expansion": 0.5, "defense": 0.5}

# Colonisation
# Distance minimale (en tuiles) entre deux centres de ville, au moins celle du moteur
CITY_SPACING = max(5, gc.CITY_MIN_SPACING)
SITE_RADIUS = 2  # rayon évalué autour d'un emplacement de ville
SITE_MAX_TRAVEL = 14  # trajet maximal d'un colon, en points de mouvement
SITE_TRAVEL_PENALTY = 0.15  # perte d'intérêt d'un site par point de trajet
SITE_UNKNOWN_VALUE = 0.8  # richesse supposée d'une tuile non découverte
COLON_PATIENCE = 8  # nombre de tours après lequel un colon se contente du site le plus proche
BASE_CITIES = 2  # villes visées sans aucun goût pour l'expansion
EXTRA_CITIES = 6  # villes visées en plus quand expansion vaut 1

# Armée
THREAT_RADIUS = 3  # un ennemi armé à cette distance du territoire menace la ville
BASE_ARMY_PER_CITY = 1
EXTRA_ARMY_PER_CITY = 3  # unités par ville en plus quand aggression ou defense vaut 1
GOLD_PER_EXTRA_UNIT = 50  # une caisse pleine se convertit en unités supplémentaires
MAX_ATTACK_GROUP = 5  # unités requises pour marcher sur une ville quand aggression vaut 0
MAX_EXPLORERS = 4  # borne le temps de calcul du tour
GARRISON_SEARCH_RADIUS = 15
UPKEEP_RESERVE_TURNS = 10  # tours de déficit que la caisse doit couvrir avant de recruter
KILL_BONUS = 1.0
CIVILIAN_BONUS = 0.5

# Dépenses par tour
MAX_PURCHASES = 4
MAX_BUILDS = 3

RECRUITABLE = (UnitType.SOLDIER, UnitType.ARCHER, UnitType.CAVALRY)
# L'or paie les unités, les colons et les tuiles : c'est de loin la ressource la plus utile
RESOURCE_VALUES = {"GOLD": 4.0, "FOOD": 1.0, "WOOD": 1.0, "STONE": 0.7, "IRON": 0.7}


class PurchaseOption(NamedTuple):
    """Dépense envisagée : son intérêt, son coût (réserve comprise) et comment la réaliser."""

    score: float
    cost: Dict[str, int]
    buy: Callable[[], bool]


def tile_value(tile) -> float:
    """Intérêt économique d'une tuile selon sa ressource."""
    if tile.resource == Resource.NONE:
        return 0.0
    return RESOURCE_VALUES[tile.resource.name[:-1]] * resource_level(tile)


def is_military(unit) -> bool:
    return unit.BASE_ATTACK > 0


class BasicAI(BaseAI):
    """IA de royaume pondérée par aggression, exploration, expansion et defense."""

    def __init__(self, kingdom_id: int, params: dict, rng: Optional[random.Random] = None):
        """
        Args:
            kingdom_id: royaume contrôlé.
            params: poids de décision, complétés par DEFAULT_PARAMS.
            rng: générateur aléatoire, à fournir pour un comportement déterministe.
        """
        super().__init__(kingdom_id, {**DEFAULT_PARAMS, **(params or {})})
        self.rng = rng or random.Random()

        # Mémoire entre les tours
        self.known_cities: Dict[int, int] = {}  # centre -> propriétaire, tel que vu en dernier
        self._colon_first_turn: Dict[int, int] = {}  # id du colon -> tour de première activité
        self._refused_sites: Set[int] = set()  # fondation refusée : une ville inconnue est proche

        # Contexte du tour en cours
        self.state = None
        self.engine = None
        self.visible = 0
        self._known_mask = 0
        self.known: Set[int] = set()  # ids des tuiles découvertes
        self._fields: Dict[tuple, Dict[int, float]] = {}
        self._rings: Optional[Dict[int, FrozenSet[int]]] = None  # voir fort_rings
        self._zone: Optional[ControlZone] = None  # voir control_zone
        self._wealth: Dict[int, float] = {}

    # ---------- Déroulé du tour ----------

    def play_turn(self, state, engine) -> None:
        self.state, self.engine = state, engine
        self._fields.clear()
        self._rings = None
        self._wealth.clear()
        self.observe()
        self.negotiate()
        calm_revolt(state, engine, self.kingdom_id)
        self.manage_constructions()
        self.manage_trade()
        self.manage_purchases()
        self.manage_units()

    def negotiate(self) -> None:
        """Laisse agir le conseiller diplomatique, d'après ce que le royaume sait."""
        if self.diplomat is None:
            self.diplomat = self.make_diplomat()
        state, me = self.state, self.kingdom_id
        foreigners = [u for u in state.units if u.owner != me and self._sees(u.tile_id)]
        cities = {center: owner for center, owner in self.known_cities.items() if owner != me}
        homes = [c.center_tile_id for c in self.get_own_cities(state)]
        distances = self._field(homes, UnitType.SOLDIER) if homes and cities else {}
        self.diplomat.observe(state, self.engine, foreigners, cities, distances)
        friends = friends_of(state, me)
        self.diplomat.plan()
        if friends_of(state, me) != friends:
            self._on_new_relations()

    def _on_new_relations(self) -> None:
        """Une paix ou une guerre change les ennemis, leurs zones de contrôle et les trajets."""
        self._fields.clear()
        self._rings = None
        self.observe()

    def make_diplomat(self) -> Diplomat:
        return Diplomat(self.kingdom_id, self.params["aggression"], BASIC)

    # ---------- Connaissance du monde ----------

    def observe(self) -> None:
        """Rafraîchit ce que le royaume voit et ce qu'il a découvert."""
        discovered = self.engine.refresh_discovery(self.kingdom_id)
        self.visible = self.get_visible_tiles(self.state)
        self._zone = None
        self.engine.remember(self.kingdom_id, self.visible)

        new_tiles = discovered & ~self._known_mask
        while new_tiles:
            lowest = new_tiles & -new_tiles
            self.known.add(lowest.bit_length() - 1)
            new_tiles ^= lowest
        self._known_mask = discovered

        # Une ville est vue dès qu'une tuile de son territoire est visible
        for city in self.state.cities:
            if any(self._sees(tile_id) for tile_id in city.tile_ids):
                self.known_cities[city.center_tile_id] = city.owner

    def memory(self) -> Memory:
        """Dernier état vu des tuiles (core/memory.py) : hors de vue, il ne sait rien de plus."""
        return self.state.memories.get(self.kingdom_id) or Memory()

    def known_territory(self) -> Dict[int, int]:
        """Tuiles qu'il sait tenues par une ville, et le royaume qui les tenait."""
        return {t: s.owner for t, s in self.memory().tiles.items() if s.city is not None}

    def _sees(self, tile_id: int) -> bool:
        return bool(self.visible >> tile_id & 1)

    def visible_enemies(self) -> list:
        """Unités ennemies actuellement visibles."""
        return [u for u in self.get_enemy_units(self.state) if self._sees(u.tile_id)]

    def enemy_city_centers(self) -> List[int]:
        """Centres des villes étrangères connues que le royaume peut prendre."""
        return [
            center for center, owner in self.known_cities.items()
            if can_capture(self.state, self.kingdom_id, owner)
        ]

    def own_military(self) -> list:
        """Armée de terre et de l'air ; la marine a ses propres tâches (voir navy.py)."""
        return [u for u in self.get_own_units(self.state) if is_military(u) and not u.is_boat]

    def threats_to(self, city) -> list:
        """Ennemis armés visibles à proximité du territoire d'une ville."""
        enemies = [u for u in self.visible_enemies() if is_military(u)]
        if not enemies:
            return []
        zone = hop_distances(self.state.map, city.tile_ids, limit=THREAT_RADIUS)
        return [u for u in enemies if u.tile_id in zone]

    # ---------- Constructions ----------

    def manage_constructions(self) -> None:
        """Bâtit sur les tuiles les plus rentables du territoire, tant qu'elle en a les moyens."""
        tiles = [
            self.state.map.tiles[tile_id]
            for city in self.get_own_cities(self.state)
            for tile_id in sorted(city.tile_ids)
        ]
        tiles.sort(key=tile_value, reverse=True)
        built = 0
        for tile in tiles:
            if built >= MAX_BUILDS:
                return
            name = self.choose_construction(tile)
            if name and self.engine.build_construction(tile, name, self.kingdom_id):
                built += 1

    def choose_construction(self, tile) -> Optional[str]:
        """Nom du bâtiment adapté à une tuile, ou None s'il n'y a rien d'utile à bâtir.

        Une tuile sans ressource ne produit rien, même bâtie : elle est ignorée.
        """
        if tile.resource == Resource.NONE or tile.building is not None:
            return None
        kind = tile.resource.name[:-1]
        if kind == "FOOD":
            return "Ferme" if tile.biome in (Biome.PLAIN, Biome.FOREST) else None
        if kind == "WOOD":
            return "Scierie" if tile.biome == Biome.FOREST else None
        return "Mine"

    def manage_trade(self) -> None:
        """Relie les villes et agrandit les entrepôts."""
        foreign = {t for t, owner in self.known_territory().items() if owner != self.kingdom_id}
        cities = self.get_own_cities(self.state)
        budget = sum(c.production.get("gold", 0) for c in cities)
        budget -= sum(u.upkeep_cost for u in self.get_own_units(self.state))
        if link_cities(self.engine, self.kingdom_id, self.known, foreign, budget):
            self.forget_roads()
        upgrade_warehouses(self.engine, self.kingdom_id)

    def forget_roads(self) -> None:
        """Oublie les trajets calculés, à appeler après des travaux."""
        self._fields.clear()

    # ---------- Achats ----------

    def manage_purchases(self) -> None:
        """Réalise les achats les plus intéressants.

        Si le meilleur achat est trop cher pour l'instant, elle épargne plutôt que de
        se rabattre sur un achat secondaire.
        """
        for _ in range(MAX_PURCHASES):
            options = self.purchase_options()
            if not options:
                return
            best = max(options, key=lambda option: option.score)
            if not self.engine.can_afford(self.kingdom_id, best.cost) or not best.buy():
                return
            self.observe()

    def purchase_options(self) -> List[PurchaseOption]:
        """Achats envisageables ce tour-ci."""
        if not self.get_own_cities(self.state):
            return []
        options = [self.defender_option(), self.army_option(), self.colon_option(), self.tile_option()]
        return [option for option in options if option is not None]

    def defender_option(self) -> Optional[PurchaseOption]:
        """Garnison d'urgence sur le centre d'une ville menacée et vide."""
        for city in self.get_own_cities(self.state):
            if not self.state.map.tiles[city.center_tile_id].has_units() and self.threats_to(city):
                unit_type = UnitType.SOLDIER
                return PurchaseOption(
                    math.inf,
                    self.engine.unit_cost(unit_type),
                    lambda tile_id=city.center_tile_id: self._buy_unit(unit_type, tile_id),
                )
        return None

    def army_option(self) -> Optional[PurchaseOption]:
        """Recrutement, d'autant plus intéressant que l'armée est loin de la taille visée."""
        missing = 1 - headcount(self.own_military()) / max(1, self.army_target())
        if missing <= 0:
            return None
        unit_type = self.choose_unit_type()
        if not self.can_sustain(UNIT_CLASS_MAP[unit_type].UPKEEP_COST):
            return None
        tile_id = self.muster_tile()
        if tile_id is None:
            return None
        weight = max(self.params["aggression"], self.params["defense"])
        return PurchaseOption(
            weight * missing,
            self.engine.unit_cost(unit_type),
            lambda: self._buy_unit(unit_type, tile_id),
        )

    def colon_option(self) -> Optional[PurchaseOption]:
        """Colon pour une nouvelle ville, si un bon site est connu et qu'aucun colon n'est en route."""
        cities = self.get_own_cities(self.state)
        if len(cities) >= self.city_target():
            return None
        if any(u.unit_type == UnitType.COLON for u in self.get_own_units(self.state)):
            return None
        free = [t for city in cities for t in city.tile_ids if self._is_free(t)]
        site = self.best_city_site(free)
        if site is None:
            return None

        distances = self._field([site], UnitType.COLON)
        start = min(free, key=lambda t: (distances.get(t, math.inf), t))
        gold = self.engine.unit_cost(UnitType.COLON)["gold"]
        return PurchaseOption(
            self.params["expansion"], {"gold": gold}, lambda: self._buy_unit(UnitType.COLON, start)
        )

    def tile_option(self) -> Optional[PurchaseOption]:
        """Annexion de la meilleure tuile découverte à la portée d'une ville."""
        owned = self.known_territory()
        best, best_value = None, 0.0
        radius = extension_radius(self.state, self.kingdom_id)
        for city in self.get_own_cities(self.state):
            in_radius = hop_distances(self.state.map, [city.center_tile_id], radius)
            for tile_id in sorted(in_radius):
                tile = self.state.map.tiles[tile_id]
                if tile_id in owned or tile_id not in self.known or tile.is_water():
                    continue
                value = tile_value(tile)
                if value > best_value and tile.neighbors & city.tile_ids:
                    best, best_value = (tile_id, city), value
        if best is None:
            return None
        # Une tuile d'or rembourse son prix rapidement ; les autres passent après les colons
        score = (0.5 + 0.5 * self.params["expansion"]) * min(1.0, best_value / 4)
        return PurchaseOption(
            score, gc.TILE_BUY_COST, lambda: self.engine.buy_tile(*best, self.kingdom_id)
        )

    def city_target(self) -> int:
        return BASE_CITIES + round(EXTRA_CITIES * self.params["expansion"])

    def army_target(self) -> int:
        """Taille d'armée visée, selon les villes à tenir et la caisse disponible."""
        weight = max(self.params["aggression"], self.params["defense"])
        per_city = BASE_ARMY_PER_CITY + EXTRA_ARMY_PER_CITY * weight
        gold = self.state.player_resources[self.kingdom_id]["gold"]
        return round(per_city * len(self.get_own_cities(self.state)) + gold / GOLD_PER_EXTRA_UNIT)

    def can_sustain(self, extra_upkeep: int) -> bool:
        """Vérifie que les revenus, ou à défaut la caisse, couvrent un entretien supplémentaire."""
        income = sum(c.production.get("gold", 0) for c in self.get_own_cities(self.state))
        upkeep = sum(u.upkeep_cost for u in self.get_own_units(self.state)) + extra_upkeep
        gold = self.state.player_resources[self.kingdom_id]["gold"]
        return income >= upkeep or gold >= (upkeep - income) * UPKEEP_RESERVE_TURNS

    def choose_unit_type(self) -> UnitType:
        """Type d'unité à recruter : le plus rentable contre les ennemis vus, sinon le moins présent."""
        cheapest = min(RECRUITABLE, key=lambda t: self.engine.unit_cost(t)["gold"])
        affordable = [
            t for t in RECRUITABLE if self.engine.can_afford(self.kingdom_id, self.engine.unit_cost(t))
        ]
        if not affordable:
            return cheapest

        enemies = [u for u in self.visible_enemies() if is_military(u)]

        def efficiency(unit_type):
            cls = UNIT_CLASS_MAP[unit_type]
            versus = Combat.EFFECTIVENESS.get(unit_type, {})
            return sum(
                max(0, cls.BASE_ATTACK - e.BASE_DEFENSE) * versus.get(e.unit_type, 1.0) for e in enemies
            )

        counts = {t: 0 for t in RECRUITABLE}
        for unit in self.own_military():
            counts[unit.unit_type] = counts.get(unit.unit_type, 0) + 1
        return max(affordable, key=lambda t: (efficiency(t), -counts[t], self.rng.random()))

    def muster_tile(self) -> Optional[int]:
        """Tuile libre où recruter : le centre d'une ville vide d'abord, sinon son territoire."""
        cities = self.get_own_cities(self.state)
        for city in cities:
            if self._is_free(city.center_tile_id):
                return city.center_tile_id
        free = [
            t
            for city in cities
            for t in sorted(city.tile_ids)
            if self._is_free(t) and not self.state.map.tiles[t].is_water()
        ]
        return self.rng.choice(free) if free else None

    def _buy_unit(self, unit_type: UnitType, tile_id: int) -> bool:
        return recruit(self.engine, self.kingdom_id, unit_type, tile_id) is not None

    # ---------- Colons ----------

    def play_colon(self, unit) -> None:
        """Mène un colon au meilleur site connu et y fonde une ville, explore s'il n'y en a pas."""
        first_turn = self._colon_first_turn.setdefault(unit.id, self.state.turn)
        hurry = self.state.turn - first_turn >= COLON_PATIENCE
        site = self.best_city_site([unit.tile_id], nearest=hurry)
        if site is None:
            self.explore(unit)
            return
        if site != unit.tile_id:
            self.step_towards(unit, [site])
        if site == unit.tile_id:
            self.found_city(unit)

    def found_city(self, unit) -> None:
        """Fonde une ville sur place, ou retient que le moteur y refuse toute fondation."""
        if not self.engine.found_city(unit):
            self._refused_sites.add(unit.tile_id)
        self.observe()

    def best_city_site(self, origins: List[int], nearest: bool = False) -> Optional[int]:
        """Meilleur emplacement de ville connu et accessible à un colon depuis origins.

        Args:
            origins: tuiles d'où part le colon.
            nearest: ne tient compte que de la distance.
        """
        if not origins:
            return None
        travel = self._field(origins, UnitType.COLON, SITE_MAX_TRAVEL)
        too_close = self._tiles_near_cities()
        dangerous = hop_distances(
            self.state.map,
            [u.tile_id for u in self.visible_enemies() if is_military(u)],
            limit=THREAT_RADIUS,
        )
        best, best_score = None, -math.inf
        for tile_id, distance in travel.items():
            if tile_id in too_close or tile_id in dangerous:
                continue
            if self.state.map.tiles[tile_id].is_water():
                continue
            if distance > 0 and not self._is_free(tile_id):
                continue
            wealth = 1.0 if nearest else self.site_wealth(tile_id)
            score = wealth / (1 + SITE_TRAVEL_PENALTY * distance)
            if score > best_score:
                best, best_score = tile_id, score
        return best

    def site_wealth(self, tile_id: int) -> float:
        """Richesse estimée des alentours d'un emplacement de ville."""
        if tile_id not in self._wealth:
            total = 0.0
            for t in hop_distances(self.state.map, [tile_id], limit=SITE_RADIUS):
                total += tile_value(self.state.map.tiles[t]) if t in self.known else SITE_UNKNOWN_VALUE
            self._wealth[tile_id] = total
        return self._wealth[tile_id]

    def _city_spacing_centers(self):
        return [c for c in self.known_cities if c in self.state.map.tiles]

    def _tiles_near_cities(self) -> Set[int]:
        """Tuiles trop proches d'une ville connue, ou déjà dans un territoire connu."""
        centers = self._city_spacing_centers()
        tiles = self.state.map.tiles
        near = set(hop_distances(  # par la terre ; l'inconnu est supposé terrestre
            self.state.map, centers, CITY_SPACING - 1,
            lambda t: t not in self.known or not tiles[t].is_water(),
        ))
        near.update(self.known_territory())
        return near | self._refused_sites

    # ---------- Unités militaires ----------

    def manage_units(self) -> None:
        """Délivre d'abord les villes occupées, puis fait jouer les colons, les garnisons et le reste."""
        relieved = self.relieve_cities()
        for unit in self.get_own_units(self.state):
            if unit.unit_type == UnitType.COLON:
                self.play_colon(unit)

        self.form_phalanxes()
        garrisons = self.assign_garrisons()
        free_units = []
        for unit in self.own_military():
            if unit.id in relieved:
                continue
            if unit.id in garrisons:
                self.play_garrison(unit, garrisons[unit.id])
            else:
                free_units.append(unit)

        explorers = self.explorer_count(len(free_units))
        for unit in free_units:
            if not self._alive(unit) or self.fight(unit) or self.visit_ruin(unit) or self.advance(unit):
                continue
            if explorers > 0 and self.explore(unit):
                explorers -= 1
                self.fight(unit)
            else:
                self.return_home(unit)

    def relieve_cities(self) -> Set[int]:
        """Attaque ceux qui occupent ses villes. Rend les unités employées (voir relief.py)."""
        return relieve(
            self.state, self.engine, self.kingdom_id, self.own_military(), self.reachable,
            lambda unit, tile_id: self.engine.move_unit(unit, tile_id, self.control_zone())
            and self.observe(),
            lambda unit, tile_id: self.step_towards(unit, [tile_id]),
            self.observe,
        )

    def form_phalanxes(self) -> None:
        """Resserre en phalange la garnison d'une ville dont l'ennemi approche."""
        foes = [u for u in self.visible_enemies() if is_military(u)]
        if form_phalanxes(self.engine, self.kingdom_id, self.own_military(), foes, guards_only=True):
            self.observe()

    def visit_ruin(self, unit) -> bool:
        """Fouille une ruine connue qui est à portée ce tour-ci."""
        sites = set(self.engine.known_ruins(self.kingdom_id, self.known))
        if not sites or not unit.can_move():
            return False
        for tile_id in sorted(sites & self.reachable(unit)):
            if self.engine.move_unit(unit, tile_id, self.control_zone()):
                self.observe()
                return True
        return False

    def assign_garrisons(self) -> Dict[int, object]:
        """Associe une unité à chaque ville à garder : {id de l'unité: ville}.

        Les villes menacées sont toujours gardées. Les autres le sont selon defense, avec
        la moitié de l'armée au plus : la première unité recrutée part explorer.
        """
        cities = self.get_own_cities(self.state)
        threatened = {c.id for c in cities if self.threats_to(c)}
        cities.sort(key=lambda c: (c.id not in threatened, -c.age, c.id))
        available = {u.tile_id: u for u in self.own_military()}
        peaceful = min(math.ceil(self.params["defense"] * len(cities)), len(available) // 2)
        wanted = max(len(threatened), peaceful)

        assigned = {}
        for city in cities[:wanted]:
            distances = hop_distances(
                self.state.map,
                [city.center_tile_id],
                limit=GARRISON_SEARCH_RADIUS,
                passable=lambda t: not self.state.map.tiles[t].is_water(),
            )
            nearby = [t for t in available if t in distances]
            if nearby:
                unit = available.pop(min(nearby, key=lambda t: (distances[t], t)))
                assigned[unit.id] = city
        return assigned

    def play_garrison(self, unit, city) -> None:
        """Rejoint puis tient le centre de la ville, en attaquant ce qui passe à portée."""
        if unit.tile_id != city.center_tile_id:
            self.step_towards(unit, [city.center_tile_id])
        self.attack(unit)

    def explorer_count(self, free_units: int) -> int:
        return min(MAX_EXPLORERS, math.ceil(self.params["exploration"] * free_units))

    def fight(self, unit) -> bool:
        """Prend une ville ou attaque un ennemi déjà à portée."""
        return self.capture(unit) or self.attack(unit)

    def capture(self, unit) -> bool:
        """Entre dans une ville ennemie sans défense si elle est à portée de mouvement."""
        targets = {c for c in self.enemy_city_centers() if self._sees(c) and self._is_free(c)}
        if unit.FLY or not targets or not unit.can_move():
            return False
        for tile_id in sorted(targets & self.reachable(unit)):
            if self.engine.move_unit(unit, tile_id, self.control_zone()):
                self.observe()
                return True
        return False

    def attack(self, unit) -> bool:
        """Attaque la meilleure cible à portée, si l'échange est acceptable."""
        if not self._alive(unit) or not unit.unit_can_attack():
            return False
        best, best_score = None, 0.0
        friends = friends_of(self.state, self.kingdom_id)
        for tile_id in sorted(Movement.get_attackable_tiles(self.state.map, unit, friends)):
            enemy = self.state.map.tiles[tile_id].units[0]
            if not are_hostile(self.state, self.kingdom_id, enemy.owner) or not self._sees(tile_id):
                continue
            score = self.attack_score(unit, enemy) if self.is_target(enemy) else 0.0
            if score > best_score:
                best, best_score = tile_id, score
        if best is None:
            return False
        success = self.engine.attack_unit(unit, best)["success"]
        self.observe()
        return success

    def is_target(self, enemy) -> bool:
        """Indique si l'IA accepte de s'en prendre à cette unité."""
        return True

    def attack_score(self, unit, enemy) -> float:
        """Intérêt d'une attaque, nul si elle est inutile ou trop risquée.

        Le risque est ce que l'ennemi infligerait en retour ; aggression le relativise.
        """
        dealt = self.engine.combat.compute_damage(self.state, unit, enemy) / max(1, enemy.hp)
        if dealt <= 0:
            return 0.0
        taken = self.engine.combat.compute_damage(self.state, enemy, unit) / max(1, unit.hp)
        if dealt < 1 and dealt < taken * (1 - self.params["aggression"]):
            return 0.0
        return dealt + (KILL_BONUS if dealt >= 1 else 0) + (0 if is_military(enemy) else CIVILIAN_BONUS)

    def advance(self, unit) -> bool:
        """Marche vers l'objectif le plus proche, puis attaque si possible."""
        targets = self.advance_targets()
        if not targets or not self.step_towards(unit, targets):
            return False
        self.fight(unit)
        return True

    def advance_targets(self) -> List[int]:
        """Objectifs de marche : ennemis visibles, et villes connues si l'armée est assez grande."""
        targets = [u.tile_id for u in self.visible_enemies() if self.is_target(u)]
        group = max(1, round(MAX_ATTACK_GROUP * (1 - self.params["aggression"])))
        if headcount(self.own_military()) >= group:
            targets += self.enemy_city_centers()
        return targets

    def explore(self, unit) -> bool:
        """Va vers la plus proche tuile connue bordant l'inconnu."""
        tiles = self.state.map.tiles
        frontier = [
            t
            for t in self.known
            if t != unit.tile_id and self._can_enter(unit.unit_type, tiles[t]) and tiles[t].neighbors - self.known
        ]
        return bool(frontier) and self.step_towards(unit, frontier)

    def return_home(self, unit) -> bool:
        """Ramène une unité inoccupée vers le territoire du royaume."""
        home = {t for city in self.get_own_cities(self.state) for t in city.tile_ids}
        if not home or unit.tile_id in home:
            return False
        return self.step_towards(unit, home)

    # ---------- Déplacements ----------

    def reachable(self, unit) -> Set[int]:
        """Tuiles découvertes où l'unité peut aller ce tour-ci."""
        return Movement.get_reachable_tiles(self.state, unit, self.control_zone()) & self.known

    def fort_rings(self, unit_type: UnitType) -> Dict[int, FrozenSet[int]]:
        """Tuiles entre lesquelles les forts ennemis connus interdisent à ce type de passer."""
        if UNIT_CLASS_MAP[unit_type].BASE_ATTACK <= 0:
            return {}
        if self._rings is None:
            self._rings = self.control_zone().fort_rings()
        return self._rings

    def control_zone(self) -> ControlZone:
        """Zones de contrôle ennemies, d'après ce que le royaume voit en ce moment."""
        if self._zone is None:
            self._zone = ControlZone(self.state, self.kingdom_id, self.visible)
        return self._zone

    def step_towards(self, unit, targets: Iterable[int]) -> bool:
        """Déplace l'unité vers la plus proche des cibles, si cela l'en rapproche."""
        if not self._alive(unit) or not unit.can_move():
            return False
        field = self._field(targets, unit.unit_type)
        here = field.get(unit.tile_id, math.inf)
        if here == math.inf:
            return False
        options = [(field[t], t) for t in self.reachable(unit) if t in field]
        if not options:
            return False
        distance, tile_id = min(options)
        if distance >= here or not self.engine.move_unit(unit, tile_id, self.control_zone()):
            return False
        self.observe()
        return True

    def _field(
        self, targets: Iterable[int], unit_type: UnitType, limit: float = math.inf
    ) -> Dict[int, float]:
        """Coût de trajet de chaque tuile découverte vers la plus proche des cibles (Dijkstra).

        Le résultat est partagé entre les unités de même type pendant tout le tour.
        """
        sources: FrozenSet[int] = frozenset(targets)
        key = (sources, unit_type, limit, len(self.known))
        if key in self._fields:
            return self._fields[key]

        tiles, rings, no_fort = self.state.map.tiles, self.fort_rings(unit_type), frozenset()
        costs = {b: Movement.get_movement_cost(b, unit_type) for b in Biome}
        # Une cible peut être inaccessible en soi (bateau en mer) : on s'en approche seulement
        costs = {b: 1.0 if cost == math.inf else cost for b, cost in costs.items()}
        distances: Dict[int, float] = {t: 0.0 for t in sources}
        heap: List[Tuple[float, int]] = [(0.0, t) for t in sorted(sources)]
        while heap:
            distance, current = heapq.heappop(heap)
            if distance > distances[current]:
                continue
            # Le champ se lit à rebours : venir d'un voisin coûte l'entrée sur current
            next_distance = distance + costs[tiles[current].biome]
            if next_distance > limit:
                continue
            forts = rings.get(current, no_fort)
            for neighbor in tiles[current].neighbors:
                if forts and forts & rings.get(neighbor, no_fort):
                    continue
                if neighbor not in self.known or not self._can_enter(unit_type, tiles[neighbor]):
                    continue
                if next_distance < distances.get(neighbor, math.inf):
                    distances[neighbor] = next_distance
                    heapq.heappush(heap, (next_distance, neighbor))
        self._fields[key] = distances
        return distances

    @staticmethod
    def _can_enter(unit_type: UnitType, tile) -> bool:
        if tile.is_water():
            return Movement.get_movement_cost(tile.biome, unit_type) != math.inf
        return UNIT_CLASS_MAP[unit_type].LAND_AFFINITY

    def _is_free(self, tile_id: int) -> bool:
        """Tuile sans unité, pour autant que le royaume le sache."""
        return not self._sees(tile_id) or not self.state.map.tiles[tile_id].has_units()

    def _alive(self, unit) -> bool:
        """Une unité peut mourir pendant le tour, par exemple sous une riposte."""
        return any(u is unit for u in self.state.units)
