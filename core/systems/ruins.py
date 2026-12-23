"""
Ruines à explorer : leur placement et ce qu'on y trouve.

La première unité d'un grand royaume qui entre sur une ruine la fouille, même en passant ;
bâtir dessus la fouille aussi. Les cités-états n'y touchent pas. Placement et récompense ne
dépendent que de la seed de la carte : ils ont leurs propres tirages, sans rien déplacer dans
la génération du terrain ni dans les départs.

Une récompense n'est choisie que si elle peut être reçue en entier : une ruine qui devait
donner du bois à un royaume aux entrepôts pleins donne autre chose.
"""

import random
from typing import Dict, List, Optional

from config import GameConfig as gc
from core.map_size import MapSize
from core.placement import hop_distances
from core.ruins import Ruin
from core.treasury import RESOURCES
from world.resources import Resource
from world.technology import TECH_TREE
from world.unit import UnitType

GOLD, MATERIALS_FOUND, SCIENCE, MAP, RECRUIT, HEAL, COLLAPSE = (
    "gold", "materials", "science", "map", "recruit", "heal", "collapse",
)
_RESOURCE_NAMES = {"gold": "or", "wood": "bois", "stone": "pierre", "iron": "fer"}


def place_ruins(map_, starts: List[int], occupied: set) -> Dict[int, Ruin]:
    """Répartit les ruines d'une carte, à parts égales entre les régions des royaumes.

    La région d'un royaume est faite des terres plus proches de son départ que de tout
    autre. Chacun reçoit à tour de rôle une ruine, à peu près à la même distance que celles
    des autres : aucun n'est avantagé.

    Args:
        starts: tuiles de départ des grands royaumes.
        occupied: tuiles à laisser libres (villes, unités).
    """
    if not starts:
        return {}
    rng = random.Random(f"ruines/{getattr(map_, 'seed', 0)}")
    distances = [hop_distances(map_, [start]) for start in starts]
    regions: List[list] = [[] for _ in starts]
    for tile_id in sorted(map_.tiles):
        tile = map_.tiles[tile_id]
        if (tile.is_water() or tile.resource != Resource.NONE or tile.constructions
                or tile_id in occupied):
            continue
        near = [d.get(tile_id, len(map_.tiles)) for d in distances]
        closest = min(near)
        if closest >= gc.RUIN_MIN_START_DISTANCE and near.count(closest) == 1:
            regions[near.index(closest)].append(tile_id)

    turns = list(range(len(starts)))
    rng.shuffle(turns)  # le reste d'un partage inégal ne va pas toujours aux mêmes
    ruins: Dict[int, Ruin] = {}
    gaps: Dict[int, int] = {}  # distance à la ruine déjà placée la plus proche
    for i in range(MapSize.of(map_).ruin_count):
        if i % len(turns) == 0:
            target = rng.randint(gc.RUIN_MIN_START_DISTANCE, gc.RUIN_MAX_START_DISTANCE)
        seat = turns[i % len(turns)]
        free = [t for t in regions[seat] if t not in ruins]
        if not free:  # région trop petite : la ruine va où il reste de la place
            seat, free = None, [t for region in regions for t in region if t not in ruins]
        if not free:
            break
        # À défaut de la distance voulue entre ruines, la plus grande possible
        spacing = min(gc.RUIN_SPACING + 1, max(gaps.get(t, len(map_.tiles)) for t in free))
        pool = [t for t in free if gaps.get(t, len(map_.tiles)) >= spacing]
        tile_id = min(pool, key=lambda t: (
            abs(distances[seat].get(t, 0) - target) if seat is not None else 0, rng.random()
        ))
        ruins[tile_id] = Ruin()
        for other, distance in hop_distances(map_, [tile_id], limit=gc.RUIN_SPACING + 1).items():
            gaps[other] = min(distance, gaps.get(other, distance))
    return ruins


class _Find:
    """Ce que tient une ruine, tiré de la seed et de sa tuile, et ce qu'on peut en recevoir."""

    def __init__(self, engine, kingdom_id: int, tile_id: int, unit):
        self.engine, self.kingdom_id, self.tile_id, self.unit = engine, kingdom_id, tile_id, unit
        self.state = engine.state
        rng = random.Random(f"ruine/{getattr(self.state.map, 'seed', 0)}/{tile_id}")
        self.gold = rng.randint(*gc.RUIN_GOLD)
        self.materials = {
            name: rng.randint(*gc.RUIN_MATERIALS)
            for name in sorted(rng.sample(("wood", "stone", "iron"), 2))
        }
        self.science = rng.randint(*gc.RUIN_SCIENCE)
        # Tirage sans remise selon les poids : le premier qui convient l'emporte
        self.order = sorted(
            gc.RUIN_REWARD_WEIGHTS,
            key=lambda kind: -rng.random() ** (1 / gc.RUIN_REWARD_WEIGHTS[kind]),
        )

    def room(self, resource: str) -> int:
        """Ce que le royaume peut encore garder de cette ressource."""
        network = self.engine.paying_network(self.tile_id, self.kingdom_id)
        if network is None:  # sans ville, la bourse est bornée comme le serait une première ville
            limit = gc.CITY_GOLD_STORAGE if resource == "gold" else gc.CITY_STORAGE
            return max(0, int(limit - self.state.player_resources[self.kingdom_id][resource]))
        return max(0, int(network.capacity(resource) - network[resource]))

    def receive(self, resource: str, amount: int) -> None:
        if not amount:
            return
        network = self.engine.paying_network(self.tile_id, self.kingdom_id)
        if network is None:
            self.state.player_resources[self.kingdom_id][resource] += amount
        else:
            network.deposit(resource, amount)

    def hidden_around(self) -> int:
        """Masque des tuiles des environs que le royaume n'a pas découvertes."""
        known = (
            self.state.discovered if self.kingdom_id == self.state.current_player
            else self.state.kingdom_discovered.get(self.kingdom_id, 0)
        )
        around = hop_distances(self.state.map, [self.tile_id], limit=gc.RUIN_MAP_RADIUS)
        return sum(1 << t for t in around) & ~known

    def shelter(self) -> Optional[int]:
        """Tuile voisine où une recrue peut attendre."""
        tiles = self.state.map.tiles
        closed = {
            t for c in self.state.cities if c.owner != self.kingdom_id for t in c.tile_ids
        }
        return next((
            t for t in hop_distances(self.state.map, [self.tile_id], limit=2)
            if t != self.tile_id and not tiles[t].is_water() and not tiles[t].has_units()
            and t not in closed and t not in self.state.ruins
        ), None)

    def fits(self, kind: str) -> bool:
        """La récompense peut être reçue en entier."""
        unit = self.unit
        if kind == GOLD:
            return self.room("gold") >= self.gold
        if kind == MATERIALS_FOUND:
            return all(self.room(name) >= amount for name, amount in self.materials.items())
        if kind == SCIENCE:
            return not self.state.get_kingdom(self.kingdom_id).researched.issuperset(TECH_TREE)
        if kind == MAP:
            return bool(self.hidden_around())
        if kind == RECRUIT:
            return self.shelter() is not None
        if kind == HEAL:
            return unit is not None and unit.hp < unit.BASE_HP
        return unit is not None and unit.hp > 1  # éboulement

    def grant(self) -> tuple:
        """Donne la première récompense qui convient.

        Returns:
            (sorte, texte pour le joueur)
        """
        kind = next((kind for kind in self.order if self.fits(kind)), GOLD)
        return kind, getattr(self, f"_{kind}")()

    def _gold(self) -> str:
        amount = min(self.gold, self.room("gold"))
        self.receive("gold", amount)
        lost = f", {self.gold - amount} de plus perdus, coffres pleins" if amount < self.gold else ""
        return f"un trésor de {amount} or{lost}"

    def _materials(self) -> str:
        for name, amount in self.materials.items():
            self.receive(name, amount)
        found = " et ".join(f"{a} {_RESOURCE_NAMES[n]}" for n, a in self.materials.items())
        return f"des matériaux : {found}"

    def _science(self) -> str:
        kingdom = self.state.get_kingdom(self.kingdom_id)
        kingdom.research_progress += self.science
        later = "" if kingdom.current_research else ", gardés pour votre prochaine recherche"
        return f"d'anciennes tablettes : +{self.science} science{later}"

    def _map(self) -> str:
        self.engine.reveal(self.kingdom_id, self.hidden_around())
        return "une vieille carte : les environs sont découverts"

    def _recruit(self) -> str:
        self.engine.spawn_unit(UnitType.SOLDIER, self.shelter(), self.kingdom_id)
        return "des survivants : un soldat rejoint vos rangs"

    def _heal(self) -> str:
        self.unit.hp = self.unit.BASE_HP
        return "une source d'eau pure : votre unité est entièrement soignée"

    def _collapse(self) -> str:
        damage = min(self.unit.BASE_HP * gc.RUIN_COLLAPSE_DAMAGE, self.unit.hp - 1)
        self.unit.hp -= damage
        gold = min(gc.RUIN_COLLAPSE_GOLD, self.room("gold"))
        self.receive("gold", gold)
        found = f", mais on en retire {gold} or" if gold else ""
        return f"un éboulement : votre unité perd {round(damage)} PV{found}"


def claim(engine, kingdom_id: int, tile_id: int, unit=None) -> Optional[str]:
    """Fouille la ruine d'une tuile pour un royaume, qui doit pouvoir le faire.

    Args:
        unit: celle qui fouille, None quand ce sont des bâtisseurs.

    Returns:
        La sorte de récompense reçue, None s'il n'y avait rien à fouiller.
    """
    if engine.ruin_error(tile_id, kingdom_id) is not None:
        return None
    ruin = engine.state.ruins[tile_id]
    ruin.explorer = kingdom_id
    ruin.seen.add(kingdom_id)
    kind, text = _Find(engine, kingdom_id, tile_id, unit).grant()
    who = "Ruines fouillées" if unit is not None else "Vos bâtisseurs fouillent la ruine"
    engine.diplomacy.tell(kingdom_id, f"{who} : {text}", "danger" if kind == COLLAPSE else "success")
    return kind
