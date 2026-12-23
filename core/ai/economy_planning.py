"""
Gestion économique d'AdvancedAI : finances, constructions, achats et expansion.

Tout se ramène à un rendement en or : la nourriture vaut l'impôt des habitants qu'elle fera
naître, les matériaux ne valent cher que lorsqu'ils manquent.
"""

import math
from typing import List, Optional, Set

from config import GameConfig as gc
from core.ai.basic_ai import COLON_TRAVEL_RESERVE, PurchaseOption, is_military
from core.ai.formation import headcount
from core.ai.local_economy import recruit
from core.ai.strategy import Phase, choose_technology
from core.ai.tactics import WORTH_UPKEEP_TURNS
from core.placement import resource_level
from core.systems.combat import Combat
from world.biome import Biome
from world.city import extension_radius
from world.construction import University
from world.technology import kingdom_effect
from world.unit import UNIT_CLASS_MAP, UnitType

# Finances et constructions
# Or d'impôt que rapporte, à terme, une nourriture par tour
GOLD_PER_FOOD = 1 / (gc.CITY_INHABITANTS_PER_TAX_GOLD * (1 + gc.CITY_GROWTH_SURPLUS_THRESHOLD))
MATERIAL_VALUE = 0.05  # valeur en or du bois, de la pierre et du fer, vite excédentaires
SCARCE_VALUE = 0.6  # valeur du bois et de la pierre tant qu'ils freinent les constructions
COMFORT_FILL = 0.75  # part de la capacité de stockage qui met à l'abri de la pénurie
COMFORT_INCOME = 4  # production par tour qui met à l'abri de la pénurie
MAX_BUILDS = 10
MAX_PURCHASES = 12
YIELD_CONFIDENCE = 0.7  # une nourriture met plusieurs tours à devenir de l'impôt
MIN_SAVINGS = 0.5  # épargne supposée par tour d'un royaume dont le budget est à l'équilibre
GOOD_TILE_YIELD = 2.0  # rendement (or par tour) à partir duquel une tuile passe avant tout
# Part des revenus bruts consacrée aux Universités
SCIENCE_SHARE = {Phase.EARLY: 0.0, Phase.MID: 0.15, Phase.LATE: 0.3}
# Part des revenus bruts consacrée à l'entretien de l'armée, avant pondération
ARMY_SHARE = {Phase.EARLY: 0.2, Phase.MID: 0.35, Phase.LATE: 0.7}
MAX_ARMY = 60  # borne le temps de calcul du tour
IDLE_ARMY_SHARE = 0.2  # sans ville à conquérir par la terre, l'armée se borne à défendre
TREASURY_RESERVE_TURNS = 5  # tours de déficit que la caisse doit couvrir

# Expansion
BASE_CITIES = 5
EXTRA_CITIES = 12  # villes visées en plus quand expansion vaut 1
CITIES_PER_COLON = 3  # une colonie en cours de plus par tranche de villes
COLON_BASE_SCORE = 0.4
EXPEDITION_TURNS = 5  # tours d'entretien à avoir en caisse pour chercher un site au loin
EXPEDITION_FACTOR = 0.8  # intérêt d'une expédition, relativement à un colon dont le site est connu
MAX_WEALTH_CITIES = 10
GOLD_PER_EXTRA_CITY = 100  # un trésor inemployé finance des villes au-delà du nombre visé
MAX_CITIES = 30  # nombre de villes au-delà duquel on ne fonde plus, même pour un nouveau front
BRIDGEHEAD_BONUS = 4.0  # attrait d'un site ouvrant un nouveau front, faute de cible à terre
FOUND_RADIUS = 3  # rayon évalué autour d'un site : celui du futur territoire
UNKNOWN_YIELD = 0.5  # rendement supposé d'une tuile non découverte

# Recrutement
SCOUT_MIN_INCOME = 3  # revenus à partir desquels l'entretien d'un éclaireur est supportable
SCOUT_SCORE = 2.0  # le premier éclaireur passe avant colons et tuiles
FULL_STACK_GOLD = 300  # trésor au-delà duquel le prix d'achat ne compte plus
RECRUITABLE = (UnitType.SOLDIER, UnitType.ARCHER, UnitType.CAVALRY, UnitType.ARTILLERY)
MELEE_SHARE = 0.35  # part de l'armée au contact, pour encaisser et prendre les villes
ARTILLERY_SHARE = 0.25


class EconomyMixin:
    """Décisions économiques d'AdvancedAI, à combiner avec BasicAI."""

    # ---------- Finances ----------

    def gold(self) -> float:
        return self.state.player_resources[self.kingdom_id]["gold"]

    def gold_income(self) -> float:
        """Revenus bruts en or, avant entretien."""
        return sum(c.production.get("gold", 0) for c in self.get_own_cities(self.state))

    def upkeep(self) -> float:
        """Entretien total des unités et des bâtiments."""
        units = sum(u.upkeep_cost for u in self.get_own_units(self.state))
        cities = self.get_own_cities(self.state)
        return units + sum(c.get_constructions_upkeep(self.state.map) for c in cities)

    def can_sustain(self, extra_upkeep: int) -> bool:
        """Vérifie que les revenus, ou à défaut la caisse, couvrent un entretien supplémentaire."""
        deficit = self.upkeep() + extra_upkeep - self.gold_income()
        return deficit <= 0 or self.gold() >= deficit * TREASURY_RESERVE_TURNS

    # ---------- Constructions ----------

    def manage_constructions(self) -> None:
        """Aménage le territoire, des tuiles les plus rentables aux moins utiles."""
        self._build_forts()
        self._build_universities()
        tiles = [t for t in self._territory() if self._is_vacant(t)]
        tiles.sort(key=lambda t: (-self.tile_yield(t), t.id))
        built = 0
        for tile in tiles:
            if built >= MAX_BUILDS:
                return
            name = self.choose_construction(tile)
            if name and self.engine.build_construction(tile, name, self.kingdom_id):
                built += 1

    def choose_construction(self, tile) -> Optional[str]:
        """Bâtiment le plus utile sur une tuile, selon les stocks du royaume."""
        if tile.is_water() or not self._is_vacant(tile):
            return None
        kind = tile.resource.name.rstrip("123")
        if kind == "GOLD" or tile.biome == Biome.MOUNTAIN:
            return "Mine"
        if tile.biome == Biome.FOREST and self._is_scarce("wood"):
            return "Scierie"
        if kind in ("STONE", "IRON") and (self._is_scarce("stone") or tile.biome == Biome.DESERT):
            return "Mine"
        return "Ferme" if tile.biome in (Biome.PLAIN, Biome.FOREST) else None

    def tile_yield(self, tile) -> float:
        """Or par tour, direct ou par les impôts, que rapporte une tuile une fois aménagée."""
        if tile.id not in self._yields:
            self._yields[tile.id] = self._estimate_yield(tile)
        return self._yields[tile.id]

    def _estimate_yield(self, tile) -> float:
        if tile.is_water():
            return 0.0
        kind, level = tile.resource.name.rstrip("123"), resource_level(tile)
        if kind == "GOLD":
            return 2.0 * level
        food = level if kind == "FOOD" else 0
        if tile.biome in (Biome.PLAIN, Biome.FOREST):
            food += max(1, food) + kingdom_effect(self.state, self.kingdom_id, "farm_food_bonus")
        value = GOLD_PER_FOOD * food
        if kind in ("WOOD", "STONE", "IRON"):
            scarce = kind != "IRON" and self._is_scarce(kind.lower())
            value += level * (SCARCE_VALUE if scarce else MATERIAL_VALUE)
        return value

    def _is_scarce(self, resource: str) -> bool:
        """Matériau dont le manque freine les constructions."""
        income = sum(c.production.get(resource, 0) for c in self.get_own_cities(self.state))
        capacity = self.state.player_resources[self.kingdom_id].capacity(resource)
        return self._stock(resource) < COMFORT_FILL * capacity and income < COMFORT_INCOME

    def _build_forts(self) -> None:
        """Fortifie le centre des villes menacées ou frontalières, là où se tient la garnison."""
        for city in self.get_own_cities(self.state):
            tile = self.state.map.tiles[city.center_tile_id]
            if self._is_vacant(tile) and (self.threats_to(city) or self._is_frontier(city)):
                self.engine.build_construction(tile, "Fort", self.kingdom_id)

    def _build_universities(self) -> None:
        """Bâtit une Université sur la tuile la moins utile, dans la limite du budget de science."""
        if choose_technology(self.state.get_kingdom(self.kingdom_id), self.phase, self.params) is None:
            return
        built = sum(c.name == "Université" for t in self._territory() for c in t.constructions)
        budget = SCIENCE_SHARE[self.phase] * self.gold_income()
        if (built + 1) * University.UPKEEP > budget or not self.can_sustain(University.UPKEEP):
            return
        sites = [t for t in self._territory() if self._is_vacant(t) and t.biome != Biome.MOUNTAIN]
        if sites:
            site = min(sites, key=lambda t: (self.tile_yield(t), t.id))
            self.engine.build_construction(site, "Université", self.kingdom_id)

    def _territory(self) -> list:
        """Tuiles terrestres des villes du royaume."""
        return self._until_observation("territory", self._find_territory)

    def _find_territory(self) -> list:
        tiles = self.state.map.tiles
        cities = self.get_own_cities(self.state)
        return [tiles[t] for c in cities for t in sorted(c.tile_ids) if not tiles[t].is_water()]

    @staticmethod
    def _is_vacant(tile) -> bool:
        """Tuile sans bâtiment (ni une route ni un port n'en sont un)."""
        return tile.building is None

    # ---------- Achats ----------

    def manage_purchases(self) -> None:
        """Réalise les achats par intérêt décroissant, en épargnant pour le meilleur."""
        for _ in range(MAX_PURCHASES):
            options = self.purchase_options()
            if not options:
                return
            best = max(options, key=lambda option: option.score)
            if not self.engine.can_afford(self.kingdom_id, best.cost):
                best = self._speed_up(best)
            if best is None or not best.buy():
                return
            self.observe()

    def _speed_up(self, goal: PurchaseOption) -> Optional[PurchaseOption]:
        """Tuile dont l'achat fait atteindre plus tôt un objectif trop cher, s'il y en a une."""
        tile = self.tile_option()
        if tile is None or math.isinf(goal.score) or not self.engine.can_afford(self.kingdom_id, tile.cost):
            return None
        income = max(MIN_SAVINGS, self.gold_income() - self.upkeep())
        missing = goal.cost["gold"] - self.gold()
        gain = self._best_yield * YIELD_CONFIDENCE
        faster = (missing + tile.cost["gold"]) / (income + gain) < missing / income
        return tile if faster else None

    def tile_option(self) -> Optional[PurchaseOption]:
        """Annexion de la tuile découverte la plus rentable à la portée d'une ville."""
        tiles = self.state.map.tiles
        owned = {t for city in self.state.cities for t in city.tile_ids if t in self.known}
        best, best_yield = None, 0.0
        radius = extension_radius(self.state, self.kingdom_id)
        for city in self.get_own_cities(self.state):
            for tile_id, distance in self._near(city.center_tile_id).items():
                if distance > radius or tile_id in owned or tile_id not in self.known:
                    continue
                value = self.tile_yield(tiles[tile_id])
                if value > best_yield and tiles[tile_id].neighbors & city.tile_ids:
                    best, best_yield = (tile_id, city), value
        if best is None:
            return None
        self._best_yield = best_yield
        # Le prix d'une bonne tuile est vite remboursé : elle passe avant les colons
        score = best_yield / GOOD_TILE_YIELD * (1.5 if best_yield >= GOOD_TILE_YIELD else 1.0)
        return PurchaseOption(
            score, gc.TILE_BUY_COST, lambda: self.engine.buy_tile(*best, self.kingdom_id)
        )

    def army_option(self) -> Optional[PurchaseOption]:
        """Recrutement ; sans site de ville connu, un premier éclaireur passe avant le reste."""
        army = self.own_military()
        # Une unité blessée ne compte que pour ce qu'il en reste
        missing = 1 - sum(u.RANKS * u.hp / u.BASE_HP for u in army) / max(1, self.army_target())
        if missing <= 0 or headcount(army) >= MAX_ARMY:
            return None
        unit_type = self.choose_unit_type()
        tile_id = self.muster_tile()
        if tile_id is None or not self.can_sustain(UNIT_CLASS_MAP[unit_type].UPKEEP_COST):
            return None
        score = missing * max(self.params["aggression"], self.params["defense"])
        if not army and self._next_site() is None and self.gold_income() >= SCOUT_MIN_INCOME:
            score = SCOUT_SCORE
        return PurchaseOption(
            score, self.engine.unit_cost(unit_type), lambda: self._buy_unit(unit_type, tile_id)
        )

    def army_target(self) -> int:
        """Taille d'armée visée : de quoi garder les villes, puis une part des revenus."""
        cities = self.get_own_cities(self.state)
        exposed = sum(self._is_frontier(c) for c in cities)
        minimum = 1 + max(exposed, math.ceil(self.params["defense"] * len(cities)))
        weight = 0.5 + max(self.params["aggression"], self.params["defense"])
        share = ARMY_SHARE[self.phase] if self.objective is not None else IDLE_ARMY_SHARE
        return max(minimum, round(share * weight * self.gold_income()))

    def choose_unit_type(self) -> UnitType:
        """Recrue la plus rentable contre les ennemis vus, en gardant une armée équilibrée."""
        army = self.own_military()
        counts = {t: sum(u.unit_type == t for u in army) for t in RECRUITABLE}
        counts[UnitType.SOLDIER] += headcount(u for u in army if u.unit_type is UnitType.PHALANX)
        if counts[UnitType.SOLDIER] < 1 + MELEE_SHARE * headcount(army) and self.engine.can_afford(
            self.kingdom_id, self.engine.unit_cost(UnitType.SOLDIER)
        ):
            return UnitType.SOLDIER

        enemies = [u for u in self.visible_enemies() if is_military(u)]
        # Un trésor plein rend le prix d'achat négligeable devant l'entretien
        price_weight = max(0.0, 1 - self.gold() / FULL_STACK_GOLD)

        def value(unit_type):
            cls = UNIT_CLASS_MAP[unit_type]
            cost = price_weight * cls.BASE_COST + WORTH_UPKEEP_TURNS * cls.UPKEEP_COST
            return self._firepower(unit_type, enemies) * cls.ATTACK_RANGE / cost

        options = [
            t
            for t in RECRUITABLE
            if self.engine.can_afford(self.kingdom_id, self.engine.unit_cost(t))
            and (t != UnitType.ARTILLERY or counts[t] < ARTILLERY_SHARE * len(army))
        ]
        return max(options, key=value, default=UnitType.SOLDIER)

    @staticmethod
    def _firepower(unit_type: UnitType, enemies: list) -> float:
        """Dégâts moyens d'un type d'unité contre des ennemis, des soldats par défaut."""
        attack = UNIT_CLASS_MAP[unit_type].BASE_ATTACK
        versus = Combat.EFFECTIVENESS.get(unit_type, {})
        opponents = [(e.unit_type, e.BASE_DEFENSE) for e in enemies] or [
            (UnitType.SOLDIER, UNIT_CLASS_MAP[UnitType.SOLDIER].BASE_DEFENSE)
        ]
        floor = attack * Combat.MIN_DAMAGE_RATIO
        hits = [max(floor, attack - defense) * versus.get(kind, 1.0) for kind, defense in opponents]
        return sum(hits) / len(hits)

    def muster_tile(self) -> Optional[int]:
        """Où recruter : une ville sans garnison, puis au plus près de la menace ou du front."""
        cities = self.get_own_cities(self.state)
        exposed = sorted(cities, key=lambda c: (not self.threats_to(c), not self._is_frontier(c), c.id))
        for city in exposed:
            if self._is_free(city.center_tile_id):
                return city.center_tile_id
        free = self._free_territory()
        threats = [u.tile_id for c in cities for u in self.threats_to(c)]
        goal = threats or self._approach
        field = self._field(goal, UnitType.SOLDIER) if goal else {}
        return min(free, key=lambda t: (field.get(t, math.inf), t), default=None)

    # ---------- Expansion ----------

    def city_target(self) -> int:
        cities = len(self.get_own_cities(self.state))
        if self._needs_bridgehead() and cities < MAX_CITIES:
            return cities + 1 + self._has_colon()
        wealth = min(MAX_WEALTH_CITIES, int(self.gold() // GOLD_PER_EXTRA_CITY))
        return BASE_CITIES + round(EXTRA_CITIES * self.params["expansion"]) + wealth

    def _needs_bridgehead(self) -> bool:
        """Royaume développé qui n'a plus rien à conquérir sur ses propres terres."""
        return self.phase == Phase.LATE and self.objective is None

    def _has_colon(self) -> bool:
        return any(u.unit_type == UnitType.COLON for u in self.get_own_units(self.state))

    def colon_option(self) -> Optional[PurchaseOption]:
        """Colon pour la prochaine ville, ou en expédition si plus aucun site n'est connu."""
        cities = self.get_own_cities(self.state)
        colons = [u for u in self.get_own_units(self.state) if u.unit_type == UnitType.COLON]
        if len(cities) + len(colons) >= self.city_target():
            return None
        if len(colons) >= 1 + len(cities) // CITIES_PER_COLON:
            return None
        starts = self._colon_starts()
        if not starts:
            return None
        site = self._next_site()
        score = COLON_BASE_SCORE + self.params["expansion"]
        cls = UNIT_CLASS_MAP[UnitType.COLON]
        shortfall = max(0, cls.UPKEEP_COST + self.upkeep() - self.gold_income())
        if site is None:
            if colons or self.phase == Phase.EARLY:
                return None
            cost = {"gold": cls.BASE_COST + EXPEDITION_TURNS * cls.UPKEEP_COST}
            start = min(starts, key=lambda t: (len(self._near(t)), t))  # au plus près de la mer
            return PurchaseOption(EXPEDITION_FACTOR * score, cost, lambda: self._buy_colon(start, None))
        distances = self._field([site], UnitType.COLON)
        start = min(starts, key=lambda t: (distances.get(t, math.inf), t))
        cost = {"gold": cls.BASE_COST + COLON_TRAVEL_RESERVE * shortfall}
        return PurchaseOption(score, cost, lambda: self._buy_colon(start, site))

    def _buy_colon(self, start: int, site: Optional[int]) -> bool:
        unit = recruit(self.engine, self.kingdom_id, UnitType.COLON, start)
        if unit is not None and site is not None:
            self._claimed_sites[unit.id] = site
            self._site_known = False
        return unit is not None

    def _colon_starts(self) -> List[int]:
        """Tuiles où un colon peut être recruté."""
        return self._until_observation("starts", self._free_territory)

    def _free_territory(self) -> List[int]:
        return [t.id for t in self._territory() if self._is_free(t.id)]

    def _next_site(self) -> Optional[int]:
        """Meilleur site pour un colon recruté ce tour-ci."""
        if not self._site_known:
            self._site = self.best_city_site(self._colon_starts())
            self._site_known = True
        return self._site

    def site_wealth(self, tile_id: int) -> float:
        """Rendement du futur territoire ; un site ouvrant un front vaut plus, faute de cible."""
        if tile_id not in self._wealth:
            tiles = self.state.map.tiles
            total = sum(
                (self.tile_yield(tiles[t]) if t in self.known else UNKNOWN_YIELD) / (1 + distance)
                for t, distance in self._near(tile_id).items()
                if distance <= FOUND_RADIUS
            )
            if self._needs_bridgehead() and self._opens_front(tile_id):
                total *= BRIDGEHEAD_BONUS
            self._wealth[tile_id] = total
        return self._wealth[tile_id]

    def _opens_front(self, tile_id: int) -> bool:
        """Site relié par la terre à une ville étrangère."""
        centers = self.enemy_city_centers()
        return bool(centers) and tile_id in self._field(centers, UnitType.SOLDIER)

    def _city_spacing_centers(self):
        """Mesure aussi la distance terrestre aux sites réservés aux autres colons."""
        centers = super()._city_spacing_centers()
        centers.extend(site for unit_id, site in self._claimed_sites.items()
                       if unit_id != self._playing_colon)
        return centers

    def play_colon(self, unit) -> None:
        """Mène le colon au site qui lui est promis, tant que celui-ci reste valable."""
        self._playing_colon = unit.id
        site = self._claimed_sites.get(unit.id)
        if site is None or site in self._tiles_near_cities():
            site = self.best_city_site([unit.tile_id])
        if site is None:
            self._claimed_sites.pop(unit.id, None)
            super().play_colon(unit)
        else:
            self._claimed_sites[unit.id] = site
            if unit.tile_id != site:
                self.step_towards(unit, [site])
            if unit.tile_id == site:
                self.found_city(unit)
                self._claimed_sites.pop(unit.id, None)
        self._playing_colon = None
