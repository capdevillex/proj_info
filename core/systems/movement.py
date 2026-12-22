"""
Module de gestion du mouvement des unités - AMÉLIORÉ AVEC DIJKSTRA.

Gère :
- Calcul des chemins optimaux avec coûts de déplacement variables (Dijkstra)
- Pénalités de mouvement basées sur le biome (montagne, forêt, etc.)
- Détermination des zones accessibles pour une unité
- Validation et exécution des mouvements
"""

import heapq
from collections import deque
from typing import Optional

from world.unit import Unit, UnitType, Soldier, Cavalry, Colon, Baby, Archer, Plane, Boat
from core.game_state import GameState
from world.unit import Unit, UnitType
from world.map import Map
from world.tile import Tile
from world.biome import Biome
from world.technology import kingdom_effect


class Movement:
    """
    Système centralisé de gestion des mouvements d'unités.

    Utilise l'algorithme de Dijkstra pour respecter les coûts de déplacement variables.
    Supporte les pénalités de terrain (montagne coûte plus cher que plaine, etc.)
    """

    # Dictionnaire des coûts de mouvement par biome
    # Un coût de 1.0 = 1 point de mouvement normal
    # Un coût de 2.0 = terrain difficile (coûte 2 points)
    TERRAIN_COSTS = {
        Biome.BLANK: 1.0,  # Plaine vide = normal
        Biome.PLAIN: 1.0,  # Plaine = normal
        Biome.FOREST: 1.5,  # Forêt = un peu difficile
        Biome.MOUNTAIN: 2.0,  # Montagne = très difficile (coûte 2x)
        Biome.DESERT: 1.2,  # Désert = légèrement difficile
        Biome.WATER: float("inf"),  # Eau = non traversable par défaut
    }

    # Une route divise le coût d'entrée sur sa tuile
    ROAD_COST_DIVISOR = 2

    # Modifiants de coût spécifiques à chaque type d'unité
    # La cavalerie est rapide, les colons sont lents en montagne
    UNIT_TERRAIN_MODIFIERS = {
        UnitType.SOLDIER: {},  # Pas de modifiant spécial
        UnitType.CAVALRY: {  # La cavalerie adore les plaines
            Biome.PLAIN: 0.8,  # Plus rapide en plaine
            Biome.FOREST: 1.8,  # Très lente en forêt
            Biome.MOUNTAIN: 2.5,  # Très difficile en montagne
        },
        UnitType.ARCHER: {},  # Pareil que soldat
        UnitType.COLON: {  # Le colon traverse tout mais lentement
            Biome.MOUNTAIN: 1,
            Biome.FOREST: 1,
            Biome.WATER: 1,
            Biome.DESERT: 1,
        },
        UnitType.BABY: {},  # Pareil que soldat
        UnitType.PLANE: {
            Biome.MOUNTAIN: 1,
            Biome.FOREST: 1,
            Biome.WATER: 1,
            Biome.DESERT: 1,},

        UnitType.ARTILLERY: {  # Lourde : peine hors des plaines et des routes
            Biome.FOREST: 2,
            Biome.MOUNTAIN: 3,
        },

        UnitType.MERCHANT: {  # Embarque pour rejoindre les villes d'outre-mer
            Biome.WATER: 1.5,
        },

        UnitType.BOAT: {  # Le bateau ne traverse que l'eau
            Biome.WATER: 1,
            Biome.BLANK: float("inf"),
            Biome.PLAIN: float("inf"),
            Biome.FOREST: float("inf"),
            Biome.MOUNTAIN: float("inf"),
            Biome.DESERT: float("inf"),
        },

            }
    @staticmethod
    def get_movement_cost(biome: Biome, unit_type: UnitType) -> float:
        """
        Calcule le coût de mouvement pour une tuile donnée et un type d'unité.

        Args:
            biome: Type de biome de la tuile
            unit_type: Type d'unité se déplaçant

        Returns:
            float: Coût en points de mouvement (1.0 = normal, 2.0 = 2x plus cher)

        Author : Xavier
        """
        # Coût de base du biome
        base_cost = Movement.TERRAIN_COSTS.get(biome, 1.0)

        # Appliquer le modifiant de l'unité si disponible
        modifiers = Movement.UNIT_TERRAIN_MODIFIERS.get(unit_type, {})
        if biome in modifiers:
            return modifiers[biome]

        return base_cost

    @staticmethod
    def has_road(tile: Tile) -> bool:
        """Indique si une route est construite sur la tuile."""
        for construction in tile.constructions:  # appelé très souvent : plus rapide que any()
            if construction.name == "Route":
                return True
        return False

    @staticmethod
    def get_tile_cost(tile: Tile, unit_type: UnitType) -> float:
        """Coût d'entrée sur une tuile : coût du terrain, réduit s'il y a une route."""
        cost = Movement.get_movement_cost(tile.biome, unit_type)
        if Movement.has_road(tile):
            cost /= Movement.ROAD_COST_DIVISOR
        return cost

    @staticmethod
    def is_enemy_occupied(tile: Tile, owner: int) -> bool:
        """Indique si la tuile est tenue par une unité d'un autre royaume que `owner`."""
        return any(unit.owner != owner for unit in tile.units)

    @staticmethod
    def dijkstra_reachable(
        map_: Map, start_tile_id: int, max_movement: float, unit_type: UnitType,
        owner: Optional[int] = None,
    ) -> dict:
        """
        Utilise Dijkstra pour calculer toutes les tuiles accessibles avec des coûts variables.

        Retourne aussi la distance de mouvement consommée pour atteindre chaque tuile.

        Args:
            map_: L'objet Map
            start_tile_id: ID de la tuile de départ
            max_movement: Points de mouvement disponibles
            unit_type: Type d'unité pour calculer les coûts
            owner: Royaume de l'unité ; s'il est donné, les tuiles tenues par un
                ennemi sont infranchissables (celles des alliés restent traversables)

        Returns:
            dict: {tile_id: mouvement_consommé}

        Author : Xavier
        """
        return Movement._dijkstra(map_, start_tile_id, max_movement, unit_type, owner)[0]

    @staticmethod
    def _dijkstra(
        map_: Map, start_tile_id: int, max_movement: float, unit_type: UnitType,
        owner: Optional[int] = None,
    ) -> tuple:
        """
        Cœur de Dijkstra, commun aux tuiles accessibles et à la recherche de chemin.

        Returns:
            tuple: ({tile_id: mouvement_consommé}, {tile_id: tuile précédente}),
                limités aux tuiles dont le coût ne dépasse pas max_movement
        """
        #heap = [(coût_total, tile_id)]
        heap = [(0, start_tile_id)]
        distances = {start_tile_id: 0}
        previous = {}
        visited = set()
        # Coûts sans route, relevés une fois : la boucle passe des milliers de fois ici par tour
        terrain_costs = {biome: Movement.get_movement_cost(biome, unit_type) for biome in Biome}

        while heap:
            current_cost, current_tile_id = heapq.heappop(heap)

            # Si déjà visité, skip
            if current_tile_id in visited:
                continue
            visited.add(current_tile_id)

            # Vérifier les voisins
            current_tile = map_.tiles[current_tile_id]
            for neighbor_tile_id in current_tile.neighbors:
                if neighbor_tile_id in visited:
                    continue

                neighbor_tile = map_.tiles[neighbor_tile_id]

                if (
                    owner is not None
                    and neighbor_tile.units
                    and Movement.is_enemy_occupied(neighbor_tile, owner)
                ):
                    continue

                # Calcul du coût pour se déplacer vers ce voisin
                if neighbor_tile.constructions:
                    terrain_cost = Movement.get_tile_cost(neighbor_tile, unit_type)
                else:
                    terrain_cost = terrain_costs[neighbor_tile.biome]

                # Si le terrain est intraversable, skip
                if terrain_cost == float("inf"):
                    continue

                new_cost = current_cost + terrain_cost

                # Si on dépasse le mouvement max, on arrête cette branche
                if new_cost > max_movement:
                    continue

                # Si on a trouvé un chemin meilleur, on l'ajoute
                if neighbor_tile_id not in distances or new_cost < distances[neighbor_tile_id]:
                    distances[neighbor_tile_id] = new_cost
                    previous[neighbor_tile_id] = current_tile_id
                    heapq.heappush(heap, (new_cost, neighbor_tile_id))

        return distances, previous

    @staticmethod
    def get_reachable_tiles_fly(game_state: GameState, unit: Unit) -> set:
        """
        Récupère les tuiles accessibles pour une unité volante.
        Utilise la distance de Manhattan — ignore le terrain et les obstacles.

        Author : Xavier
        """
        map_ = game_state.map
        origin_tile = map_.tiles[unit.tile_id]
        ox, oy = origin_tile.center
        max_distance = unit.MAX_DISTANCE + kingdom_effect(game_state, unit.owner, "movement_bonus")

        reachable = set()

        for tile_id, tile in map_.tiles.items():
            if tile_id == unit.tile_id:
                continue

            # Distance de Manhattan basée sur les coordonnées du centre des tuiles
            dx = abs(tile.center[0] - ox)
            dy = abs(tile.center[1] - oy)
            manhattan = (dx + dy)/6

            if manhattan > max_distance:
                continue

            # Pas d'atterrissage sur une tuile occupée
            if tile.has_units():
                continue

            reachable.add(tile_id)

        return reachable

    @staticmethod
    def get_reachable_tiles(game_state: GameState, unit: Unit) -> set:
        """
        Récupère toutes les tuiles accessibles pour une unité donnée.

        Utilise maintenant Dijkstra pour respecter les coûts de terrain !

        Args:
            map_: L'objet Map
            unit: L'unité à vérifier

        Returns:
            set: IDs des tuiles accessibles

        Author : Xavier
        """
        map_ = game_state.map
        if not unit.can_move():
            return set()

        # Utiliser Dijkstra au lieu du BFS simple
        if unit.FLY :
            return Movement.get_reachable_tiles_fly(game_state,unit)
        else:
            max_distance = unit.max_distance + kingdom_effect(game_state, unit.owner, "movement_bonus")

            distances = Movement.dijkstra_reachable(
                map_, unit.tile_id, max_distance, unit.unit_type, unit.owner
            )

            # Retourner toutes les tuiles accessibles
            reachable = set()
            for tile_id, movement_cost in distances.items():
                # On exclut la tuile de départ (distance > 0)
                if movement_cost == 0:
                    continue

                # La terra incognita affichée est celle du joueur : elle ne borne pas les IA
                if (
                    game_state.use_ti
                    and unit.owner == game_state.current_player
                    and not (game_state.discovered & (1 << tile_id))
                ):
                        continue

                # On ne dépasse pas le mouvement max
                if movement_cost > max_distance:
                    continue

                tile = map_.tiles[tile_id]

                # On ne peut pas aller sur une tuile avec une unité
                if tile.has_units():
                    continue

                # On respecte l'affinité avec la terre et avec l'eau
                if not unit.land_affinity and not tile.is_water():
                    continue
                if not unit.water_affinity and tile.is_water():
                    continue

                reachable.add(tile_id)

        return reachable


    #Pour animations
    @staticmethod
    def get_path_to_tile(map_: Map, unit: Unit, target_tile_id: int) -> list:
        """
        Calcule le chemin le moins coûteux pour aller d'une unité à une tuile cible.

        Suit les mêmes règles que get_reachable_tiles (coûts de terrain, ennemis
        infranchissables), mais sans limite de portée : le chemin peut demander
        plusieurs tours. Une unité volante ignore les ennemis survolés.

        Args:
            map_: L'objet Map
            unit: L'unité qui se déplace
            target_tile_id: ID de la tuile cible

        Returns:
            list: Liste des IDs des tuiles du chemin [start, ..., target]
                  ou liste vide si pas de chemin

        Author : Xavier
        """
        if not unit.can_move():
            return []

        return Movement.get_path_between(map_, unit, unit.tile_id, target_tile_id)

    @staticmethod
    def get_path_between(
        map_: Map, unit: Unit, start_tile_id: int, target_tile_id: int,
        max_movement: float = float("inf"),
    ) -> list:
        """Comme get_path_to_tile, depuis une tuile quelconque et même si l'unité a déjà bougé."""
        owner = None if unit.FLY else unit.owner
        distances, previous = Movement._dijkstra(
            map_, start_tile_id, max_movement, unit.unit_type, owner
        )
        if target_tile_id not in distances:
            return []  # Pas de chemin trouvé

        # Remonter les prédécesseurs depuis la cible
        path = [target_tile_id]
        while path[-1] != start_tile_id:
            path.append(previous[path[-1]])
        path.reverse()
        return path

    @staticmethod
    def calculate_movement_cost_to_tile(map_: Map, unit: Unit, target_tile_id: int) -> float:
        """
        Calcule le coût total en points de mouvement pour atteindre une tuile cible.

        Utilise le chemin optimal.

        Args:
            map_: L'objet Map
            unit: L'unité
            target_tile_id: ID de la tuile cible

        Returns:
            float: Coût en points de mouvement, ou -1 si pas accessible

        Author : Xavier
        """
        distances = Movement.dijkstra_reachable(
            map_, unit.tile_id, unit.max_distance, unit.unit_type, unit.owner
        )

        if target_tile_id in distances:
            return distances[target_tile_id]
        return -1


    @staticmethod
    def get_attackable_tiles(map_: Map, unit: Unit) -> set:
        """
        Author : Xavier
        """
        if unit.ATTACK_RANGE == 0:
            return set()

        attackable = set()

        # BFS par nombre de cases (hops), pas par coût de terrain
        visited = {unit.tile_id}
        frontier = {unit.tile_id}

        for _ in range(unit.ATTACK_RANGE):
            next_frontier = set()
            for tile_id in frontier:
                tile = map_.tiles[tile_id]
                for neighbor_id in tile.neighbors:
                    if neighbor_id not in visited:
                        visited.add(neighbor_id)
                        next_frontier.add(neighbor_id)
            frontier = next_frontier

        # Parmi toutes les cases à portée, garder celles avec une unité ennemie
        for tile_id in visited:
            if tile_id == unit.tile_id:
                continue
            tile = map_.tiles[tile_id]
            if tile.has_units():
                for enemy in tile.units:
                    if enemy.owner != unit.owner:
                        attackable.add(tile_id)
                        break

        return attackable

    @staticmethod
    def get_tiles_in_range(map_: Map, tile_id: int, range_: int) -> set:
        """
        Récupère toutes les tuiles dans un certain rayon autour d'une tuile.
        Utile pour calculer les zones d'effet ou les portées d'attaque.

        Args:
            map_: L'objet Map
            tile_id: ID de la tuile centrale
            range_: Portée (distance max)

        Returns:
            set: IDs des tuiles dans le rayon

        Author : Xavier
        """
        tiles_in_range = set()
        queue = deque([(tile_id, 0)])
        visited = {tile_id}

        while queue:
            current_tile_id, current_distance = queue.popleft()

            if current_distance > 0:  # Exclure la tuile de départ
                tiles_in_range.add(current_tile_id)

            if current_distance < range_:
                current_tile = map_.tiles[current_tile_id]
                for neighbor_tile_id in current_tile.neighbors:
                    if neighbor_tile_id not in visited:
                        visited.add(neighbor_tile_id)
                        queue.append((neighbor_tile_id, current_distance + 1))

        return tiles_in_range

    @staticmethod
    def execute_move(state: GameState, unit: Unit, target_tile_id):
        """
        EXÉCUTE le mouvement d'une unité.

        Étapes :
        1. Vérifier que l'unité peut bouger
        2. Vérifier que la tuile cible est accessible
        3. Retirer l'unité de son ancienne tuile
        4. Ajouter l'unité à la nouvelle tuile
        5. Marquer l'unité comme ayant bougé

        Args:
            state: L'objet GameState
            unit: L'unité à déplacer
            target_tile_id: ID de la tuile de destination

        Returns:
            bool: True si le mouvement a réussi, False sinon

        Author : Xavier
        """
        map_ = state.map

        # Vérifier que l'unité peut bouger
        if not unit.can_move():
            print(f"❌ L'unité {unit.id} ne peut pas bouger ce tour")
            return False

        # Vérifier que la nouvelle tuile est accessible
        if target_tile_id not in Movement.get_reachable_tiles(state, unit):
            print(f"❌ La tuile {target_tile_id} n'est pas accessible pour l'unité {unit.id}")
            return False

        # Retirer de l'ancienne tuile
        old_tile = map_.tiles[unit.tile_id]
        old_tile.remove_unit(unit)

        # Ajouter à la nouvelle tuile
        new_tile = map_.tiles[target_tile_id]
        new_tile.add_unit(unit)

        # Marquer comme ayant bougé
        unit.move_to_tile(target_tile_id)

        return True
