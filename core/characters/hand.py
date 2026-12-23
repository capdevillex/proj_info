"""
La main d'un personnage : tout ce qu'il fait passe par ici.

La main se présente comme le moteur aux aides de l'IA qu'elle réutilise, mais elle borne chaque
action au périmètre du personnage, à son budget et à ses réserves. Elle écrit son compte rendu,
et, quand il propose seulement, retient les actions au lieu de les mener.

KingdomView est la connaissance qu'a le royaume du monde, reconstruite à chaque tour à partir
de ce qu'il a découvert et de ses souvenirs : un personnage ne sait rien de plus que le joueur,
et recharger une partie ne change pas ses décisions.
"""

from typing import Callable, Optional, Set

from config import GameConfig as gc
from core.ai.utility.world_view import WorldView
from core.characters.model import PROPOSE, RESERVED
from core.relations import are_hostile
from core.systems.networks import network_of
from world.construction import CONSTRUCTION_CLASSES
from world.unit import UnitType

NAMES = {"gold": "or", "food": "nourriture", "wood": "bois", "stone": "pierre", "iron": "fer"}
UNIT_NAMES = {
    "SOLDIER": "soldat", "ARCHER": "archer", "CAVALRY": "cavalier", "ARTILLERY": "artillerie",
    "COLON": "colon", "BOAT": "bateau", "PLANE": "avion", "PHALANX": "phalange", "BABY": "bébé",
}
OF = {name: f"d'{word}" if word == "or" else f"de {word}" for name, word in NAMES.items()}
MATERIALS = ("food", "wood", "stone", "iron")


def cost_text(cost: dict) -> str:
    return ", ".join(f"{amount:g} {NAMES[name]}" for name, amount in cost.items() if amount)


class KingdomView(WorldView):
    """Ce que sait le royaume, sans rien garder d'un tour à l'autre."""

    limit: Optional[Callable] = None  # limit(unité) -> tuiles où elle a le droit d'aller, ou None

    def begin_turn(self, state, engine) -> None:
        self.state, self.engine, self.tiles = state, engine, state.map.tiles
        discovered = (state.discovered if self.kingdom_id == state.current_player
                      else state.kingdom_discovered.get(self.kingdom_id, 0))
        self._learn(discovered | state.get_kingdom_visibility(self.kingdom_id))
        self.vision_bonus = int(self.effect("vision_bonus"))
        self.movement_bonus = self.effect("movement_bonus")
        self.refresh()

    def reach(self, unit) -> Set[int]:
        tiles = super().reach(unit)
        allowed = self.limit(unit) if self.limit else None
        return tiles if allowed is None else tiles & allowed


class Hand:
    """Actions d'un personnage pendant un tour."""

    def __init__(self, engine, character, proposing: Optional[bool] = None):
        self.engine, self.character = engine, character
        self.proposing = (character.settings["activity"] == PROPOSE
                          if proposing is None else proposing)
        self.acted = False
        self._moved: list = []  # arrivées des unités qu'il a déplacées, résumées à la fin
        self._used: Set[tuple] = set()  # (genre, unité) déjà proposés ou menés

    def __getattr__(self, name):
        return getattr(self.engine, name)

    @property
    def state(self):
        return self.engine.state

    @property
    def owner(self) -> int:
        return self.character.owner

    # ---------- Compte rendu ----------

    def say(self, kind: str, text: str, tile: Optional[int] = None) -> None:
        self.character.report(self.state.turn, kind, text, tile)

    def blocked(self, text: str, tile: Optional[int] = None) -> bool:
        self.say("blocked", text, tile)
        return False

    def _done(self, action: list, text: str, tile: Optional[int],
              run: Callable[[], bool]) -> bool:
        """Mène une action, ou la propose ; l'écrit au compte rendu."""
        if self.proposing:
            proposal = {"action": action, "text": text, "tile": tile, "turn": self.state.turn}
            if proposal not in self.character.proposals:
                self.character.proposals.append(proposal)
                self.say("proposal", f"Propose : {text}", tile)
                self.acted = True
            return True
        if not run():
            return False
        self.say("done", text, tile)
        self.acted = True
        return True

    def sum_up(self) -> None:
        """Résume en une ligne les déplacements du tour."""
        if self._moved:
            count = len(self._moved)
            self.say("done", f"{count} unité{'s' if count > 1 else ''} en marche", self._moved[-1])
            self._moved = []

    # ---------- Argent ----------

    def spent(self) -> dict:
        if self.character.spent.get("turn") != self.state.turn:
            self.character.spent = {"turn": self.state.turn}
        return self.character.spent

    def refusal(self, cost: dict, network) -> Optional[str]:
        """Raison pour laquelle le budget, les réserves ou les stocks interdisent une dépense."""
        settings, spent = self.character.settings, self.spent()
        if self.state.roster.ordered(self.owner, "no_spend"):
            return "consigne : plus aucune dépense"
        if network is None:
            return "le royaume n'a pas de ville"
        if spent.get("gold", 0) + cost.get("gold", 0) > settings["budget_gold"]:
            return f"budget d'or du tour ({settings['budget_gold']}) atteint"
        materials = sum(spent.get(name, 0) + cost.get(name, 0) for name in MATERIALS)
        if materials > settings["budget_materials"]:
            return f"budget de matériaux du tour ({settings['budget_materials']}) atteint"
        for name in RESERVED:
            amount = cost.get(name, 0)
            if not amount:
                continue
            if network[name] < amount:
                return f"pas assez {OF[name]}"
            if network[name] - amount < settings[f"reserve_{name}"]:
                return f"réserve {OF[name]} protégée ({settings[f'reserve_{name}']})"
        return None

    def _pay(self, action: list, cost: dict, network, text: str, tile: int,
             run: Callable[[], bool]) -> bool:
        reason = self.refusal(cost, network)
        if reason is not None:
            return self.blocked(f"{text} : {reason}", tile)

        def pay_and_run():
            if not run():
                return False
            spent = self.spent()
            for name, amount in cost.items():
                spent[name] = spent.get(name, 0) + amount
            return True

        label = f"{text} ({cost_text(cost)})" if cost else text
        return self._done(action, label, tile, pay_and_run)

    # ---------- Constructions et terres ----------

    def build(self, tile_id: int, name: str) -> bool:
        cls = CONSTRUCTION_CLASSES[name]
        return self._pay(
            ["build", tile_id, name], cls.COST, self.engine.paying_network(tile_id, self.owner),
            "Route posée" if name == "Route" else f"Chantier : {name}", tile_id,
            lambda: self.engine.build_construction(self.state.map.tiles[tile_id], name, self.owner),
        )

    def annex(self, city, tile_id: int, cost: dict) -> bool:
        def run():
            if not self.engine.buy_tile(tile_id, city, self.owner):
                return False
            self.character.land_spent += cost.get("gold", 0)
            city.calculate_production(self.state.map)
            return True

        return self._pay(["tile", city.id, tile_id], cost, network_of(self.state, city),
                         "Terre achetée", tile_id, run)

    def upgrade(self, city) -> bool:
        cost = city.warehouse_cost
        if cost is None:
            return False
        return self._pay(["warehouse", city.id], cost, network_of(self.state, city),
                         f"Entrepôt agrandi à {city.name}", city.center_tile_id,
                         lambda: self.engine.upgrade_warehouse(city, self.owner))

    # ---------- Unités ----------

    def recruit(self, unit_type: UnitType, tile_id: int) -> bool:
        """Recrute une unité, qui rejoint le personnage."""

        def run():
            unit = self.engine.buy_unit(unit_type, tile_id, self.owner)
            if unit is None:
                return False
            self.character.units.append(unit.id)
            self.character.recruits.append(unit.id)
            return True

        return self._pay(
            ["recruit", unit_type.name, tile_id], self.engine.unit_cost(unit_type),
            self.engine.paying_network(tile_id, self.owner),
            f"Recrute : {UNIT_NAMES[unit_type.name]}", tile_id, run,
        )

    def _commands(self, unit) -> bool:
        """L'unité est la sienne et n'a pas d'ordre du joueur, qui passe avant."""
        return (unit.id in self.character.units and unit.owner == self.owner
                and self.state.orders.get(unit.id) is None)

    def move_unit(self, unit, tile_id: int, zone=None, path=None) -> bool:
        if not self._commands(unit) or not unit.can_move() or ("move", unit.id) in self._used:
            return False
        self._used.add(("move", unit.id))
        if self.proposing:
            return self._done(
                ["move", unit.id, tile_id],
                f"{UNIT_NAMES[unit.unit_type.name].capitalize()} en marche", tile_id,
                lambda: False,
            )
        if not self.engine.move_unit(unit, tile_id, zone):
            return False
        self._moved.append(unit.tile_id)
        self.acted = True
        return True

    def attack_unit(self, unit, target_tile_id: int) -> dict:
        defender = next(iter(self.state.map.tiles[target_tile_id].units), None)
        # Jamais de guerre déclarée : seule une unité d'un royaume déjà ennemi est frappée
        if (not self._commands(unit) or not unit.unit_can_attack() or defender is None
                or not are_hostile(self.state, self.owner, defender.owner)
                or ("attack", unit.id) in self._used):
            return {"success": False}
        self._used.add(("attack", unit.id))
        done = self._done(
            ["attack", unit.id, target_tile_id],
            f"{UNIT_NAMES[unit.unit_type.name].capitalize()} attaque "
            f"({UNIT_NAMES[defender.unit_type.name]} ennemi)",
            target_tile_id,
            lambda: self.engine.attack_unit(unit, target_tile_id)["success"],
        )
        return {"success": done}

    def disband(self, units) -> int:
        """Renvoie des unités de son groupe. Retourne combien partent."""
        units = [u for u in units if self._commands(u)]
        plan = self.engine.disband_plan(units, self.owner)
        if not plan.units:
            return 0
        names = ", ".join(UNIT_NAMES[u.unit_type.name] for u in plan.units)
        ids = [u.id for u in plan.units]

        def run():
            self.character.disbanded_turn = self.state.turn
            return bool(self.engine.disband_units(plan.units, self.owner).units)

        self._done(["disband", ids], f"Renvoie {len(ids)} unité(s) ({names}) : "
                   f"{plan.upkeep:g} or d'entretien en moins", plan.units[0].tile_id, run)
        return len(ids)

    # ---------- Propositions ----------

    def perform(self, proposal: dict) -> bool:
        """Mène une action proposée, si elle est toujours possible et permise."""
        kind, *args = proposal["action"]
        state = self.state
        units = {u.id: u for u in state.units}
        if kind == "build":
            return self.build(*args)
        if kind == "tile":
            city = state.get_city_by_id(args[0])
            return (city is not None and city.owner == self.owner
                    and self.annex(city, args[1], gc.TILE_BUY_COST))
        if kind == "warehouse":
            city = state.get_city_by_id(args[0])
            return city is not None and city.owner == self.owner and self.upgrade(city)
        if kind == "recruit":
            return self.recruit(UnitType[args[0]], args[1])
        if kind == "move":
            return args[0] in units and self.move_unit(units[args[0]], args[1])
        if kind == "attack":
            return args[0] in units and self.attack_unit(units[args[0]], args[1])["success"]
        if kind == "disband":
            return bool(self.disband([units[i] for i in args[0] if i in units]))
        return False
