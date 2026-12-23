"""
Module de logistique : ravitaillement des unités et attrition.

Le ravitaillement part des tuiles des villes d'un royaume et de ses alliés, se prolonge le long
des routes qui leur sont reliées, et rayonne de quelques tuiles autour de ce
réseau. Une unité dépendante du ravitaillement qui reste trop longtemps en dehors perd des PV.
"""

from collections import deque

from core.game_state import GameState
from core.relations import are_allied
from core.systems.movement import Movement
from world.technology import kingdom_effect
from world.unit import Unit


class Logistics:
    """Système de ravitaillement, sans état propre : le compteur est porté par l'unité."""

    # Portée du ravitaillement, en tuiles, autour des villes et de leurs routes
    SUPPLY_RANGE = 3
    # Nombre de tours tolérés hors ravitaillement avant de perdre des PV
    GRACE_TURNS = 3
    # Part des PV maximums perdue à chaque tour au-delà du délai de grâce
    ATTRITION_RATIO = 0.10

    @staticmethod
    def get_supplied_tiles(state: GameState, kingdom_id: int) -> set[int]:
        """
        Calcule les tuiles ravitaillées d'un royaume.

        Returns:
            set: IDs des tuiles ravitaillées, vide si le royaume n'a pas de ville
        """
        return set(Logistics.supplying_cities(state, kingdom_id))

    @staticmethod
    def supplying_cities(state: GameState, kingdom_id: int) -> dict:
        """Tuiles ravitaillées d'un royaume, et la ville la plus proche dont chacune dépend."""
        tiles = state.map.tiles
        supplied = {
            tile_id: city
            for city in state.cities
            if city.owner == kingdom_id or are_allied(state, kingdom_id, city.owner)
            for tile_id in city.tile_ids
            if tile_id in tiles
        }

        # Réseau : les routes reliées aux villes, de proche en proche
        queue = deque(supplied)
        while queue:
            current = queue.popleft()
            for neighbor_id in tiles[current].neighbors:
                if neighbor_id not in supplied and Movement.has_road(tiles[neighbor_id]):
                    supplied[neighbor_id] = supplied[current]
                    queue.append(neighbor_id)

        # Rayonnement autour du réseau
        frontier = list(supplied)
        radius = Logistics.SUPPLY_RANGE + int(kingdom_effect(state, kingdom_id, "supply_range_bonus"))
        for _ in range(radius):
            reached = []
            for tile_id in frontier:
                for neighbor_id in tiles[tile_id].neighbors:
                    if neighbor_id not in supplied:
                        supplied[neighbor_id] = supplied[tile_id]
                        reached.append(neighbor_id)
            frontier = reached

        return supplied

    @staticmethod
    def is_supplied(state: GameState, unit: Unit) -> bool:
        """
        Indique si une unité échappe à l'attrition.

        Les colons et les unités volantes sont autonomes.
        Les royaumes sans ville sont aussi exemptés.
        """
        if Logistics.is_exempt(state, unit):
            return True
        return unit.tile_id in Logistics.get_supplied_tiles(state, unit.owner)

    @staticmethod
    def update(state: GameState) -> list[Unit]:
        """
        Fait passer un tour de logistique à toutes les unités.

        Met à jour leur compteur de tours hors ravitaillement et leur retire des
        PV une fois le délai de grâce écoulé.

        Returns:
            list: Unités mortes d'attrition ; à l'appelant de les retirer du jeu
        """
        supplied_by_kingdom = {}  # un seul calcul par royaume
        dead = []

        for unit in state.units:
            if not Logistics.is_exempt(state, unit):
                if unit.owner not in supplied_by_kingdom:
                    supplied_by_kingdom[unit.owner] = Logistics.get_supplied_tiles(
                        state, unit.owner
                    )
                supplied = unit.tile_id in supplied_by_kingdom[unit.owner]
            else:
                supplied = True

            if supplied:
                unit.turns_without_supply = 0
                continue

            unit.turns_without_supply += 1
            roster = getattr(state, "roster", None)  # vivres qu'ajoute un chef
            grace = Logistics.GRACE_TURNS + (roster.unit_bonus(unit, "grace") if roster else 0)
            if unit.turns_without_supply > grace:
                unit.hp -= unit.BASE_HP * Logistics.ATTRITION_RATIO
                if unit.hp <= 0:
                    dead.append(unit)

        return dead

    @staticmethod
    def is_exempt(state: GameState, unit: Unit) -> bool:
        """Unité volante ou autonome, ou royaume qui n'a aucune ville pour la ravitailler."""
        return unit.FLY or unit.SELF_SUPPLIED or not any(city.owner == unit.owner for city in state.cities)
