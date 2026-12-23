"""
Planification économique du royaume : recherche, bâtiments, tuiles et nouvelles villes.

Chaque dépense possible est ramenée à une même unité, le rendement (or gagné par tour
pour une pièce dépensée), et la meilleure passe d'abord. Une dépense encore trop chère
fait épargner plutôt que se rabattre sur une moins bonne.
"""

import math
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Set

from config import GameConfig as gc
from core.ai.local_economy import link_cities, recruit, upgrade_warehouses
from core.ai.utility.foresight import UNKNOWN_YIELD, city_outlook, tile_yield
from core.ai.utility.world_view import WorldView
from core.map_size import MapSize
from core.placement import resource_level
from core.relations import partners_of
from core.systems.research import Research
from world.biome import Biome
from world.city import extension_radius
from world.construction import University
from world.resources import Resource
from world.technology import TECH_TREE, Technology
from world.unit import UnitType

# Équivalents en or par tour
# Impôt des habitants qu'une nourriture de plus par tour fera naître
GOLD_PER_FOOD = 1 / (gc.CITY_INHABITANTS_PER_TAX_GOLD * (1 + gc.CITY_GROWTH_SURPLUS_THRESHOLD))
MATERIAL_VALUE = 0.5  # une unité de bois ou de pierre quand le royaume en manque (x material_bias)
SPARE_VALUE = 0.1  # intérêt d'une tuile qui ne produit rien d'utile
CITY_GROWTH_DISCOUNT = 0.5  # une ville neuve ne rend son potentiel qu'en grandissant
UNKNOWN_TILE_VALUE = 0.3
MIN_TILE_VALUE = 0.3  # une tuile annexée doit au moins rembourser son prix en trente tours

# Matériaux
MATERIAL_BASE_INCOME = 2  # revenu visé, plus un par ville
MATERIAL_FILL = 0.75  # part de la capacité au-delà de laquelle le royaume n'en manque plus

# Colonisation
SITE_RADIUS = 2
SITE_SEARCH = 10  # rayon de recherche des sites autour du territoire
SITE_TRAVEL_PENALTY = 0.25
FIRST_SITE_SEARCH = 6
DANGER_RADIUS = 3

TREASURY_TURNS = 20  # durée pendant laquelle le trésor doit pouvoir combler un déficit

# Bornes du temps de calcul
MAX_PURCHASES = 25  # par tour
MAX_CITIES = 60


class Purchase(NamedTuple):
    """Dépense envisagée : rendement, prix en or et réalisation (False si refusée)."""

    score: float
    gold: float
    buy: Callable[[], bool]


class Site(NamedTuple):
    """Emplacement de ville."""

    tile_id: int
    distance: int  # en tuiles depuis l'origine la plus proche
    value: float  # or par tour attendu


def resource_kind(tile) -> Optional[str]:
    return None if tile.resource == Resource.NONE else tile.resource.name[:-1]


class Economy:
    """Décisions économiques d'un royaume, à partir de sa vue du monde."""

    def __init__(self, view: WorldView, weights: Dict[str, float]):
        self.view = view
        self.weights = weights
        self.colon_sites: Dict[int, int] = {}  # id du colon -> site visé
        self._refused: Set[int] = set()  # tuiles où annexer ou fonder a échoué : ville inconnue

    @property
    def gold(self) -> float:
        return self.view.state.player_resources[self.view.kingdom_id]["gold"]

    def begin_turn(self) -> None:
        view = self.view
        self.income = sum(c.production.get("gold", 0) for c in view.cities)
        self._taken = view.foreign_land.union(self._refused, *(c.tile_ids for c in view.cities))
        self._annexable: Dict[int, List[int]] = {}
        self._site_values: Dict[int, float] = {}
        self._assess_materials()
        self.saving = self._wealth_in_sight()

    def _assess_materials(self) -> None:
        """Manque de matériaux, de 0 (abondance) à 1."""
        cities = self.view.cities
        stock = self.view.state.player_resources[self.view.kingdom_id]
        wanted = MATERIAL_BASE_INCOME + len(cities)
        self.shortage = {}
        for name in ("wood", "stone", "iron"):
            income = sum(c.production.get(name, 0) for c in cities)
            enough = cities and stock[name] >= MATERIAL_FILL * stock.capacity(name)
            self.shortage[name] = 0.0 if enough else max(0.0, 1 - income / wanted)

    def _material_value(self, name: str, amount: float) -> float:
        """Équivalent en or de `amount` unités d'un matériau, nul s'il n'en manque pas."""
        return MATERIAL_VALUE * self.weights["material_bias"] * self.shortage[name] * amount

    def upkeep(self) -> float:
        """Entretien par tour des unités et des bâtiments."""
        view = self.view
        units = sum(u.upkeep_cost for u in view.units)
        return units + sum(c.get_constructions_upkeep(view.state.map) for c in view.cities)

    def _wealth_in_sight(self) -> bool:
        """Vrai si thésauriser fait gagner plus tôt que finir l'arbre technologique.

        Le royaume cesse alors d'investir.
        """
        view = self.view
        goal = MapSize.of(view.state.map).wealth_goal
        net = self.income - self.upkeep()
        if net <= 0:
            return False
        if view.state.player_resources[view.kingdom_id].capacity("gold") < goal:
            return False  # les villes ne pourraient pas garder un tel trésor
        kingdom = view.state.get_kingdom(view.kingdom_id)
        missing = sum(t.cost for t in TECH_TREE.values() if t.id not in kingdom.researched)
        science = Research.science_per_turn(view.state, view.kingdom_id)
        tech_turns = (missing - kingdom.research_progress) / science if science else math.inf
        wealth_turns = max(0.0, (goal - self.gold) / net) + gc.VICTORY_WEALTH_TURNS
        return wealth_turns < min(tech_turns, self.weights["wealth_horizon"])

    # ---------- Recherche ----------

    def plan_research(self) -> None:
        """Vise la technologie de meilleur rapport intérêt / coût, prérequis compris."""
        kingdom = self.view.state.get_kingdom(self.view.kingdom_id)
        if kingdom is None or kingdom.current_research or not self.view.cities:
            return
        chains = [self._missing_chain(kingdom, t) for t in TECH_TREE.values() if t.id not in kingdom.researched]
        if not chains:
            return
        self._buildings = [
            c.name for city in self.view.cities for c in city.get_constructions(self.view.state.map)
        ]
        best = max(chains, key=lambda chain: sum(map(self.tech_value, chain)) / sum(t.cost for t in chain))
        ready = [t for t in best if Research.can_research(kingdom, t.id)]
        self.view.engine.start_research(kingdom.kingdom_id, min(ready, key=lambda t: t.cost).id)

    @staticmethod
    def _missing_chain(kingdom, goal: Technology) -> List[Technology]:
        chain, stack = {}, [goal.id]
        while stack:
            tech = TECH_TREE[stack.pop()]
            if tech.id not in kingdom.researched and tech.id not in chain:
                chain[tech.id] = tech
                stack.extend(tech.prerequisites)
        return list(chain.values())

    def tech_value(self, tech: Technology) -> float:
        """Intérêt d'une technologie, en or par tour pour le royaume actuel."""
        forces = self.view.army()
        cities, army = len(self.view.cities), len(forces)
        boats = sum(unit.unit_type == UnitType.BOAT for unit in self.view.units)
        count, w = self._buildings.count, self.weights
        science = Research.science_per_turn(self.view.state, self.view.kingdom_id)
        values = {
            "farm_food_bonus": GOLD_PER_FOOD * count("Ferme"),
            "sawmill_wood_bonus": self._material_value("wood", count("Scierie")),
            "mine_stone_bonus": self._material_value("stone", count("Mine")),
            "city_gold_bonus": cities,
            "growth_bonus": 2.0 * cities,
            "science_bonus": 1.5 * science,
            "attack_bonus": w["military_tech"] * (2 + army),
            "defense_bonus": w["military_tech"] * (2 + army),
            "naval_attack_bonus": w["military_tech"] * boats,
            "supply_range_bonus": w["military_tech"] * 0.1 * army,
            "movement_bonus": w["exploration_tech"] * (1 + 0.2 * cities),
            "vision_bonus": w["exploration_tech"] * 0.5,
            "phalanx": w["military_tech"] * 0.1 * sum(u.unit_type == UnitType.SOLDIER for u in forces),
            "field_healing": w["military_tech"] * 0.05 * army,
            "city_radius_bonus": 0.5 * cities,
            "partner_vision": w["exploration_tech"] * 0.5 * len(
                partners_of(self.view.state, self.view.kingdom_id)
            ),
        }
        return 0.05 + sum(values.get(key, 0) * amount for key, amount in tech.effects.items())

    # ---------- Bâtiments ----------

    def plan_buildings(self) -> None:
        """Dépense les matériaux dans l'ordre d'intérêt."""
        view = self.view
        if not view.cities:
            return
        options, spare, universities = self.building_options(view.cities)

        # Universités sur les tuiles les moins utiles, dans la limite du budget
        options += [
            (1.0, tile_id, "Université")
            for _, tile_id in sorted(spare)[:self._affordable_universities(universities)]
        ]
        for _, tile_id, name in sorted(options, key=lambda o: (-o[0], o[1])):
            view.engine.build_construction(view.tiles[tile_id], name, view.kingdom_id)

    def building_options(self, cities) -> tuple:
        """Bâtiments utiles sur les terres de ces villes.

        Returns:
            (options [(intérêt, tuile, nom)], tuiles peu utiles [(intérêt, tuile)],
            Universités déjà bâties)
        """
        view, options, spare, universities = self.view, [], [], 0
        for city in cities:
            hunger = self.food_need(city)
            for tile_id in sorted(city.tile_ids):
                tile = view.tiles[tile_id]
                if tile.building is not None:
                    universities += isinstance(tile.building, University)
                    continue
                kind, level = resource_kind(tile), resource_level(tile)
                if kind == "GOLD":
                    options.append((3.0 * level, tile_id, "Mine"))
                elif kind == "FOOD" and tile.biome in (Biome.PLAIN, Biome.FOREST):
                    food = level + view.effect("farm_food_bonus")
                    options.append((food * (0.1 + GOLD_PER_FOOD * hunger), tile_id, "Ferme"))
                elif kind == "WOOD" and tile.biome == Biome.FOREST:
                    options.append((0.05 * level + self._material_value("wood", level), tile_id, "Scierie"))
                elif kind in ("STONE", "IRON") and self.shortage[kind.lower()] > 0:
                    options.append((self._material_value(kind.lower(), level), tile_id, "Mine"))
                if tile.biome != Biome.MOUNTAIN and not tile.is_water() and kind not in ("GOLD", "FOOD"):
                    spare.append((self.tile_value(tile), tile_id))
        return options, spare, universities

    def plan_trade(self) -> None:
        """Relie les villes et agrandit les entrepôts."""
        engine, owner = self.view.engine, self.view.kingdom_id
        budget = self.income - self.upkeep()
        if link_cities(engine, owner, self.view.known, self.view.foreign_land, budget):
            self.view.forget_roads()
        upgrade_warehouses(engine, owner)

    def _affordable_universities(self, built: int) -> int:
        """Universités à ajouter sans dépasser la part de la science ni vider le trésor.

        Un trésor vide ferme toutes les Universités : mieux vaut une de moins. L'or en caisse
        peut couvrir un léger déficit, étalé sur TREASURY_TURNS tours.
        """
        if self.saving:
            return 0
        share = self.weights["science_share"] * (self.income - self.weights["science_floor"])
        share -= built * University.UPKEEP
        margin = self.income - self.upkeep() + self.gold / TREASURY_TURNS
        return max(0, int(min(share, margin) // University.UPKEEP))

    # ---------- Valeur des tuiles et des sites ----------

    def food_need(self, city) -> float:
        """Besoin de nourriture d'une ville : 1 si sa croissance va s'arrêter, 0 si elle a de la marge."""
        capacity = city.production["food"] / (1 + gc.CITY_GROWTH_SURPLUS_THRESHOLD)
        return max(0.0, min(1.0, 1 - (capacity - city.population) / self.weights["food_horizon"]))

    def tile_value(self, tile, hunger: float = 0.8) -> float:
        """Or par tour qu'une tuile rapportera une fois bâtie."""
        kind, level = resource_kind(tile), resource_level(tile)
        if kind == "GOLD":
            return 2.0 * level
        if kind == "FOOD":
            farmable = tile.biome in (Biome.PLAIN, Biome.FOREST)
            food = 2 * level + self.view.effect("farm_food_bonus") if farmable else level
            return GOLD_PER_FOOD * hunger * food
        if kind in ("WOOD", "STONE", "IRON"):
            return SPARE_VALUE + self._material_value(kind.lower(), level)
        return SPARE_VALUE

    def _occupy(self, tile_id: int) -> None:
        """Tient les caches à jour quand une tuile cesse d'être libre."""
        self._taken.add(tile_id)
        for tiles in self._annexable.values():
            if tile_id in tiles:
                tiles.remove(tile_id)
        for site in self.view.near(tile_id, SITE_RADIUS):
            self._site_values.pop(site, None)

    def _site_value(self, tile_id: int) -> float:
        if tile_id not in self._site_values:
            tiles, value = self.view.tiles, 0.0
            for t in self.view.near(tile_id, SITE_RADIUS):
                if t not in self.view.known:
                    value += UNKNOWN_TILE_VALUE
                elif t not in self._taken and not tiles[t].is_water():
                    value += self.tile_value(tiles[t])
            base = gc.CITY_BASE_PRODUCTION["gold"] + self.view.effect("city_gold_bonus")
            self._site_values[tile_id] = base + CITY_GROWTH_DISCOUNT * value
        return self._site_values[tile_id]

    def _candidate_sites(self, origins: Iterable[int], radius: int) -> Dict[int, int]:
        """Sites autorisés : {tuile: distance}, à l'écart des villes, du danger et des unités."""
        view = self.view
        origins = set(origins)
        distances = view.hops(origins, radius, lambda t: t in view.known and t not in view.enemies)
        centers = [c.center_tile_id for c in view.cities]
        centers += list(view.foreign_cities) + list(self.colon_sites.values())
        spacing = max(gc.CITY_MIN_SPACING, self.weights["spacing"])
        # La distance entre villes ne compte que la terre ; l'inconnu est supposé terrestre
        excluded = set(view.hops(
            centers, spacing - 1, lambda t: t not in view.known or not view.tiles[t].is_water()
        ))
        excluded.update(view.hops([u.tile_id for u in view.armed_enemies()], DANGER_RADIUS))
        excluded.update(self._taken)
        return {
            t: d for t, d in distances.items()
            if t not in excluded and not view.tiles[t].is_water() and (t in origins or view.is_free(t))
        }

    def best_site(self, origins: Iterable[int]) -> Optional[Site]:
        """Meilleur emplacement d'une ville supplémentaire."""
        sites = [
            Site(t, d, self._site_value(t))
            for t, d in self._candidate_sites(origins, SITE_SEARCH).items()
        ]
        return max(sites, key=lambda s: (s.value / (1 + SITE_TRAVEL_PENALTY * s.distance), -s.tile_id), default=None)

    def first_site(self, origin: int) -> Optional[Site]:
        """Emplacement de la première ville, comparé par simulation de l'ouverture."""
        view = self.view
        remaining = max(8, int(self.weights["site_horizon"]) - view.state.turn)
        stock = view.state.player_resources[view.kingdom_id]
        best = None
        for t, d in sorted(self._candidate_sites([origin], FIRST_SITE_SEARCH).items()):
            around = [
                tile_yield(view.tiles[n]) if n in view.known else UNKNOWN_YIELD
                for n in sorted(view.near(t, SITE_RADIUS)) if n != t
            ]
            travel = max(0, view.turns(d, UnitType.COLON) - 1)
            value = city_outlook(tile_yield(view.tiles[t]), around, max(1, remaining - travel), stock)
            if best is None or value > best.value:
                best = Site(t, d, value)
        return best

    # ---------- Achats ----------

    def spend(self, recruit: Callable[[], Optional[Purchase]]) -> None:
        """Achète tant que la meilleure dépense est abordable.

        Args:
            recruit: donne le recrutement souhaité par l'armée, comparé aux investissements.
        """
        if self.saving:
            return
        for _ in range(MAX_PURCHASES):
            options = [o for o in (recruit(), self._tile_purchase(), self._colon_purchase()) if o]
            if not options:
                return
            best = max(options, key=lambda o: o.score)
            if self.gold < best.gold or not best.buy():
                return

    def annexable(self, city) -> List[int]:
        """Tuiles découvertes qu'une ville peut annexer."""
        if city.id not in self._annexable:
            view = self.view
            near = view.near(city.center_tile_id, extension_radius(view.state, view.kingdom_id))
            self._annexable[city.id] = [
                t for t in sorted(near)
                if t not in self._taken and t in view.known and not view.tiles[t].is_water()
                and view.tiles[t].neighbors & city.tile_ids
            ]
        return self._annexable[city.id]

    def _tile_purchase(self) -> Optional[Purchase]:
        best, best_value = None, MIN_TILE_VALUE
        for city in self.view.cities:
            hunger = self.food_need(city)
            for tile_id in self.annexable(city):
                value = self.tile_value(self.view.tiles[tile_id], hunger)
                if value > best_value:
                    best, best_value = (tile_id, city), value
        if best is None:
            return None
        price = gc.TILE_BUY_COST["gold"]
        return Purchase(self.weights["tile_bias"] * best_value / price, price, lambda: self._annex(*best))

    def _annex(self, tile_id: int, city) -> bool:
        self._occupy(tile_id)
        if not self.view.engine.buy_tile(tile_id, city, self.view.kingdom_id):
            # Refus : la tuile appartient à une ville que le royaume n'a pas encore vue
            self._refused.add(tile_id)
            return True
        del self._annexable[city.id]  # son territoire touche de nouvelles tuiles
        city.calculate_production(self.view.state.map)
        self._assess_materials()
        self.view.refresh()
        return True

    def _colon_purchase(self) -> Optional[Purchase]:
        view = self.view
        if len(view.colons()) >= self.weights["max_colons"] or len(view.cities) >= MAX_CITIES:
            return None
        origins = view.free_territory()
        site = self.best_site(origins) if origins else None
        if site is None:
            return None
        price = view.engine.unit_cost(UnitType.COLON)["gold"]
        return Purchase(self.weights["colon_bias"] * site.value / price, price, lambda: self._send_colon(site, origins))

    def _send_colon(self, site: Site, origins: List[int]) -> bool:
        view = self.view
        field = self._colon_field(site.tile_id)
        start = min((t for t in origins if t in field), key=lambda t: (field[t], t), default=None)
        unit = start is not None and recruit(view.engine, view.kingdom_id, UnitType.COLON, start)
        if not unit:
            return False
        view.refresh()
        self.play_colon(unit)
        return True

    # ---------- Colons ----------

    def _colon_field(self, tile_id: int) -> Dict[int, float]:
        view = self.view
        return view.hops([tile_id], 2 * SITE_SEARCH, lambda t: t in view.known and t not in view.enemies)

    def play_colons(self) -> List[object]:
        """Mène chaque colon vers son site ; retourne ceux qui n'en ont pas trouvé."""
        colons = self.view.colons()
        ids = {u.id for u in colons}
        self.colon_sites = {uid: site for uid, site in self.colon_sites.items() if uid in ids}
        return [u for u in colons if not self.play_colon(u)]

    def play_colon(self, unit) -> bool:
        """Avance un colon et fonde la ville s'il est arrivé. False s'il n'a aucun site."""
        view = self.view
        self.colon_sites.pop(unit.id, None)
        site = self.best_site([unit.tile_id]) if view.cities else self.first_site(unit.tile_id)
        if site is None:
            return False
        self.colon_sites[unit.id] = site.tile_id
        if unit.tile_id != site.tile_id:
            view.step(unit, self._colon_field(site.tile_id))
        if unit.tile_id == site.tile_id:
            del self.colon_sites[unit.id]
            if view.engine.found_city(unit):
                view.refresh()
            else:  # une ville que le royaume n'a pas encore vue est trop proche
                self._refused.add(site.tile_id)
            self._occupy(site.tile_id)
        return True
