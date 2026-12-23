"""
Délivrance des villes occupées, commune aux IA : abattre l'occupant avant qu'il ne les prenne.

Une IA voit toujours le centre de ses propres villes : elle ne lit rien qu'elle ne voie.
"""

from typing import Callable, Optional, Set

from core.occupation import occupier
from core.placement import hop_distances
from core.relations import friends_of
from core.systems.movement import Movement

RELIEF_RADIUS = 8  # tuiles au-delà desquelles une unité ne peut plus rien pour la ville


def relieve(
    state, engine, kingdom_id: int, units: list, reach: Callable, move: Callable,
    approach: Callable, refresh: Callable[[], None], cities: Optional[list] = None,
) -> Set[int]:
    """Envoie des unités contre ceux qui occupent les villes du royaume.

    Args:
        units: unités armées du royaume qui peuvent être appelées.
        reach: tuiles où une unité peut aller ce tour-ci.
        move: (unité, tuile) la déplace.
        approach: (unité, tuile) la rapproche d'une tuile trop lointaine.
        refresh: rafraîchit ce que l'IA sait après une attaque.
        cities: villes à délivrer, toutes celles du royaume par défaut.

    Returns:
        Identifiants des unités qui ont été employées.
    """
    used: Set[int] = set()
    friends = friends_of(state, kingdom_id)

    def can_hit(unit, tile_id: int) -> bool:
        return unit.unit_can_attack() and tile_id in Movement.get_attackable_tiles(
            state.map, unit, friends
        )

    for city in [c for c in (state.cities if cities is None else cities) if c.owner == kingdom_id]:
        if occupier(state, city) is None:
            continue
        distances = hop_distances(state.map, [city.center_tile_id], limit=RELIEF_RADIUS)
        near = sorted(
            (u for u in units if u.tile_id in distances),
            key=lambda u: (distances[u.tile_id], u.id),
        )
        for unit in near:
            foe = occupier(state, city)
            if foe is None:
                break
            if unit.id in used or unit not in state.units:
                continue
            used.add(unit.id)
            if not can_hit(unit, foe.tile_id) and unit.can_move():
                posts = Movement.get_tiles_in_range(state.map, foe.tile_id, unit.ATTACK_RANGE)
                posts &= set(reach(unit))
                if posts:
                    move(unit, min(posts, key=lambda t: (distances.get(t, RELIEF_RADIUS), t)))
                else:
                    approach(unit, foe.tile_id)
            if unit in state.units and can_hit(unit, foe.tile_id):
                engine.attack_unit(unit, foe.tile_id)
                refresh()
    return used
