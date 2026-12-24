"""
IA de royaume dont les décisions sont prises par un réseau de neurones.

Le code écrit à la main énumère les actions possibles et les décrit (ce module) ; le réseau les
note et choisit (network.py) :

    - diplomatie : pour chaque royaume connu, rien, guerre, paix, alliance, commerce ou don ;
    - recherche : la technologie suivante ;
    - dépenses : recrue (quel type), colon, tuile, bâtiment, ou s'arrêter pour épargner ;
    - colons : l'emplacement de ville visé ;
    - unités : attendre, frapper (quelle cible), ou marcher vers une ville ennemie, une ville à
      garder, un ennemi, l'inconnu, une ruine, un abri ou le front.

Restent écrits à la main : la liste des actions proposées (quelques meilleurs candidats par
sorte, choisis avec les outils de l'IA par utilité), les trajets, la case d'où frapper une cible,
la ville qui lève les recrues, les réponses aux offres diplomatiques, les achats de cartes et de
matériaux, les routes, ports et entrepôts, l'apaisement des révoltes, les phalanges et la marine.

Le réseau ne lit que ce que la vue du royaume (WorldView) connaît : rien de caché.
"""

import math
import random
from typing import Callable, Dict, List, NamedTuple, Optional

import numpy as np

from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.ai.diplomat import Diplomat
from core.ai.local_economy import recruit
from core.ai.navy import play_navy
from core.ai.neural import features
from core.ai.neural.network import Network, default_network
from core.ai.unrest import calm_revolt
from core.ai.utility.economy import FIRST_SITE_SEARCH, SITE_SEARCH, Economy
from core.ai.utility.foresight import UNKNOWN_YIELD, city_outlook, tile_yield
from core.ai.utility.military import Military, _strength
from core.ai.utility.strikes import exposure, ghost
from core.ai.utility.weights import resolve
from core.ai.utility.world_view import WorldView
from core.map_size import MapSize
from core.memory import known_state
from core.placement import hop_distances
from core.relations import Proposal, Status, are_allied, are_hostile, friends_of
from core.systems import diplomacy as rules
from core.systems.combat import Combat
from core.systems.diplomacy import ALLIANCE, PEACE, TRADE
from core.systems.healing import healing_places
from core.systems.movement import Movement
from core.systems.research import Research
from world.biome import Biome
from world.technology import TECH_TREE
from world.unit import UNIT_CLASS_MAP, UnitType

RECRUITS = {
    "soldier": UnitType.SOLDIER, "archer": UnitType.ARCHER,
    "cavalry": UnitType.CAVALRY, "artillery": UnitType.ARTILLERY,
}
BUILDINGS = {"farm": "Ferme", "sawmill": "Scierie", "mine": "Mine", "university": "Université"}

# Bornes du temps de calcul : combien de candidats sont proposés au réseau
MAX_SPENDING = 20  # dépenses par tour
MAX_COLONS = 4
ANNEX_CHOICES = 2
SITE_CHOICES = 5
ENEMY_CITIES = 6  # villes ennemies retenues, les plus proches de chez soi
CITIES_PER_UNIT = 3
ENEMY_UNITS = 8
UNITS_PER_UNIT = 2
GUARD_CITIES = 6
STRIKE_CHOICES = 4
ENGAGE_RADIUS = 9
DEFENSE_RADIUS = 4


def _same_pace() -> dict:
    """Pour chaque type d'unité, le premier qui paie les mêmes coûts de déplacement et, comme
    lui, subit ou non les forts."""
    first, result = {}, {}
    for unit_type in UnitType:
        key = (
            tuple(Movement.get_movement_cost(biome, unit_type) for biome in Biome),
            UNIT_CLASS_MAP[unit_type].BASE_ATTACK > 0,
        )
        result[unit_type] = first.setdefault(key, unit_type)
    return result


SAME_PACE = _same_pace()


class Choice(NamedTuple):
    """Action proposée au réseau."""

    tag: str  # sorte d'action (voir features.py)
    x: np.ndarray  # entrée du réseau
    run: Callable[[], bool]  # réalise l'action ; False si le moteur la refuse
    dest: Optional[int] = None  # tuile d'arrivée d'une unité, ou emplacement d'un colon
    target: object = None  # royaume, technologie, tuile frappée ou bâtiment visé


class Goal(NamedTuple):
    """Destination commune à plusieurs unités pendant un tour."""

    kind: str
    tile_id: Optional[int]  # None : plusieurs tuiles (l'inconnu, les ruines, les abris)
    sources: tuple


class NeuralAI(BaseAI):
    """IA de royaume pilotée par un réseau de neurones.

    Args:
        model: réseau à employer ; par défaut les poids entraînés du dépôt.
    """

    def __init__(self, kingdom_id: int, params: dict, rng: Optional[random.Random] = None,
                 model: Optional[Network] = None):
        super().__init__(kingdom_id, dict(params or {}))
        self.rng = rng or random.Random()
        self.model = model or default_network()
        if self.model is None:
            raise ValueError("aucun poids de réseau utilisable")
        # Les outils d'économie et d'armée de l'IA par utilité servent à décrire les actions
        self.weights = resolve({})
        self.view = WorldView(kingdom_id)
        self.economy = Economy(self.view, self.weights)
        self.military = Military(self.view, self.economy, self.weights)
        self.diplomat = Diplomat(kingdom_id, self.weights["belligerence"])
        self.colon_targets: Dict[int, int] = {}  # id du colon -> emplacement visé

    # ---------- Tour ----------

    def play_turn(self, state, engine) -> None:
        self.observe(state, engine)
        self.play_diplomacy()
        self.play_research()
        calm_revolt(state, engine, self.kingdom_id)
        self.military.assess()
        self.play_spending()
        self.economy.plan_trade()
        self.play_colons()
        self.play_army()
        play_navy(engine, self.kingdom_id, self.view.known, self.economy.income - self.economy.upkeep())

    def observe(self, state, engine) -> None:
        """Met à jour les connaissances du royaume ; à appeler au début du tour."""
        self.view.begin_turn(state, engine)
        self.economy.begin_turn()
        self.watch_rivals()

    def watch_rivals(self) -> None:
        """Note ce que le royaume voit des autres, pour juger les rapports de force."""
        view = self.view
        homes = [c.center_tile_id for c in view.cities]
        cities = {center: memory.owner for center, memory in view.foreign_cities.items()}
        self.diplomat.observe(
            view.state, view.engine, view.foreigners.values(), cities, view.field(homes) if homes else {}
        )

    def choose(self, family: str, choices: List[Choice]) -> Choice:
        """La décision : l'action que le réseau note le plus haut."""
        if len(choices) == 1:
            return choices[0]
        return choices[self.model.best(family, np.stack([c.x for c in choices]))]

    # ---------- Situation ----------

    def situation(self) -> np.ndarray:
        """Vecteur de la situation du royaume, d'après ce qu'il voit et se rappelle."""
        view, state, me = self.view, self.view.state, self.kingdom_id
        kingdom = state.get_kingdom(me)
        stock = state.player_resources[me]
        goal = MapSize.of(state.map).wealth_goal
        income, upkeep = self.economy.income, self.economy.upkeep()
        army = view.army()
        cities = len(view.cities)
        rivals = [k for k in rules.known_kingdoms(state, me) if not rules.is_city_state(state, k)]
        wars = [k for k in rules.known_kingdoms(state, me) if are_hostile(state, me, k)]
        ratio = min((self.diplomat.ratio(state, k) for k in wars), default=1.0)
        fills = {
            name: stock[name] / max(1, stock.capacity(name)) for name in ("wood", "stone", "iron", "food")
        }
        return features.global_vector({
            "turn": state.turn / 150,
            "large_map": float(MapSize.of(state.map) is MapSize.LARGE),
            "cities": cities / 10,
            "population": sum(c.population for c in view.cities) / 50,
            "gold": min(3.0, stock["gold"] / 300),
            "gold_goal": stock["gold"] / goal,
            "income": income / 80,
            "net_income": (income - upkeep) / 40,
            **fills,
            "shortage": sum(self.economy.shortage.values()) / 3,
            "researched": len(kingdom.researched) / len(TECH_TREE),
            "army": len(army) / 30,
            "army_per_city": min(3.0, len(army) / max(1, cities)) / 2,
            "colons": len(view.colons()) / 3,
            "explored": len(view.known) / max(1, len(view.tiles)),
            "rivals": len(rivals) / 3,
            "wars": len(wars) / 2,
            "threatened": len(getattr(self.military, "threatened", ())) / max(1, cities),
            "enemy_cities": len(view.foreign_cities) / 10,
            "undefended_cities": sum(not m.defended for m in view.targets().values()) / 3,
            "enemies": len(view.enemies) / 10,
            "war_ratio": max(-2.0, min(2.0, math.log2(ratio))) / 2,
            "rival_near_victory": float(any(rules.near_victory(state, k) for k in rivals)),
        })

    # ---------- Diplomatie ----------

    def diplo_choices(self, other: int, situation: np.ndarray) -> List[Choice]:
        """Ce que le royaume peut proposer ou faire envers `other` ce tour-ci."""
        view, state, me = self.view, self.view.state, self.kingdom_id
        engine, diplomat = view.engine, self.diplomat
        relation = state.diplomacy.relation(me, other)
        distance = diplomat.distance(other)
        base = {
            "ratio": max(-2.0, min(2.0, math.log2(diplomat.ratio(state, other)))) / 2,
            "distance": min(2.0, distance / 30),
            "city_state": float(rules.is_city_state(state, other)),
            "at_war": float(are_hostile(state, me, other)),
            "allied": float(relation.status is Status.ALLIANCE),
            "near_victory": float(rules.near_victory(state, other) is not None),
            "their_cities": sum(m.owner == other for m in view.foreign_cities.values()) / 8,
            "rich": min(3.0, state.player_resources[me]["gold"] / 300),
        }

        def choice(kind, run):
            x = features.encode("diplo", situation, {**base, kind: 1.0})
            return Choice(kind, x, run, target=other)

        choices = [choice("nothing", lambda: True)]
        if rules.war_error(state, me, other) is None:
            choices.append(choice("war", lambda: bool(engine.diplomacy.declare_war(me, other))))
        for kind, offer in (("peace", PEACE), ("alliance", ALLIANCE), ("trade", TRADE)):
            if rules.proposal_error(state, Proposal(offer, me, other)) is None:
                choices.append(choice(kind, lambda offer=offer: diplomat._offer(offer, other)))
        if rules.is_city_state(state, other) and rules.gift_error(state, me, other) is None:
            choices.append(choice("gift", lambda: bool(engine.diplomacy.give(me, other))))
        return choices

    def play_diplomacy(self) -> None:
        view, state, me = self.view, self.view.state, self.kingdom_id
        friends = friends_of(state, me)
        declared = False
        for other in sorted(rules.known_kingdoms(state, me)):
            choices = self.diplo_choices(other, self.situation())
            if declared:
                choices = [c for c in choices if c.tag != "war"]  # une guerre ouverte par tour
            picked = self.choose("diplo", choices)
            picked.run()
            declared |= picked.tag == "war"
        wars = [k for k in rules.known_kingdoms(state, me) if are_hostile(state, me, k)]
        # Les réponses aux offres refusent de traiter avec la proie du moment
        self.diplomat.focus = min(wars, key=lambda k: (self.diplomat.distance(k), k), default=None)
        self.diplomat._buy_map()
        self.diplomat._buy_vision()
        self.diplomat._buy_materials()
        self.diplomat._sell_surplus()
        if friends_of(state, me) != friends:
            view.forget_relations()

    # ---------- Recherche ----------

    def research_choices(self, situation: np.ndarray) -> List[Choice]:
        view, me = self.view, self.kingdom_id
        kingdom = view.state.get_kingdom(me)
        science = max(1.0, Research.science_per_turn(view.state, me))
        choices = []
        for tech_id in sorted(TECH_TREE):
            tech = TECH_TREE[tech_id]
            if tech_id in kingdom.researched or not Research.can_research(kingdom, tech_id):
                continue
            values = {key: min(2.0, float(amount)) for key, amount in tech.effects.items()}
            values.update({
                "cost": tech.cost / 500,
                "turns": min(3.0, tech.cost / science / 20),
                "unlocks": sum(tech_id in t.prerequisites for t in TECH_TREE.values()) / 3,
                {"Militaire": "military", "Économie": "economy"}.get(tech.branch, "exploration"): 1.0,
            })
            choices.append(Choice(
                tech_id, features.encode("research", situation, values),
                lambda tech_id=tech_id: view.engine.start_research(me, tech_id), target=tech_id,
            ))
        return choices

    def play_research(self) -> None:
        kingdom = self.view.state.get_kingdom(self.kingdom_id)
        if kingdom is None or kingdom.current_research or not self.view.cities:
            return
        choices = self.research_choices(self.situation())
        if choices:
            self.choose("research", choices).run()

    # ---------- Dépenses ----------

    def spend_choices(self, situation: np.ndarray, banned: frozenset = frozenset()) -> List[Choice]:
        """Dépenses possibles, « s'arrêter » en premier.

        Args:
            banned: sortes (et cibles) que le moteur a déjà refusées ce tour-ci.
        """
        view, economy, military = self.view, self.economy, self.military
        state, engine, me = view.state, view.engine, self.kingdom_id
        gold = max(1.0, economy.gold)
        choices = []

        def add(kind, run, target=None, **values):
            if (kind, target) in banned:
                return
            price = values.get("price", 0.0)
            values.update({kind: 1.0, "price": price / 100, "price_share": min(2.0, price / gold)})
            choices.append(Choice(kind, features.encode("spend", situation, values), run, target=target))

        army = view.army()
        muster = military._muster_tile() if view.cities else None
        room = len(army) < military.army_cap()
        if muster is not None and room and economy.upkeep() + 1 <= economy.income + economy.gold / 20:
            for kind, unit_type in RECRUITS.items():
                cost = engine.unit_cost(unit_type)
                # L'or d'abord : chercher un réseau qui ait les matériaux coûte bien plus cher
                if cost["gold"] <= economy.gold and engine.can_afford(me, cost):
                    add(kind, lambda t=unit_type: self._enlist(t, muster), price=cost["gold"],
                        owned=sum(u.unit_type == unit_type for u in army) / 10,
                        threatened=float(muster in military.threatened))
        colon_cost = engine.unit_cost(UnitType.COLON)
        saving_for = {}  # ce qu'« épargner » attend : un colon qui a où aller, mais pas encore son prix
        origins = view.free_territory() if len(view.colons()) < MAX_COLONS else []
        site = economy.best_site(origins) if origins else None
        if site is not None:
            where = {"owned": len(view.colons()) / 3, "distance": site.distance / 10,
                     "site_value": site.value / 20}
            if colon_cost["gold"] <= economy.gold and engine.can_afford(me, colon_cost):
                add("colon", lambda: self._new_colon(site.tile_id, origins),
                    price=colon_cost["gold"], **where)
            else:
                saving_for = {**where, "value": min(1.0, economy.gold / colon_cost["gold"])}

        price = gc.TILE_BUY_COST["gold"]
        if economy.gold >= price:
            offers = [
                (economy.tile_value(view.tiles[t], economy.food_need(city)), -t, city)
                for city in view.cities for t in economy.annexable(city)
            ]
            taken = 0
            for value, tile_id, city in sorted(offers, key=lambda o: (o[0], o[1]), reverse=True):
                if value <= 0.1 or taken == ANNEX_CHOICES:
                    break
                taken += 1
                add("annex", lambda t=-tile_id, c=city: economy._annex(t, c), target=-tile_id,
                    price=price, value=value / 4)

        if view.cities:
            options, spare, universities = economy.building_options(view.cities)
            if spare:
                value, tile_id = min(spare)
                options.append((0.5, tile_id, "Université"))
            for kind, name in BUILDINGS.items():
                best = max(((v, -t) for v, t, n in options if n == name), default=None)
                if best is not None:
                    add(kind, lambda t=-best[1], n=name: self._build(t, n), target=-best[1],
                        value=best[0] / 4, owned=universities / 5 if kind == "university" else 0.0)
            exposed = military.threatened.union(view.hops(view.targets(), int(self.weights["fort_radius"])))
            for city in view.cities:
                tile = view.tiles[city.center_tile_id]
                if tile.id in exposed and tile.units and tile.building is None:
                    add("fort", lambda t=tile.id: self._build(t, "Fort"), target=tile.id,
                        threatened=float(tile.id in military.threatened))
                    break
        stop = {"stop": 1.0, **saving_for}
        return [Choice("stop", features.encode("spend", situation, stop), lambda: True), *choices]

    def _enlist(self, unit_type: UnitType, tile_id: int) -> bool:
        bought = recruit(self.view.engine, self.kingdom_id, unit_type, tile_id) is not None
        self.view.refresh()
        return bought

    def _new_colon(self, site: int, origins: list) -> bool:
        view = self.view
        field = view.hops([site], 2 * SITE_SEARCH, lambda t: t in view.known and t not in view.enemies)
        start = min((t for t in origins if t in field), key=lambda t: (field[t], t), default=None)
        bought = start is not None and recruit(view.engine, self.kingdom_id, UnitType.COLON, start)
        view.refresh()
        return bool(bought)

    def _build(self, tile_id: int, name: str) -> bool:
        view = self.view
        built = view.engine.build_construction(view.tiles[tile_id], name, self.kingdom_id)
        return bool(built)

    def play_spending(self) -> None:
        banned = set()
        for _ in range(MAX_SPENDING):
            picked = self.choose("spend", self.spend_choices(self.situation(), frozenset(banned)))
            if picked.tag == "stop":
                return
            if not picked.run():
                banned.add((picked.tag, picked.target))

    # ---------- Colons ----------

    def site_choices(self, colon, situation: np.ndarray) -> List[Choice]:
        """Les meilleurs emplacements accessibles à un colon, dans l'ordre d'un premier tri."""
        view, economy = self.view, self.economy
        first = not view.cities
        reserved = dict(economy.colon_sites)
        economy.colon_sites = {u: s for u, s in self.colon_targets.items() if u != colon.id}
        sites = economy._candidate_sites([colon.tile_id], FIRST_SITE_SEARCH if first else SITE_SEARCH)
        economy.colon_sites = reserved
        ranked = sorted(
            sites, key=lambda t: (-economy._site_value(t) / (1 + 0.25 * sites[t]), t)
        )[:SITE_CHOICES]
        outlooks = {}
        if first:
            stock = view.state.player_resources[self.kingdom_id]
            for t in ranked:
                around = [
                    tile_yield(view.tiles[n]) if n in view.known else UNKNOWN_YIELD
                    for n in sorted(view.near(t, 2)) if n != t
                ]
                outlooks[t] = city_outlook(tile_yield(view.tiles[t]), around, 25, stock)
        best_outlook = max(outlooks.values(), default=0) or 1
        # Un parcours depuis toutes les villes à la fois, bien moins cher qu'un par emplacement
        map_ = view.state.map
        from_home = hop_distances(map_, [c.center_tile_id for c in view.cities])
        from_foreign = hop_distances(map_, view.foreign_cities)
        choices = []
        for rank, t in enumerate(ranked):
            home = from_home.get(t, math.inf) if view.cities else 0
            foreign = from_foreign.get(t, math.inf) if view.foreign_cities else None
            x = features.encode("site", situation, {
                "value": economy._site_value(t) / 20,
                "distance": sites[t] / 10,
                "from_home": min(2.0, home / 200),
                "from_foreign": 1.0 if foreign is None else min(2.0, foreign / 200),
                "first_city": float(first),
                "outlook": outlooks.get(t, 0) / best_outlook,
                "rank": rank / SITE_CHOICES,
                "previous": float(self.colon_targets.get(colon.id) == t),
            })
            choices.append(Choice("site", x, lambda t=t: self._settle(colon, t), dest=t))
        return choices

    def _settle(self, colon, site: int) -> bool:
        """Avance un colon vers son emplacement et fonde la ville s'il y est."""
        view = self.view
        self.colon_targets[colon.id] = site
        if colon.tile_id != site:
            field = view.hops([site], 2 * SITE_SEARCH, lambda t: t in view.known and t not in view.enemies)
            view.step(colon, field)
        if colon.tile_id == site:
            del self.colon_targets[colon.id]
            if view.engine.found_city(colon):
                view.refresh()
            self.economy._occupy(site)
        return True

    def play_colons(self) -> None:
        view = self.view
        colons = view.colons()
        ids = {u.id for u in colons}
        self.colon_targets = {u: s for u, s in self.colon_targets.items() if u in ids}
        self.military._claimed = set()  # zones déjà confiées à un colon envoyé explorer
        for colon in colons:
            choices = self.site_choices(colon, self.situation())
            if choices:
                self.choose("site", choices).run()
            elif not self.military.visit_ruin(colon):
                self.military.explore(colon)

    # ---------- Armée ----------

    def plan_army(self) -> None:
        """Destinations offertes aux unités ce tour-ci."""
        view, state, me = self.view, self.view.state, self.kingdom_id
        homes = [c.center_tile_id for c in view.cities]
        self.assigned: Dict[object, int] = {}
        self._risks: Dict[tuple, float] = {}
        goals = []

        targets = view.targets()
        from_home = view.field(homes) if homes else {}
        nearest = sorted(targets, key=lambda c: (from_home.get(c, math.inf), c))[:ENEMY_CITIES]
        goals += [Goal("city_attack", c, (c,)) for c in nearest]
        self.military.front = nearest[0] if nearest else None

        threatened = self.military.threatened
        guarded = sorted(
            (c for c in view.cities if c.center_tile_id in threatened or not view.tiles[c.center_tile_id].units),
            key=lambda c: (c.center_tile_id not in threatened, -c.population, c.id),
        )
        goals += [Goal("city_guard", c.center_tile_id, (c.center_tile_id,)) for c in guarded[:GUARD_CITIES]]

        foes = sorted(view.enemies, key=lambda t: (from_home.get(t, math.inf), t))[:ENEMY_UNITS]
        goals += [Goal("approach", t, (t,)) for t in foes]

        frontier = tuple(sorted(t for t in view.known if view.tiles[t].neighbors - view.known))
        if frontier:
            goals.append(Goal("frontier", None, frontier))
        ruins = tuple(sorted(view.engine.known_ruins(me, view.known)))
        if ruins:
            goals.append(Goal("ruin", None, ruins))
        self.shelters = frozenset(healing_places(state, me).keys() & view.known)
        if self.shelters:
            goals.append(Goal("shelter", None, tuple(sorted(self.shelters))))
        if homes and nearest:
            to_front = view.field([nearest[0]])
            base = min(homes, key=lambda h: (to_front.get(h, math.inf), h))
            goals.append(Goal("front", base, (base,)))
        self.goals = goals
        self._goal_fields: Dict[tuple, dict] = {}
        self.occupiers = {
            u.tile_id for u in view.enemies.values() if u.tile_id in set(homes)
        }

    def _goal_field(self, goal: Goal, unit_type: UnitType) -> dict:
        """Coût de trajet vers un objectif. Des types qui se déplacent au même prix le partagent."""
        unit_type = SAME_PACE[unit_type]
        key = (goal.kind, goal.tile_id, unit_type)
        if key not in self._goal_fields:
            self._goal_fields[key] = self.view.field(goal.sources, unit_type)
        return self._goal_fields[key]

    def _risk(self, unit, tile_id: int) -> float:
        """Part de ses points de vie qu'une unité perdrait sur cette tuile."""
        key = (unit.id, tile_id)
        if key not in self._risks:
            foes = self.view.armed_enemies()
            self._risks[key] = min(3.0, exposure(self.view.state, ghost(unit, tile_id), foes, self.view.near))
        return self._risks[key]

    def _unit_values(self, unit) -> dict:
        view = self.view
        center = unit.tile_id
        return {
            unit.unit_type.name.lower(): 1.0,
            "hp": unit.hp / unit.BASE_HP,
            "on_center": float(any(c.center_tile_id == center for c in view.cities)),
            "occupying": float(center in view.foreign_cities),
            "in_danger": float(center in self.military.threatened),
        }

    def unit_choices(self, unit, situation: np.ndarray, moving: bool = True) -> List[Choice]:
        """Ce qu'une unité peut faire : « attendre » d'abord, puis frapper, puis marcher.

        Args:
            moving: False après un déplacement : il ne reste qu'à attendre ou frapper d'ici.
        """
        view = self.view
        base = self._unit_values(unit)
        here = unit.tile_id
        mobile = moving and unit.can_move()

        def make(kind, values, run, dest, target=None):
            x = features.encode("unit", situation, {**base, **values, kind: 1.0})
            return Choice(kind, x, run, dest=dest, target=target)

        stay = {
            "stays": 1.0, "exposure": self._risk(unit, here),
            "undefended": float(here in view.foreign_cities),
        }
        choices = [make("hold", stay, lambda: True, here)]
        choices += self._strikes(unit, mobile, make)
        if not mobile:
            return choices

        reach = view.reach(unit)
        ranked: Dict[str, list] = {}
        for goal in self.goals:
            field = self._goal_field(goal, unit.unit_type)
            distance = field.get(here, math.inf)
            if distance < math.inf:
                ranked.setdefault(goal.kind, []).append((distance, goal.tile_id or -1, goal, field))
        limits = {"city_attack": CITIES_PER_UNIT, "city_guard": CITIES_PER_UNIT, "approach": UNITS_PER_UNIT}
        for kind in features.UNIT_KINDS:
            for distance, _, goal, field in sorted(ranked.get(kind, []), key=lambda r: r[:2])[:limits.get(kind, 1)]:
                if distance == 0:
                    continue  # elle y est : c'est « attendre »
                options = [(field[t], t) for t in reach if t in field]
                if not options or min(options)[0] >= distance:
                    continue
                dest = min(options)[1]
                key = (kind, goal.tile_id)
                values = {
                    "turns": min(3.0, view.turns(distance, unit.unit_type) / 5),
                    "reachable": float(field[dest] == 0),
                    "exposure": self._risk(unit, dest),
                    "assigned": self.assigned.get(key, 0) / 5,
                }
                if goal.tile_id is not None:
                    values.update(self._around(goal))
                choices.append(make(
                    kind, values, lambda dest=dest, key=key: self._march(unit, dest, key), dest, key,
                ))
        return choices

    def _around(self, goal: Goal) -> dict:
        """Forces présentes autour d'un objectif, et ce qu'on sait de lui."""
        view = self.view
        zone = view.near(goal.tile_id, DEFENSE_RADIUS)
        memory = view.foreign_cities.get(goal.tile_id)
        return {
            "defenders": _strength(u for u in view.armed_enemies() if u.tile_id in zone) / 5,
            "friends": _strength(u for u in view.army() if u.tile_id in zone) / 5,
            "undefended": float(memory is not None and not memory.defended),
            "target_occupier": float(goal.tile_id in self.occupiers),
        }

    def _strikes(self, unit, mobile: bool, make) -> List[Choice]:
        """Meilleure case de tir pour chaque cible à portée, les plus rentables d'abord."""
        view, state = self.view, self.view.state
        span = unit.ATTACK_RANGE + (unit.max_distance + view.movement_bonus if mobile else 0)
        if not unit.unit_can_attack() or self._combat_zone.get(unit.tile_id, math.inf) > span:
            return []
        positions = {unit.tile_id}
        if mobile:
            positions |= view.reach(unit)
        found = []
        for target_id, enemy in sorted(view.enemies.items()):
            best = None
            for tile_id in sorted(view.near(target_id, unit.ATTACK_RANGE) & positions):
                double = ghost(unit, tile_id)
                preview = Combat.preview_damage(state, double, enemy)
                dealt = min(1.0, preview["damage"] / max(1.0, enemy.hp))
                counter = min(1.0, preview["counter_damage"] / max(1.0, unit.hp))
                key = (dealt - counter, tile_id == unit.tile_id, -tile_id)
                if best is None or key > best[0]:
                    best = key, tile_id, dealt, counter
            if best is not None:
                found.append((best[2] - best[3], -target_id, best, enemy))
        choices = []
        for _, minus_target, (_, tile_id, dealt, counter), enemy in sorted(
                found, key=lambda f: f[:2], reverse=True)[:STRIKE_CHOICES]:
            target_id = -minus_target
            values = {
                "dealt": dealt, "kill": float(dealt >= 1.0), "counter": counter,
                "target_armed": float(enemy.BASE_ATTACK > 0),
                "target_occupier": float(target_id in self.occupiers),
                "exposure": self._risk(unit, tile_id), "stays": float(tile_id == unit.tile_id),
            }
            choices.append(make(
                "strike", values,
                lambda tile_id=tile_id, target_id=target_id: self._strike(unit, tile_id, target_id),
                tile_id, target_id,
            ))
        return choices

    def _strike(self, unit, tile_id: int, target_id: int) -> bool:
        view = self.view
        if tile_id != unit.tile_id and not view.move(unit, tile_id):
            return False
        success = view.engine.attack_unit(unit, target_id)["success"]
        view.refresh()
        self._risks.clear()
        return success

    def _march(self, unit, dest: int, key) -> bool:
        view = self.view
        self.assigned[key] = self.assigned.get(key, 0) + 1
        moved = view.move(unit, dest)
        if unit in view.state.units and unit.unit_can_attack():
            self.choose("unit", self.unit_choices(unit, self.situation(), moving=False)).run()
        return moved

    def play_army(self) -> None:
        view = self.view
        self.plan_army()
        self._combat_zone = view.hops(view.enemies, ENGAGE_RADIUS)
        army = sorted(view.army(), key=lambda u: (self._combat_zone.get(u.tile_id, math.inf), u.id))
        # La situation change peu d'une unité à l'autre : elle n'est calculée qu'une fois
        situation = self.situation()
        idle = []
        for unit in army:
            if unit not in view.state.units:
                continue
            picked = self.choose("unit", self.unit_choices(unit, situation))
            picked.run()
            if picked.tag not in ("strike", "approach", "city_attack"):
                idle.append(unit)
        idle = [u for u in idle if u in view.state.units]
        self.military._form_phalanxes(view.army(), {u.id: u for u in idle})
