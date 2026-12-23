"""
Recherche tactique à un coup : meilleur couple (position de tir, cible) d'une unité.

Au lieu de décider par règles, on énumère ce que l'unité peut faire ce tour-ci et on
prévoit l'issue de chaque option avec les formules du moteur, sans toucher à l'état :
l'unité est remplacée par un double posé sur la tuile envisagée.
"""

import copy
from functools import partial
from typing import AbstractSet, Callable, Dict, Iterable, NamedTuple, Optional, Set

from core.systems.combat import Combat
from core.systems.movement import Movement

Within = Callable[[int, int], AbstractSet[int]]  # (tuile, portée) -> tuiles à portée

KILL_BONUS = 1.0  # abattre une unité supprime aussi tous ses tours suivants
CIVILIAN_WORTH = 0.6  # intérêt d'une cible sans arme, relativement à une unité armée


class Strike(NamedTuple):
    """Attaque envisagée : aller sur tile_id (ou y rester) puis frapper target_id."""

    score: float
    tile_id: int
    target_id: int


def ghost(unit, tile_id: int):
    """Double de l'unité posé sur une autre tuile, pour les formules de combat."""
    if tile_id == unit.tile_id:
        return unit
    double = copy.copy(unit)
    double.tile_id = tile_id
    return double


def exposure(state, unit, enemies: Iterable, within: Optional[Within] = None) -> float:
    """Part des PV que l'unité perdrait si tous les ennemis à portée la frappaient."""
    within = within or partial(Movement.get_tiles_in_range, state.map)
    damage = sum(
        Combat.compute_damage(state, enemy, unit)
        for enemy in enemies
        if unit.tile_id in within(enemy.tile_id, enemy.ATTACK_RANGE)
    )
    return damage / max(1.0, unit.hp)


def best_strike(
    state,
    unit,
    positions: Set[int],
    enemies: Dict[int, object],
    caution: float,
    bonus: Optional[Callable[[object], float]] = None,
    within: Optional[Within] = None,
) -> Optional[Strike]:
    """Meilleure attaque possible, ou None si aucune ne vaut son risque.

    Args:
        positions: tuiles d'où l'unité peut frapper, la sienne comprise.
        enemies: {tuile: unité} des ennemis visibles.
        caution: poids des dégâts subis face aux dégâts infligés.
        bonus: intérêt supplémentaire d'une cible (ville convoitée, unité entamée).
        within: tuiles à portée d'une autre ; à fournir avec un cache quand le front est dense.
    """
    within = within or partial(Movement.get_tiles_in_range, state.map)
    ranks = unit.RANKS  # chacun compte pour les troupes qu'il réunit, donc une phalange pour trois
    armed = [e for e in enemies.values() if e.BASE_ATTACK > 0]
    risks: Dict[int, float] = {}
    best = None
    for target_id, enemy in enemies.items():
        in_range = within(target_id, unit.ATTACK_RANGE)
        for tile_id in sorted(in_range & positions):
            double = ghost(unit, tile_id)
            preview = Combat.preview_damage(state, double, enemy)
            dealt = min(1.0, preview["damage"] / max(1.0, enemy.hp))
            gain = dealt + (KILL_BONUS if dealt >= 1.0 else 0.0)
            gain *= enemy.RANKS if enemy.BASE_ATTACK > 0 else CIVILIAN_WORTH
            if bonus is not None:
                gain += dealt * bonus(enemy)
            if unit.SPLASH_RADIUS:
                gain += sum(
                    victim.RANKS * min(1.0, damage / max(1.0, victim.hp))
                    for victim, damage in Combat.compute_splash(state, double, enemy)
                    if victim is not enemy and enemies.get(victim.tile_id) is victim
                )
            score = gain - caution * ranks * preview["counter_damage"] / max(1.0, unit.hp)
            if score <= (best.score if best else 0.0):
                continue  # l'exposition, coûteuse à calculer, ne peut qu'abaisser ce score
            if tile_id not in risks:
                risks[tile_id] = exposure(state, double, armed, within)
            score -= caution * ranks * risks[tile_id]
            if score > (best.score if best else 0.0):
                best = Strike(score, tile_id, target_id)
    return best
