"""Author : Victor (whole file)"""

import random
from typing import TYPE_CHECKING, Optional, Set, Dict


from world.biome import Biome
from world.map import Map
from world.resources import Resource
from config import GameConfig as gc
from world.tile import Tile
from world.technology import kingdom_effect

if TYPE_CHECKING:
    from core.game_state import GameState

# Effets technologiques par bâtiment : clé d'effet -> (nom du bâtiment, ressource)
BUILDING_TECH_BONUSES = {
    "farm_food_bonus": ("Ferme", "food"),
    "sawmill_wood_bonus": ("Scierie", "wood"),
    "mine_stone_bonus": ("Mine", "stone"),
}


class City:
    """
    Représente une ville sur la carte.

    Une ville possède un ensemble de tuiles adjacentes et produit des ressources
    chaque tour en fonction des tuiles qu'elle contrôle.

    Attributes:
        id (int): Identifiant unique de la ville.
        name (str): Nom de la ville.
        owner (int): ID du joueur propriétaire de la ville.
        tile_ids (Set[int]): Ensemble des IDs des tuiles contrôlées par la ville.
        center_tile_id (int): ID de la tuile centrale où se trouve la ville.
        production (Dict[str, float]): Production de ressources au tour courant.
        stock (Dict[str, float]): Inventaire de la ville.
        warehouse (int): Niveau de l'entrepôt, 0 sans entrepôt.
        reserves (Dict[str, int]): Minimum de chaque ressource à ne pas convertir en or, si le
            royaume en a choisi un. Par défaut, la ville ne convertit que ce qui déborde.
        converted (int): Unités déjà converties en vue de la prochaine pièce d'or.
    """

    _next_id = 0

    def __init__(self, name: str, owner: int, center_tile_id: int, state: "GameState"):
        self.id = City._next_id
        City._next_id += 1

        self.name = name
        self.owner = owner
        self.center_tile_id = center_tile_id
        self.tile_ids: Set[int] = {center_tile_id}
        self.state = state
        self.population = 1  # population initiale de la ville
        self.constructions = (
            set()
        )  # constructions présentes dans la ville (ex: "farm", "mine", etc.)
        self.growth = 0.0  # tours d'excédent alimentaire accumulés vers le prochain habitant
        self.age = 0  # nombre de tours depuis la fondation de la ville

        # Production de ressources par tour
        self.production: Dict[str, int] = dict(gc.CITY_BASE_PRODUCTION)
        self.stock: Dict[str, float] = dict.fromkeys(gc.CITY_BASE_PRODUCTION, 0)
        self.warehouse = 0
        self.reserves: Dict[str, int] = {}
        self.converted = 0

    def capacity(self, resource: str) -> int:
        """Quantité d'une ressource que la ville peut garder d'un tour à l'autre."""
        if resource == "gold":
            return gc.CITY_GOLD_STORAGE + gc.WAREHOUSE_GOLD_STORAGE[self.warehouse]
        return gc.CITY_STORAGE + gc.WAREHOUSE_STORAGE[self.warehouse]

    def reserve(self, resource: str) -> int:
        """Quantité d'une ressource en dessous de laquelle la ville ne la convertit pas."""
        capacity = self.capacity(resource)
        return min(capacity, self.reserves.get(resource, capacity))

    def set_reserve(self, resource: str, amount: int) -> None:
        """Choisit le minimum à garder ; toute la capacité revient au réglage par défaut."""
        if amount >= self.capacity(resource):
            self.reserves.pop(resource, None)
        else:
            self.reserves[resource] = max(0, amount)

    @property
    def conversion_limit(self) -> int:
        """Unités de ressources que les habitants peuvent transformer en or par tour."""
        return self.population * gc.CITY_CONVERSION_PER_INHABITANT

    def convert_surplus(self) -> int:
        """Transforme en or les ressources au-delà des minimums, les plus abondantes d'abord.

        Returns:
            L'or gagné. Un reste inférieur à une pièce compte pour le tour suivant.
        """
        surplus = {
            resource: int(amount - self.reserve(resource))
            for resource, amount in self.stock.items() if resource != "gold"
        }
        for _ in range(self.conversion_limit):
            resource = max(surplus, key=surplus.get)
            if surplus[resource] <= 0:
                break
            surplus[resource] -= 1
            self.stock[resource] -= 1
            self.converted += 1
        gold, self.converted = divmod(self.converted, gc.CITY_CONVERSION_RATE)
        self.stock["gold"] += gold
        return gold

    @property
    def warehouse_cost(self) -> Optional[Dict[str, int]]:
        """Prix du prochain niveau de l'entrepôt, None au niveau maximal."""
        if self.warehouse >= len(gc.WAREHOUSE_COSTS):
            return None
        return gc.WAREHOUSE_COSTS[self.warehouse]

    def can_pay(self, cost: Dict[str, int]) -> bool:
        """Indique si l'inventaire de la ville couvre un coût."""
        return all(self.stock[resource] >= amount for resource, amount in cost.items())

    def pay(self, cost: Dict[str, int]) -> None:
        """Débite un coût déjà validé par can_pay()."""
        for resource, amount in cost.items():
            self.stock[resource] -= amount

    def _add_tile(self, tile_id: int):
        """
        Ajoute une tuile au territoire de la ville.

        Args:
            tile_id (int): ID de la tuile à ajouter
        """
        self.tile_ids.add(tile_id)

    def expend_territory(self, game_state: "GameState") -> Optional[int]:
        """
        Étend le territoire de la ville en ajoutant une tuile voisine au hasard.

        Args:
            game_map (Map): La carte du jeu pour accéder aux tuiles
        """
        # les tuiles candidates sont les tuiles voisines des tuiles déjà contrôlées
        candidate_tiles = set()
        # bfs depuis la tuile centrale en stockant les disances pour ne pas dépasser le rayon d'extension
        visited = set()
        queue = [(self.center_tile_id, 0)]
        while queue:
            current_tile_id, distance = queue.pop(0)
            if distance >= gc.CITY_EXTENSION_RADIUS:
                continue
            visited.add(current_tile_id)
            current_tile = game_state.map.tiles[current_tile_id]
            for neighbor_id in current_tile.neighbors:
                # vérifier que la tuile voisine n'appartient pas à une autre ville
                # vérifier que la tuile voisine n'est pas de l'eau et n'appartient pas déjà à la ville
                if (
                    (neighbor_id not in visited)
                    and (current_tile_id in self.tile_ids)
                    and (game_state.map.tiles[neighbor_id].biome != Biome.WATER)
                ):
                    queue.append((neighbor_id, distance + 1))
                    if self._get_city_owning_tile(neighbor_id) is not None:
                        continue
                    if neighbor_id not in self.tile_ids:
                        candidate_tiles.add((neighbor_id, distance + 1))
        # les tuiles ont une probabilité d'être choisies en fonction de leur éloignement à la tuile centrale (plus c'est proche, plus c'est probable)
        print(f"City {self.name} candidates for expansion: {candidate_tiles}")
        if not candidate_tiles:
            return  # pas de tuiles candidates, on ne peut pas étendre
        # on choisit une tuile aléatoire parmi les tuiles selon une loi de probabilité décroissante avec la distance
        total_weight = sum(1 / (distance + 1) for _, distance in candidate_tiles)
        pick = random.uniform(0, total_weight)
        current = 0
        for tile_id, distance in candidate_tiles:
            weight = 1 / (distance + 1)
            current += weight
            if current > pick:
                self._add_tile(tile_id)
                return tile_id

    def remove_tile(self, tile_id: int) -> bool:
        """
        Retire une tuile du territoire de la ville.

        Args:
            tile_id (int): ID de la tuile à retirer

        Returns:
            bool: True si la tuile a été retirée, False si elle n'était pas dans le territoire
        """
        if tile_id in self.tile_ids and tile_id != self.center_tile_id:
            self.tile_ids.discard(tile_id)
            return True
        return False

    def calculate_production(self, game_map):
        """
        Calcule la production de ressources de la ville en fonction des tuiles qu'elle contrôle.

        La production dépend des ressources présentes sur chaque tuile, puis de la
        population : au-delà du premier, les habitants rapportent de l'or (impôts) et
        augmentent la récolte de matériaux. La nourriture n'en dépend pas, sans quoi la
        croissance s'entretiendrait elle-même sans limite.

        Args:
            game_map (Map): La carte du jeu pour accéder aux tuiles
        """
        # Réinitialiser la production
        self.production = dict(gc.CITY_BASE_PRODUCTION)

        # Calculer la production pour chaque tuile
        for tile_id in self.tile_ids:
            if tile_id not in game_map.tiles:
                continue

            tile: Tile = game_map.tiles[tile_id]
            resource = tile.resource

            # Mapping des ressources vers les catégories de production
            if resource == Resource.NONE:
                pass  # rien à récolter, mais un bâtiment peut quand même produire
            elif resource.name.startswith("FOOD"):
                level = int(resource.name[-1])
                self.production["food"] += level
            elif resource.name.startswith("WOOD"):
                level = int(resource.name[-1])
                self.production["wood"] += level
            elif resource.name.startswith("STONE"):
                level = int(resource.name[-1])
                self.production["stone"] += level
            elif resource.name.startswith("IRON"):
                level = int(resource.name[-1])
                self.production["iron"] += level
            elif resource.name.startswith("GOLD"):
                level = int(resource.name[-1])
                self.production["gold"] += level

            if tile.constructions:
                for cstrt in tile.constructions:
                    for rss, boost in cstrt.boost.items():
                        # "movement" et "science" ne sont pas des ressources stockées
                        if rss in self.production:
                            self.production[rss] += boost

        # Bonus technologiques du royaume
        built = [construction.name for construction in self.get_constructions(game_map)]
        for key, (name, rss) in BUILDING_TECH_BONUSES.items():
            self.production[rss] += built.count(name) * self._tech_effect(key)
        self.production["gold"] += self._tech_effect("city_gold_bonus")

        extra_inhabitants = self.population - 1
        self.production["gold"] += extra_inhabitants // gc.CITY_INHABITANTS_PER_TAX_GOLD
        for rss in ("wood", "stone", "iron"):
            self.production[rss] += int(
                self.production[rss] * extra_inhabitants * gc.CITY_MATERIALS_PER_INHABITANT
            )

    def _tech_effect(self, key: str, default: float = 0) -> float:
        """Effet technologique dont bénéficie la ville (voir world/technology.py)."""
        return kingdom_effect(self.state, self.owner, key, default)

    @property
    def food_consumption(self) -> int:
        """Nourriture consommée par la ville à chaque tour."""
        return self.population * gc.CITY_FOOD_PER_INHABITANT

    def update_population(self, famine: bool) -> int:
        """
        Fait évoluer la population selon l'excédent alimentaire du tour.

        Args:
            famine: True si l'inventaire de la ville n'a pas suffi à la nourrir. Déficitaire,
                elle perd alors un habitant (jamais le dernier) ; elle ne croît pas.

        Returns:
            int: variation de population (-1, 0 ou 1)
        """
        surplus = self.production["food"] - self.food_consumption

        if famine:
            self.growth = 0.0
            if surplus < 0 and self.population > 1:
                self.population -= 1
                return -1
            return 0

        if surplus / self.population <= gc.CITY_GROWTH_SURPLUS_THRESHOLD:
            self.growth = 0.0
            return 0

        self.growth += self._tech_effect("growth_bonus", 1)
        if self.growth < gc.CITY_GROWTH_TURNS:
            return 0
        self.growth = 0.0
        self.population += 1
        return 1

    def get_constructions(self, game_map) -> list:
        """Retourne toutes les constructions bâties sur le territoire de la ville."""
        return [
            construction
            for tile_id in self.tile_ids
            if tile_id in game_map.tiles
            for construction in game_map.tiles[tile_id].constructions
        ]

    def get_constructions_upkeep(self, game_map) -> int:
        """Retourne l'entretien (or par tour) des constructions de la ville."""
        return sum(c.UPKEEP for c in self.get_constructions(game_map))

    def get_visibility_mask(self, game_map) -> int:
        """
        Calcule le masque de visibilité de la ville (tuiles visibles).

        Une ville voit toutes ses tuiles et leurs voisines immédiates.

        Args:
            game_map (Map): La carte du jeu

        Returns:
            int: Masque de bits représentant les tuiles visibles
        """
        mask = 0

        for tile_id in self.tile_ids:
            if tile_id not in game_map.tiles:
                continue

            # La ville voit sa propre tuile
            mask |= 1 << tile_id

            # Et les tuiles voisines
            tile = game_map.tiles[tile_id]
            for neighbor_id in tile.neighbors:
                mask |= 1 << neighbor_id

        return mask

    def __repr__(self):
        """Représentation textuelle de la ville"""
        return f"City(id={self.id}, name='{self.name}', owner={self.owner}, tiles={len(self.tile_ids)}, production={self.production})"

    def _get_city_owning_tile(self, tile_id: int):
        """Retourne la ville dont tile_id fait partie du territoire, ou None."""
        for city in self.state.cities:
            if tile_id in city.tile_ids:
                return city
        return None
