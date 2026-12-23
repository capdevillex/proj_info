"""
Conduite de la guerre d'AdvancedAI : objectif, garnisons, reconnaissance et assauts.

L'armée se regroupe hors de portée de la ville visée, puis donne l'assaut quand elle est
assez forte. Les tireurs usent la garnison ; dès que le centre est vide, une unité restée
en réserve y entre le même tour, avant que l'ennemi n'en recrute une autre.
"""

import math
from typing import Dict, List, Optional, Set

from core.ai.basic_ai import is_military
from core.ai.recovery import needs_rest
from core.ai.tactics import power
from core.placement import hop_distances
from core.systems.combat import Combat
from core.systems.healing import healing_places
from core.systems.logistics import Logistics
from world.unit import Archer, Soldier, UnitType

# Assaut
STAGING_DISTANCE = 5  # distance à la ville visée où l'armée se regroupe
GATHER_RADIUS = 3
# Puissance d'une unité ordinaire en bonne santé (voir tactics.power)
UNIT_POWER = (Soldier.BASE_ATTACK + Soldier.BASE_DEFENSE + Archer.BASE_ATTACK + Archer.BASE_DEFENSE) / 2
POWER_PER_STEP = 0.7 * UNIT_POWER  # puissance défensive équivalant à un point de trajet de plus
OBJECTIVE_LOYALTY = 0.7  # évite de changer de cible pour un léger avantage
DANGER_AVERSION = 0.3  # points de trajet acceptés pour éviter un or de pertes
DEFENDER_RADIUS = 3  # les ennemis à cette distance d'une ville la défendent
MIN_ASSAULT_POWER = 4 * UNIT_POWER
FORT_POWER_FACTOR = 1.4
HOLD_ASSAULT_FACTOR = 0.5  # un assaut lancé n'est abandonné qu'en nette infériorité
INTERCEPT_DISTANCE = 10  # trajet maximal pour secourir une ville menacée
RETREAT_HP_RATIO = 0.35
GARRISON_RADIUS = 10

# Reconnaissance
MAX_SCOUTS = 3
SCOUT_RANGE_TURNS = 2  # tours de retour au ravitaillement acceptés pour explorer

# Préférence (en tuiles de détour) pour confier une garnison à une unité
GARRISON_DETOUR = {UnitType.SOLDIER: 0, UnitType.ARCHER: 3}
GARRISON_DETOUR_OTHERS = 8


class WarMixin:
    """Décisions militaires d'AdvancedAI, à combiner avec BasicAI."""

    # ---------- Objectif de guerre ----------

    def choose_objective(self) -> Optional[int]:
        """Ville étrangère à conquérir : proche, accessible par la terre et mal défendue."""
        self._approach = []
        home = [t.id for t in self._territory()]
        if not home:
            return None
        field = self._field(home, UnitType.SOLDIER)
        best, best_score = None, math.inf
        for center in sorted(self.enemy_city_centers()):
            approach = self.approach_tiles(center, field)
            if not approach:
                continue
            score = min(field[t] for t in approach) + self.defence_power(center) / POWER_PER_STEP
            if center == self.objective:
                score *= OBJECTIVE_LOYALTY
            if score < best_score:
                best, best_score, self._approach = center, score, approach
        return best

    def approach_tiles(self, center: int, home_field: Dict[int, float]) -> List[int]:
        """Où marcher pour prendre une ville : son centre, ou l'inconnu qui le borde.

        Une ville est connue dès qu'on aperçoit son territoire. Tant que son centre reste à
        découvrir, on vise les plus proches tuiles accessibles au bord de l'inconnu ; s'il
        n'y en a pas, la ville est hors d'atteinte par la terre.
        """
        if center in self.known:
            return [center] if center in home_field else []
        near = self._near(center)
        tiles = self.state.map.tiles
        edge = [t for t in near if t in home_field and not tiles[t].neighbors <= self.known]
        closest = min((near[t] for t in edge), default=None)
        return [t for t in edge if near[t] == closest]

    def defence_power(self, center: int) -> float:
        """Puissance estimée des défenseurs d'une ville étrangère."""
        near = self._near(center)
        total = sum(
            power(u)
            for u in self.visible_enemies()
            if is_military(u) and near.get(u.tile_id, math.inf) <= DEFENDER_RADIUS
        )
        if Combat.has_fort(self.state.map.tiles[center]) and center in self.known:
            total *= FORT_POWER_FACTOR
        return total

    # ---------- Unités militaires ----------

    def manage_units(self) -> None:
        """Fait jouer les colons, puis l'armée, tireurs en premier, et enfin les garnisons."""
        # D'abord les unités à bout de vivres : un colon pourrait leur barrer le retour
        relieved = self.relieve_cities()
        for unit in self.own_military():
            if unit.id not in relieved:
                self.resupply(unit)
        for unit in self.get_own_units(self.state):
            if unit.unit_type == UnitType.COLON:
                self.play_colon(unit)
        self._returns.clear()  # les colons ont pu occuper ou libérer une place

        self.seize_cities()
        self.form_phalanxes()
        garrisons = self.assign_garrisons()
        army = [u for u in self.own_military() if u.id not in garrisons and u.id not in relieved]
        scouts = self.assign_scouts(army)
        assault = self.plan_assault([u for u in army if u.id not in scouts])
        # Les tireurs ouvrent la voie ; ceux qui peuvent prendre la ville bougent en dernier
        army.sort(key=lambda u: (-u.ATTACK_RANGE, u.hp, u.id))
        for unit in army:
            if self._alive(unit):
                self.play_soldier(unit, unit.id in scouts, assault)
        self.seize_cities()
        for unit in self.own_military():
            if unit.id in garrisons and unit.id not in relieved:
                self.play_garrison(unit, garrisons[unit.id])

    def play_soldier(self, unit, is_scout: bool, assault: bool) -> None:
        """Une seule intention par unité : survivre, combattre, puis marcher."""
        if self.resupply(unit) or self.retreat(unit) or self.attack(unit):
            return
        moved = self.intercept(unit)
        if not moved and is_scout:
            moved = self.explore(unit)
        # Une unité affaiblie rentre se soigner au lieu de partir à l'assaut
        if not moved and self.objective is not None and not self._is_resting(unit):
            moved = self.march(unit, assault)
        if not moved:
            self.return_home(unit)
        self.attack(unit)

    @staticmethod
    def _is_worn(unit) -> bool:
        return unit.hp <= RETREAT_HP_RATIO * unit.BASE_HP

    def seize_cities(self) -> None:
        """Fait entrer une unité dans chaque ville étrangère vidée de ses défenseurs."""
        centers = [c for c in self.enemy_city_centers() if self._sees(c) and self._is_free(c)]
        for center in centers:
            near = self._near(center)
            takers = [
                u
                for u in self.own_military()
                if not u.FLY and u.LAND_AFFINITY and u.can_move() and u.tile_id in near
            ]
            takers.sort(key=lambda u: (u.unit_type != UnitType.SOLDIER, u.has_attacked, -u.hp, u.id))
            for unit in takers:
                if center in self._reach(unit) and self.engine.move_unit(unit, center, self.control_zone()):
                    self._on_conquest()
                    break

    def _on_conquest(self) -> None:
        """Une ville prise change le ravitaillement et l'objectif."""
        self.observe()
        self.supplied = Logistics.get_supplied_tiles(self.state, self.kingdom_id)
        self._returns.clear()
        self.objective = self.choose_objective()

    def attack(self, unit, may_move: bool = True) -> bool:
        if not self._alive(unit) or not unit.unit_can_attack() or unit.ATTACK_RANGE == 0:
            return False
        near = self._near(unit.tile_id)
        enemies = [u for u in self.visible_enemies() if u.tile_id in near and self.is_target(u)]
        if not enemies:
            return False
        positions = {unit.tile_id}
        if may_move and unit.can_move():
            positions |= self.reachable(unit)
        best = self.tactics.best_attack(unit, positions, enemies, self.params["aggression"])
        if best is None:
            return False
        if best.position != unit.tile_id and not self.engine.move_unit(unit, best.position, self.control_zone()):
            return False
        result = self.engine.attack_unit(unit, best.target)
        self.observe()
        if result["defender_killed"]:
            self.seize_cities()
        return result["success"]

    def play_garrison(self, unit, city) -> None:
        """Rejoint puis tient le centre de la ville, en tirant sur ce qui passe à portée."""
        if unit.tile_id != city.center_tile_id:
            self.step_towards(unit, [city.center_tile_id])
        self.attack(unit, may_move=False)

    def assign_garrisons(self) -> Dict[int, object]:
        """Garde les villes menacées, puis les frontalières, puis les autres selon defense."""
        cities = self.get_own_cities(self.state)
        threatened = {c.id for c in cities if self.threats_to(c)}
        frontier = {c.id for c in cities if self._is_frontier(c)}
        cities.sort(key=lambda c: (c.id not in threatened, c.id not in frontier, -c.population, c.id))
        available = {u.tile_id: u for u in self.own_military()}
        exposed = len(threatened | frontier)
        peaceful = max(exposed, math.ceil(self.params["defense"] * len(cities)))
        wanted = max(len(threatened), min(peaceful, len(available) // 2))

        assigned = {}
        for city in cities[:wanted]:
            distances = hop_distances(
                self.state.map, [city.center_tile_id], GARRISON_RADIUS, self._is_land
            )
            nearby = [t for t in available if t in distances]
            if nearby:
                chosen = min(nearby, key=lambda t: (distances[t] + self._detour(available[t]), t))
                assigned[available.pop(chosen).id] = city
        return assigned

    @staticmethod
    def _detour(unit) -> float:
        """Réticence à immobiliser une unité ; les blessés gardent volontiers les villes."""
        return GARRISON_DETOUR.get(unit.unit_type, GARRISON_DETOUR_OTHERS) * unit.hp / unit.BASE_HP

    def assign_scouts(self, army: list) -> Set[int]:
        """Unités envoyées en reconnaissance, tant qu'il reste des abords inconnus."""
        count = self.explorer_count(len(army))
        healthy = [u for u in army if not self._is_worn(u) and not u.SIEGE and u.RANKS == 1]
        healthy.sort(key=lambda u: (not u.SCOUT, -u.MAX_DISTANCE, u.id))
        self._scouted = set()
        return {u.id for u in healthy[:count]}

    def explorer_count(self, free_units: int) -> int:
        if free_units == 0:
            return 0
        return min(MAX_SCOUTS, max(1, round(self.params["exploration"] * free_units / 2)))

    def explore(self, unit) -> bool:
        """Va vers l'inconnu, sans s'éloigner du ravitaillement ni suivre un autre éclaireur."""
        tiles = self.state.map.tiles
        costs = self._entry_costs(unit.unit_type)
        bound = self.supplied and not unit.FLY and not unit.SELF_SUPPLIED
        turns = self._return_turns(unit) if bound else None
        frontier = [
            t
            for t in costs
            if t != unit.tile_id
            and t not in self._scouted
            and (turns is None or turns.get(t, math.inf) <= SCOUT_RANGE_TURNS)
            and not tiles[t].neighbors <= self.known
        ]
        if not frontier or not self.step_towards(unit, frontier):
            return False
        self._scouted.update(self._near(unit.tile_id))
        return True

    def _is_resting(self, unit) -> bool:
        """Indique si l'unité doit rentrer se soigner, ou rester là où on la soigne."""
        shelters = self._until_observation(
            "shelters", lambda: healing_places(self.state, self.kingdom_id)
        )
        return needs_rest(unit, unit.tile_id in shelters)

    def retreat(self, unit) -> bool:
        """Met une unité très blessée à l'abri dans une ville, si l'ennemi est proche."""
        if not self._is_worn(unit) or not unit.can_move():
            return False
        danger = self.tactics.danger(unit, unit.tile_id)
        if danger <= 0:
            return False
        options = self.reachable(unit)
        home = self._field([c.center_tile_id for c in self.get_own_cities(self.state)], unit.unit_type)
        best = min(
            options,
            key=lambda t: (self.tactics.danger(unit, t), home.get(t, math.inf), t),
            default=None,
        )
        if best is None or self.tactics.danger(unit, best) >= danger:
            return False
        if not self.engine.move_unit(unit, best, self.control_zone()):
            return False
        self.observe()
        return True

    def intercept(self, unit) -> bool:
        """Marche au secours d'une ville menacée toute proche."""
        threats = self._until_observation("threat_tiles", self._threat_tiles)
        if not threats:
            return False
        field = self._field(threats, unit.unit_type)
        if field.get(unit.tile_id, math.inf) > INTERCEPT_DISTANCE:
            return False
        return self.advance_along(unit, field)

    def _threat_tiles(self) -> Set[int]:
        return {u.tile_id for c in self.get_own_cities(self.state) for u in self.threats_to(c)}

    # ---------- Assaut ----------

    def plan_assault(self, army: list) -> bool:
        """Décide si l'armée regroupée près de l'objectif est assez forte pour attaquer."""
        self._staging = self._staging_tile()
        if self._staging is None:
            self._assaulting = None
            return False
        rally, target = self._near(self._staging), self._near(self.objective)
        gathered = sum(
            power(u)
            for u in army
            if rally.get(u.tile_id, math.inf) <= GATHER_RADIUS or u.tile_id in target
        )
        caution = 2 - self.params["aggression"]
        required = max(MIN_ASSAULT_POWER, caution * self.defence_power(self.objective))
        if self._assaulting == self.objective:
            required *= HOLD_ASSAULT_FACTOR
        assault = gathered >= required
        self._assaulting = self.objective if assault else None
        return assault

    def _staging_tile(self) -> Optional[int]:
        """Point de rassemblement : sur le trajet, juste hors de portée de la ville visée."""
        if self.objective is None:
            return None
        path = self._path_to_front()
        target = self._near(self.objective)
        outside = [t for t in path if target.get(t, math.inf) >= STAGING_DISTANCE]
        return outside[-1] if outside else (path[0] if path else None)

    def march(self, unit, assault: bool) -> bool:
        """Rejoint le point de rassemblement ou, l'assaut lancé, la ville visée."""
        if self._staging is None:
            return False
        if not assault and self._near(self._staging).get(unit.tile_id, math.inf) <= 1:
            return True  # en place : attend les autres
        goal = self._approach if assault else [self._staging]
        return self.advance_along(unit, self._field(goal, unit.unit_type))

    def advance_along(self, unit, field: Dict[int, float]) -> bool:
        """Suit un champ de coûts en préférant, à progression voisine, les positions sûres."""
        if not self._alive(unit) or not unit.can_move() or unit.tile_id not in field:
            return False
        here = field[unit.tile_id]
        best, best_score = None, math.inf
        for tile_id in self.reachable(unit):
            if field.get(tile_id, math.inf) >= here:
                continue
            score = field[tile_id] + DANGER_AVERSION * self.tactics.danger(unit, tile_id)
            if (score, tile_id) < (best_score, best if best is not None else math.inf):
                best, best_score = tile_id, score
        if best is None or not self.engine.move_unit(unit, best, self.control_zone()):
            return False
        self.observe()
        return True
