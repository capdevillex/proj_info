"""
Tactique d'une unité : évalue chaque couple (position, cible) et le danger des positions.

Lecture seule : les échanges sont prévus par le système de combat, sur une copie de
l'unité placée à la position envisagée.
"""

import copy
from typing import Callable, Dict, Iterable, List, NamedTuple, Optional, Set

from core.systems.combat import Combat
from world.unit import UNIT_CLASS_MAP, UnitType

# Valeur d'une unité : son prix et quelques tours de son entretien
WORTH_UPKEEP_TURNS = 20
# Un colon est une ville à venir : il vaut bien plus que son prix, même sans entretien
COLON_WORTH = 225
# Part de la valeur de la cible gagnée en plus des dégâts quand elle est tuée
KILL_BONUS = 0.5
# Intérêt de concentrer les tirs sur une cible déjà blessée
FOCUS_BONUS = 0.3
# Poids des coups qu'un ennemi pourrait porter : sans bouger, ou après un déplacement
DIRECT_DANGER = 0.6
MOBILE_DANGER = 0.25
# Risque accepté : à 0, une unité refuse tout échange qui n'est pas très favorable
MIN_BOLDNESS = 0.6


class Attack(NamedTuple):
    """Attaque envisagée : son intérêt, d'où la porter et sur quelle tuile."""

    score: float
    position: int
    target: int


def worth(unit) -> float:
    """Valeur d'une unité, en or."""
    if unit.unit_type is UnitType.COLON:
        return COLON_WORTH
    cls = UNIT_CLASS_MAP[unit.unit_type]
    return cls.BASE_COST + WORTH_UPKEEP_TURNS * cls.UPKEEP_COST


def power(unit) -> float:
    """Puissance militaire d'une unité, réduite par ses blessures."""
    troop = unit.MEMBER or unit  # une phalange vaut les soldats qu'elle réunit
    return unit.RANKS * (troop.BASE_ATTACK + troop.BASE_DEFENSE) * unit.hp / unit.BASE_HP


class Tactics:
    """Évaluations tactiques d'un tour ; les prévisions identiques ne sont faites qu'une fois."""

    def __init__(self, state, near: Callable[[int], Dict[int, int]]):
        """
        Args:
            state: état du jeu.
            near: distances en tuiles autour d'une tuile, assez loin pour couvrir une attaque.
        """
        self.state = state
        self.near = near
        self._previews: Dict[tuple, dict] = {}
        self._hits: Dict[tuple, float] = {}
        self._grounds: Dict[int, int] = {}
        self._watched: Set[int] = set()  # ids des ennemis armés connus ce tour-ci
        self._enemies: list = []
        self._menaces: Dict[int, List[tuple]] = {}  # position -> [(ennemi, poids du danger)]

    def watch(self, enemies: Iterable) -> None:
        """Signale les ennemis armés visibles. Les dangers ne sont réévalués que s'il y en a de nouveaux."""
        new = [u for u in enemies if u.id not in self._watched]
        if new:
            self._watched.update(u.id for u in new)
            self._enemies += new
            self._menaces.clear()

    def best_attack(
        self, unit, positions: Iterable[int], targets: list, aggression: float
    ) -> Optional[Attack]:
        """Meilleure attaque depuis l'une des positions, ou None si toutes sont à perte."""
        best = None
        caution = 1 - aggression / 2
        current_danger = self.danger(unit, unit.tile_id)
        for enemy in targets:
            around = self.near(enemy.tile_id)
            for position in positions:
                if not 0 < around.get(position, unit.ATTACK_RANGE + 1) <= unit.ATTACK_RANGE:
                    continue
                score = self.exchange(unit, position, enemy, aggression)
                if score <= 0:
                    continue
                # Seul compte le risque ajouté par rapport à rester sur place
                score -= (self.danger(unit, position) - current_danger) * caution
                # À intérêt égal, l'ordre des tuiles rend le choix déterministe
                if score > 0 and (best is None or (score, -position) > (best.score, -best.position)):
                    best = Attack(score, position, enemy.tile_id)
        return best

    def exchange(self, unit, position: int, enemy, aggression: float) -> float:
        """Bilan en or d'une attaque : dégâts infligés moins riposte subie."""
        preview = self._preview(unit, position, enemy)
        dealt = min(1.0, preview["damage"] / max(1, enemy.hp))
        wounds = 1 - enemy.hp / enemy.BASE_HP
        gain = worth(enemy) * min(preview["damage"], enemy.hp) / enemy.BASE_HP
        gain *= 1 + FOCUS_BONUS * wounds
        if dealt >= 1:
            gain += KILL_BONUS * worth(enemy)
        gain += preview["splash"]

        counter = preview["counter_damage"]
        loss = worth(unit) * min(counter, unit.hp) / unit.BASE_HP
        if counter >= unit.hp:
            loss += KILL_BONUS * worth(unit)
        return gain * (MIN_BOLDNESS + aggression) - loss

    def danger(self, unit, position: int) -> float:
        """Pertes en or que les ennemis pourraient infliger à une unité sur cette position."""
        if position not in self._menaces:
            self._menaces[position] = self._find_menaces(position)
        total = sum(
            weight * self._hit(enemy, unit, position)
            for enemy, weight in self._menaces[position]
            if enemy.hp > 0
        )
        return total * worth(unit) / unit.BASE_HP

    def _find_menaces(self, position: int) -> List[tuple]:
        """Ennemis capables de frapper une position, tout de suite ou après un déplacement."""
        around = self.near(position)
        menaces = []
        for enemy in self._enemies:
            distance = around.get(enemy.tile_id)
            if distance is None:
                continue
            if distance <= enemy.ATTACK_RANGE:
                menaces.append((enemy, DIRECT_DANGER))
            elif distance <= enemy.ATTACK_RANGE + enemy.MAX_DISTANCE:
                menaces.append((enemy, MOBILE_DANGER))
        return menaces

    def _preview(self, unit, position: int, enemy) -> dict:
        """Issue prévue d'une attaque portée depuis une position."""
        exposed = self.near(enemy.tile_id).get(position, enemy.ATTACK_RANGE + 1) <= enemy.ATTACK_RANGE
        key = (unit.unit_type.value, unit.hp, self._ground(position), exposed, enemy.id, enemy.hp)
        # Les victimes voisines changent d'un tir à l'autre : pas de mémoire pour l'artillerie
        if key not in self._previews or unit.SPLASH_RADIUS:
            ghost = self._ghost(unit, position)
            preview = Combat.preview_damage(self.state, ghost, enemy)
            preview["splash"] = sum(
                worth(victim) * min(damage, victim.hp) / victim.BASE_HP
                for victim, damage in Combat.compute_splash(self.state, ghost, enemy)
                if victim is not enemy
            )
            self._previews[key] = preview
        return self._previews[key]

    def _hit(self, enemy, unit, position: int) -> float:
        """Dégâts d'un ennemi sur une unité placée à une position."""
        key = (enemy.id, enemy.hp, unit.unit_type.value, self._ground(position))
        if key not in self._hits:
            self._hits[key] = Combat.compute_damage(self.state, enemy, self._ghost(unit, position))
        return self._hits[key]

    def _ground(self, tile_id: int) -> int:
        """Résume en un entier ce qui, dans une tuile, influence un combat."""
        if tile_id not in self._grounds:
            tile = self.state.map.tiles[tile_id]
            self._grounds[tile_id] = 2 * tile.biome.value + Combat.has_fort(tile)
        return self._grounds[tile_id]

    @staticmethod
    def _ghost(unit, position: int):
        """Copie de l'unité à une autre position, pour interroger le système de combat."""
        ghost = copy.copy(unit)
        ghost.tile_id = position
        return ghost
