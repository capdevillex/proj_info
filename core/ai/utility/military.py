"""
Conduite de l'armée : l'état-major fixe des missions, puis y affecte les unités.

Les missions sont servies par ordre d'importance : garnisons, frappes à portée, soins,
raids sur les villes sans défense, exploration, puis sièges. Un siège n'est lancé que si le groupe
qu'on peut réunir dépasse les défenseurs aperçus dans la proportion "assault_ratio".
"""

import math
from collections import Counter
from typing import Dict, List, Optional, Set

from config import GameConfig as gc
from core.ai.formation import form_phalanxes, headcount
from core.ai.local_economy import recruit
from core.ai.recovery import needs_rest
from core.ai.relief import relieve
from core.ai.utility.economy import Economy, Purchase
from core.ai.utility.strikes import best_strike
from core.ai.utility.world_view import WorldView
from core.map_size import MapSize
from core.systems.combat import Combat
from core.systems.healing import healing_places
from core.systems.movement import Movement
from world.unit import Phalanx, UnitType

THREAT_RADIUS = 6  # un rival armé à cette distance peut entrer dans la ville au tour suivant
CITY_STATE_RADIUS = 2  # les cités-états ne sortent pas de chez elles
ENGAGE_RADIUS = 9  # au-delà, aucune unité ne peut frapper ce tour-ci
CAPTURE_RADIUS = 10  # plus long déplacement possible en un tour, route et technologies comprises
SCOUT_SPREAD = 6  # écart entre les zones confiées à deux éclaireurs
SPARE_SCOUTS = 2  # unités interrogées en plus, si les premières ne trouvent rien à explorer
SCOUT_MIN_HP = 0.4  # un éclaireur trop affaibli rentre
FIRST_SCOUT_INCOME = 4  # avant, l'entretien d'une seule unité étouffe l'économie
FIRST_SCOUT_RESERVE = 30  # épargne nécessaire pour explorer malgré de faibles revenus
RUIN_TURNS = 3  # une ruine plus lointaine ne vaut pas le détour
RUIN_PARTIES = 2  # unités envoyées aux ruines en un tour
MAX_FRONTS = 3  # sièges menés de front
SIEGE_RADIUS = 6  # défenseurs comptés autour d'une ville visée
MAX_RETREAT_TURNS = 5  # plus loin de chez elle, une unité blessée continue le combat
MUSTER_DISTANCE = 3.0  # distance de la base sous laquelle une unité attend
# Poids fixant la part de chaque type dans l'armée de campagne ; le reste en soldats
FIELD_SHARES = {
    UnitType.ARCHER: "archer_share",
    UnitType.CAVALRY: "cavalry_share",
    UnitType.ARTILLERY: "artillery_share",
}
OBJECTIVE_BONUS = 1.0  # intérêt supplémentaire du défenseur d'une ville assiégée


def _nimble(free: dict) -> list:
    """Unités libres que l'on peut envoyer au loin : une phalange est trop lente, et trop précieuse."""
    return [unit for unit in free.values() if unit.RANKS == 1]


def _strength(units) -> float:
    """Nombre de troupes en bonne santé que représentent ces unités."""
    return sum(unit.RANKS * unit.hp / unit.BASE_HP for unit in units)


class Military:
    """Missions et affectations des unités armées d'un royaume."""

    def __init__(self, view: WorldView, economy: Economy, weights: Dict[str, float]):
        self.view, self.economy, self.weights = view, economy, weights
        self.rivals_met = False
        self.sieges: Set[int] = set()  # centres des villes assiégées
        self.front: Optional[int] = None  # prochaine ville visée, qui attire les recrues

    # ---------- Situation ----------

    def assess(self) -> None:
        """Repère les villes menacées et le contact avec un rival."""
        view = self.view
        armed = view.armed_enemies()
        self.rivals_met = self.rivals_met or any(
            not view.is_city_state(u.owner) for u in view.enemies.values()
        ) or any(not view.is_city_state(m.owner) for m in view.foreign_cities.values())
        self.threatened: Set[int] = set()  # centres des villes menacées
        for unit in armed:
            radius = CITY_STATE_RADIUS if view.is_city_state(unit.owner) else THREAT_RADIUS
            zone = view.near(unit.tile_id, radius)
            self.threatened.update(c.center_tile_id for c in view.cities if c.center_tile_id in zone)

    def garrison_target(self) -> int:
        """Nombre de villes à garder."""
        if not self.rivals_met:
            return len(self.threatened)
        return max(len(self.threatened), math.ceil(self.weights["garrison"] * len(self.view.cities)))

    def fortify(self) -> None:
        """Bâtit un fort sous la garnison des villes menacées ou proches de l'ennemi."""
        view, radius = self.view, self.weights["fort_radius"]
        if not radius:
            return
        exposed = self.threatened.union(view.hops(view.targets(), radius))
        for city in view.cities:
            tile = view.tiles[city.center_tile_id]
            if tile.id in exposed and tile.units and tile.building is None:
                view.engine.build_construction(tile, "Fort", view.kingdom_id)

    # ---------- Recrutement ----------

    def emergency_garrisons(self) -> None:
        """Lève un soldat dans chaque ville menacée et vide, les plus peuplées d'abord."""
        view, cost = self.view, self.view.engine.unit_cost(UnitType.SOLDIER)
        for city in sorted(view.cities, key=lambda c: (-c.population, c.id)):
            center = city.center_tile_id
            if center in self.threatened and not view.tiles[center].units:
                if view.engine.can_afford(view.kingdom_id, cost, center):
                    view.engine.buy_unit(UnitType.SOLDIER, center, view.kingdom_id)
        view.refresh()

    def army_cap(self) -> float:
        """Unités au plus : davantage sur la grande carte, et pour qui aime la guerre."""
        medium = MapSize.of(self.view.state.map) is MapSize.MEDIUM
        base = gc.AI_MAX_ARMY_MEDIUM if medium else gc.AI_MAX_ARMY_LARGE
        return base * (1 + gc.AI_ARMY_CAP_BELLIGERENCE * self.weights["belligerence"])

    def recruit(self) -> Optional[Purchase]:
        """Recrue la plus utile, ou None si l'armée suffit ou coûterait trop cher."""
        view, w, income = self.view, self.weights, self.economy.income
        army = view.army()
        size = headcount(army)
        budget = w["army_share"] * income
        wanted = max(budget, w["scouts"] if income >= FIRST_SCOUT_INCOME else 0)
        if not self.rivals_met and not view.foreign_cities:
            if (income < FIRST_SCOUT_INCOME and self.economy.gold < FIRST_SCOUT_RESERVE
                    and not self.threatened):
                return None
            wanted = min(wanted, w["scouts"])
        if size >= min(wanted, self.army_cap()) or self.economy.upkeep() + 1 > income:
            return None
        unit_type = self._wanted_type(army)
        if unit_type is None:
            return None
        tile_id = self._muster_tile()
        if tile_id is None:
            return None
        score = w["army_urgency"] * (1 - size / wanted)
        price = view.engine.unit_cost(unit_type)["gold"]
        return Purchase(score, price, lambda: self._enlist(unit_type, tile_id))

    def _wanted_type(self, army: list) -> Optional[UnitType]:
        """Type qui manque le plus à l'armée de campagne ; les garnisons sont des soldats.

        Les parts voulues sont corrigées par l'efficacité de chaque type contre les
        ennemis en vue (triangle d'acier).
        """
        guards = self.garrison_target()
        field_army = headcount(army) - guards

        # On peut épargner l'or d'un tour à l'autre, mais un gisement peut manquer.
        def equipped(unit_type):
            materials = self.view.engine.unit_cost(unit_type)
            materials.pop("gold")
            return self.view.engine.can_afford(self.view.kingdom_id, materials)

        if field_army < 0 and equipped(UnitType.SOLDIER):
            return UnitType.SOLDIER
        field_army = max(0, field_army)
        shares = {unit_type: self.weights[name] for unit_type, name in FIELD_SHARES.items()}
        shares[UnitType.SOLDIER] = max(0.0, 1 - sum(shares.values()))
        foes = self.view.armed_enemies()
        if foes:
            for unit_type in shares:
                matchups = Combat.EFFECTIVENESS.get(unit_type, {})
                shares[unit_type] *= (
                    sum(f.RANKS * matchups.get(f.unit_type, 1.0) for f in foes) / headcount(foes)
                )
        total = sum(shares.values())
        counts = Counter(u.unit_type for u in army)
        soldiers = counts[UnitType.SOLDIER] + Phalanx.RANKS * counts[UnitType.PHALANX]
        counts[UnitType.SOLDIER] = max(0, soldiers - guards)
        return max(
            (t for t in shares if equipped(t)),
            key=lambda t: (shares[t] / total * (field_army + 1) - counts[t], -t.value),
            default=None,
        )

    def _muster_tile(self) -> Optional[int]:
        """Centre d'une ville sans garnison, sinon la tuile la plus proche du front."""
        view = self.view
        if self.garrison_target():
            for city in view.cities:
                if not view.tiles[city.center_tile_id].units:
                    return city.center_tile_id
        free = view.free_territory()
        if self.front is None or not free:
            return free[0] if free else None
        field = view.field([self.front])
        return min(free, key=lambda t: (field.get(t, math.inf), t))

    def _enlist(self, unit_type: UnitType, tile_id: int) -> bool:
        bought = recruit(self.view.engine, self.view.kingdom_id, unit_type, tile_id) is not None
        self.view.refresh()
        return bought

    # ---------- Missions ----------

    def play(self) -> None:
        """Fait jouer toute l'armée."""
        self._claimed: Set[int] = set()  # zones déjà confiées à un éclaireur
        self._combat_zone = self.view.hops(self.view.enemies, ENGAGE_RADIUS)

        view = self.view
        army = view.army()
        free = {u.id: u for u in army}
        self._engaged: List[object] = []  # unités qui ont frappé ce tour-ci
        for unit_id in relieve(
            view.state, view.engine, view.kingdom_id, army, view.reach, view.move,
            lambda unit, tile_id: view.step(unit, view.field([tile_id])), view.refresh,
        ):
            free.pop(unit_id, None)
        for unit in list(free.values()):
            if self.capture(unit):
                del free[unit.id]
        self._garrisons(free)
        for unit in list(free.values()):
            if self.strike(unit):
                del free[unit.id]
                self._engaged.append(unit)
        self._form_phalanxes(army, free)
        self._recover(free)
        self._raids(free)
        self._ruins(free)
        self._scouts(free)
        self._campaign(free)

    def _form_phalanxes(self, army: list, free: dict) -> None:
        """Réunit les soldats qui n'ont pas frappé : ceux de réserve, et la garnison d'une ville menacée."""
        soldiers = [u for u in army if u.id in free or u.tile_id in self.threatened]
        gone = form_phalanxes(self.view.engine, self.view.kingdom_id, soldiers, self.view.armed_enemies())
        for unit in gone:
            free.pop(unit.id, None)
        if gone:
            self.view.refresh()

    def _garrisons(self, free: dict) -> None:
        """Garde les villes menacées, puis les déjà gardées (pas d'allers-retours), puis les plus peuplées."""
        view = self.view
        by_tile = {u.tile_id: u for u in free.values()}
        cities = sorted(view.cities, key=lambda c: (
            c.center_tile_id not in self.threatened, c.center_tile_id not in by_tile, -c.population, c.id,
        ))
        for city in cities[:self.garrison_target()]:
            center = city.center_tile_id
            unit = by_tile.get(center)
            if unit is None or unit.id not in free:
                field = view.field([center])
                near = [u for u in free.values() if view.turns(field.get(u.tile_id, 999)) <= 5]
                if not near:
                    continue
                unit = min(near, key=lambda u: (field[u.tile_id], u.unit_type != UnitType.SOLDIER, u.id))
                view.step(unit, field)
            del free[unit.id]
            self.strike(unit, hold=True)

    def capture(self, unit) -> bool:
        """Entre dans une ville étrangère sans défense, si elle est à portée."""
        view = self.view
        empty = {c for c, memory in view.targets().items() if not memory.defended}
        if not unit.can_move() or empty.isdisjoint(view.near(unit.tile_id, CAPTURE_RADIUS)):
            return False
        # Le champ est partagé par toute l'armée : il évite de calculer la zone d'accès de chacun
        points = unit.max_distance + view.movement_bonus
        if view.field(empty, unit.unit_type).get(unit.tile_id, math.inf) > points:
            return False
        return any(view.move(unit, center) for center in sorted(view.reach(unit) & empty))

    def strike(self, unit, hold: bool = False) -> bool:
        """Frappe la meilleure cible que l'unité peut atteindre. hold : sans quitter sa tuile."""
        view = self.view
        mobile = not hold and unit.can_move()
        # Déplacement au mieux d'un point par tuile : routes ignorées, pour borner le calcul
        reach = unit.ATTACK_RANGE + (unit.max_distance + view.movement_bonus if mobile else 0)
        if self._combat_zone.get(unit.tile_id, math.inf) > reach or not unit.unit_can_attack():
            return False
        positions = {unit.tile_id}
        if mobile:
            positions |= view.reach(unit)
        best = best_strike(
            view.state, unit, positions, view.enemies, self.weights["caution"],
            lambda enemy: OBJECTIVE_BONUS if enemy.tile_id in self.sieges else 0.0,
            view.near,
        )
        if best is None or (best.tile_id != unit.tile_id and not view.move(unit, best.tile_id)):
            return False
        success = view.engine.attack_unit(unit, best.target_id)["success"]
        view.refresh()
        return success

    def _recover(self, free: dict) -> None:
        """Ramène les blessés là où une ville les soigne, et les y garde le temps qu'il faut."""
        view = self.view
        shelters = healing_places(view.state, view.kingdom_id).keys() & view.known
        tired = [u for u in free.values() if needs_rest(u, u.tile_id in shelters)]
        for unit in tired:
            if unit.tile_id not in shelters:
                field = view.field(shelters)
                if view.turns(field.get(unit.tile_id, 999)) > MAX_RETREAT_TURNS:
                    continue
                view.step(unit, field)
            del free[unit.id]

    def _raids(self, free: dict) -> None:
        """Envoie l'unité la plus proche vers chaque ville vue sans défense."""
        view = self.view
        for center, memory in sorted(view.targets().items()):
            quick = _nimble(free)
            if memory.defended or not quick:
                continue
            field = view.field([center])
            unit = min(quick, key=lambda u: (field.get(u.tile_id, math.inf), u.id))
            distance = field.get(unit.tile_id, math.inf)
            if distance < math.inf and view.turns(distance) <= self.weights["raid_turns"]:
                view.step(unit, field)
                del free[unit.id]

    def _ruins(self, free: dict) -> None:
        """Envoie vers les ruines connues les unités libres qui en sont proches."""
        view = self.view
        sites = set(view.engine.known_ruins(view.kingdom_id, view.known))
        for _ in range(RUIN_PARTIES):
            quick = _nimble(free)
            if not sites or not quick:
                return
            field = view.field(sites)
            unit = min(quick, key=lambda u: (field.get(u.tile_id, math.inf), u.id))
            distance = field.get(unit.tile_id, math.inf)
            if distance == math.inf or view.turns(distance, unit.unit_type) > RUIN_TURNS:
                return
            if not view.step(unit, field):
                return
            del free[unit.id]
            # Celle qu'il vise n'attire personne d'autre ce tour-ci
            sites.discard(min(
                sites, key=lambda t: (view.state.map.dist(unit.tile_id, t), t), default=None
            ))

    def visit_ruin(self, unit) -> bool:
        """Envoie une unité sans tâche, un colon par exemple, vers une ruine proche."""
        view = self.view
        sites = view.engine.known_ruins(view.kingdom_id, view.known)
        if not sites:
            return False
        field = view.field(sites, unit.unit_type)
        distance = field.get(unit.tile_id, math.inf)
        if distance == math.inf or view.turns(distance, unit.unit_type) > RUIN_TURNS:
            return False
        return view.step(unit, field)

    def _scouts(self, free: dict) -> None:
        view, left = self.view, int(self.weights["scouts"])
        volunteers = sorted(_nimble(free), key=lambda u: (-u.hp / u.BASE_HP, u.id))
        # Quand il n'y a plus rien d'accessible à découvrir, inutile d'interroger toute l'armée
        for unit in volunteers[:left + SPARE_SCOUTS]:
            if left <= 0 or unit.hp < SCOUT_MIN_HP * unit.BASE_HP:
                return
            if self.explore(unit):
                del free[unit.id]
                left -= 1

    def explore(self, unit) -> bool:
        """Va vers la plus proche tuile bordant l'inconnu, à l'écart des autres éclaireurs."""
        view = self.view
        frontier = [
            t for t in view.known
            if view.tiles[t].neighbors - view.known and t not in self._claimed and t != unit.tile_id
            and (unit.water_affinity or not view.tiles[t].is_water())
        ]
        if not frontier or not view.step(unit, view.field(frontier, unit.unit_type)):
            return False
        self._claimed.update(view.hops([unit.tile_id], SCOUT_SPREAD))
        return True

    # ---------- Sièges ----------

    def _campaign(self, free: dict) -> None:
        """Forme un groupe par ville visée, de la plus proche à la plus lointaine."""
        view = self.view
        homes = [c.center_tile_id for c in view.cities]
        self.front = None
        cities = view.targets()
        if not homes or not cities:
            self.sieges.clear()
            return
        from_home = view.field(homes)
        targets = sorted((from_home[c], c) for c in cities if c in from_home)
        self.sieges &= {c for _, c in targets}
        for _, center in targets[:MAX_FRONTS]:
            if center not in view.targets():
                continue  # prise en chemin par le siège précédent
            if self.front is None:
                self.front = center
                self._pave_way(center, homes)
            if free:
                self._besiege(center, free)
        self._gather(free, homes)

    def _besiege(self, center: int, free: dict) -> None:
        view = self.view
        field = view.field([center])
        zone = view.hops([center], SIEGE_RADIUS)
        owner = view.foreign_cities[center].owner
        defenders = [u for u in view.armed_enemies() if u.owner == owner and u.tile_id in zone]
        required = self.weights["assault_ratio"] * (1 + _strength(defenders))
        if center in self.sieges:
            required /= 2  # un siège engagé se poursuit tant que le rapport de force tient

        group: List[object] = []
        strength = _strength(u for u in self._engaged if u.tile_id in zone)
        for unit in sorted(free.values(), key=lambda u: (field.get(u.tile_id, math.inf), u.id)):
            if unit.tile_id not in field:
                break
            group.append(unit)
            strength += _strength([unit])
        if strength < required:
            self.sieges.discard(center)
            return
        self.sieges.add(center)
        for unit in group:
            del free[unit.id]
            if view.step(unit, field):
                self.strike(unit, hold=True)

    def _gather(self, free: dict, homes: List[int]) -> None:
        """Rassemble les unités sans mission dans la ville la plus proche du front."""
        view = self.view
        if not free:
            return
        base = homes[0]
        if self.front is not None:
            to_front = view.field([self.front])
            base = min(homes, key=lambda h: (to_front.get(h, math.inf), h))
        field = view.field([base])
        for unit in free.values():
            if field.get(unit.tile_id, 0) > MUSTER_DISTANCE:
                view.step(unit, field)

    def _pave_way(self, target: int, homes: List[int]) -> None:
        """Prolonge les routes vers le front : elles doublent la vitesse et ravitaillent."""
        view = self.view
        field = view.field([target])
        current = min(homes, key=lambda h: (field.get(h, math.inf), h))
        built = False
        while current != target:
            steps = [(field[n], n) for n in view.tiles[current].neighbors if n in field]
            if not steps or min(steps)[0] >= field[current]:
                break
            current = min(steps)[1]
            tile = view.tiles[current]
            if not tile.is_water() and not Movement.has_road(tile):
                if not view.engine.build_construction(tile, "Route", view.kingdom_id):
                    break
                built = True
        if built:
            view.forget_roads()
