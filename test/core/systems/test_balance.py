"""
Propriétés d'équilibre : durée des duels, triangle à coût égal, forts et terrain.

Ces tests ne figent pas les statistiques : ils disent ce qu'elles doivent garantir. Les
batailles suivent une tactique volontairement simple (chaque unité porte la meilleure
frappe à sa portée, sinon avance) avec les vraies règles de combat et de déplacement.
"""
import random

import pytest

from ai_helpers import make_grid_map
from core.placement import hop_distances
from core.systems.combat import Combat
from core.systems.movement import Movement
from helpers import MockGameState
from world.biome import Biome
from world.construction import Fort
from world.unit import UNIT_CLASS_MAP, UnitType, create_unit

WIDTH, HEIGHT = 12, 8
UPKEEP_TURNS = 20  # le coût d'une unité comprend son entretien sur cette durée
BUDGET = 280
LINE_UNITS = (UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARCHER, UnitType.BOAT)
S, C, A = UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARCHER


def full_cost(unit_type) -> int:
    cls = UNIT_CLASS_MAP[unit_type]
    return cls.BASE_COST + UPKEEP_TURNS * cls.UPKEEP_COST


def place(state, unit_type, tile_id, owner):
    unit = create_unit(unit_type, tile_id, owner)
    state.map.tiles[tile_id].add_unit(unit)
    state.units.append(unit)
    return unit


def make_duel(attacker, defender, biome=Biome.PLAIN, fort=False):
    """Deux unités voisines ; biome et fort sont ceux du défenseur."""
    state = MockGameState(make_grid_map(2, 1))
    tile = state.map.tiles[1]
    tile.biome = biome
    if fort:
        tile.constructions.append(Fort(tile))
    return state, place(state, attacker, 0, 0), place(state, defender, 1, 1)


def attacks_to_death(state, first, second) -> int:
    """Nombre d'attaques, chacun son tour et ripostes comprises, jusqu'à une mort."""
    count = 0
    while first.hp > 0 and second.hp > 0:
        Combat().resolve(state, first, second)
        first, second = second, first
        count += 1
    return count


def bury(state):
    for unit in [u for u in state.units if u.hp <= 0]:
        state.units.remove(unit)
        state.map.tiles[unit.tile_id].remove_unit(unit)


def best_strike(state, unit, foes):
    """(gain, position, tuile visée) de la frappe la plus rentable, ou None."""
    home, best = unit.tile_id, None
    positions = {home} | set(Movement.get_reachable_tiles(state, unit))
    for foe in foes:
        distances = hop_distances(state.map, [foe.tile_id], unit.ATTACK_RANGE)
        for tile_id in positions & distances.keys():
            unit.tile_id = tile_id
            preview = Combat.preview_damage(state, unit, foe)
            unit.tile_id = home
            kill = 0.5 if preview["damage"] >= foe.hp else 0
            gain = full_cost(foe.unit_type) * (min(preview["damage"], foe.hp) / foe.BASE_HP + kill)
            gain -= full_cost(unit.unit_type) * preview["counter_damage"] / unit.BASE_HP
            if gain > 0 and (best is None or (gain, tile_id) > best[:2]):
                best = (gain, tile_id, foe.tile_id)
    return best


def play_side(state, owner):
    army = sorted((u for u in state.units if u.owner == owner), key=lambda u: -u.ATTACK_RANGE)
    for unit in army:
        unit.reset_turn()
    for unit in army:
        foes = [u for u in state.units if u.owner != owner]
        if unit.hp <= 0 or not foes:
            continue
        strike = best_strike(state, unit, foes)
        if strike is not None:
            if strike[1] != unit.tile_id:
                Movement.execute_move(state, unit, strike[1])
            Combat().execute_attack(state, unit, strike[2])
            bury(state)
            continue
        distances = hop_distances(state.map, [u.tile_id for u in foes])
        goal = min(Movement.get_reachable_tiles(state, unit), key=lambda t: (distances[t], t), default=None)
        if goal is not None and distances[goal] < distances[unit.tile_id]:
            Movement.execute_move(state, unit, goal)


def win_rate(first, second, battles=12) -> float:
    """Part des batailles à coût égal gagnées par le premier type, terrains et départs variés."""
    wins = 0
    for seed in range(battles):
        rng = random.Random(seed)
        state = MockGameState(make_grid_map(WIDTH, HEIGHT))
        for tile in state.map.tiles.values():
            tile.biome = rng.choices((Biome.PLAIN, Biome.FOREST, Biome.MOUNTAIN), (6, 3, 1))[0]
        for owner, unit_type in enumerate((first, second)):
            columns = (0, 1, 2) if owner == 0 else (WIDTH - 3, WIDTH - 2, WIDTH - 1)
            starts = [y * WIDTH + x for x in columns for y in range(HEIGHT)]
            for tile_id in rng.sample(starts, round(BUDGET / full_cost(unit_type))):
                place(state, unit_type, tile_id, owner)
        for turn in range(100):
            play_side(state, (turn + seed) % 2)
            left = {u.owner for u in state.units}
            if len(left) < 2:
                break
        wins += left == {0}
    return wins / battles


@pytest.mark.parametrize("unit_type", LINE_UNITS)
def test_duel_between_equals_lasts_4_to_10_attacks(unit_type):
    """L'artillerie, l'avion et le bébé, tout en attaque, se détruisent en 2 ou 3 coups."""
    biome = Biome.WATER if unit_type == UnitType.BOAT else Biome.PLAIN
    assert 4 <= attacks_to_death(*make_duel(unit_type, unit_type, biome)) <= 10


@pytest.mark.parametrize("winner, loser", [(S, C), (C, A), (A, S)])
def test_triangle_at_equal_cost(winner, loser):
    assert win_rate(winner, loser) >= 0.75


@pytest.mark.parametrize("attacker", [S, C, A])
def test_terrain_and_fort_protect(attacker):
    def damage(biome, fort=False):
        return Combat.compute_damage(*make_duel(attacker, S, biome, fort))

    plain = damage(Biome.PLAIN)
    assert damage(Biome.MOUNTAIN) < damage(Biome.FOREST) < plain
    assert damage(Biome.PLAIN, fort=True) < 0.75 * plain


def test_no_city_is_impregnable():
    """Quatre soldats délogent en trois tours un soldat retranché en montagne dans un fort."""
    state, attacker, defender = make_duel(S, S, Biome.MOUNTAIN, fort=True)
    assert 12 * Combat.compute_damage(state, attacker, defender) >= defender.hp
    # L'artillerie, faite pour cela, ignore le fort
    siege = Combat.compute_damage(*make_duel(UnitType.ARTILLERY, S, Biome.MOUNTAIN, fort=True))
    assert siege > 2 * Combat.compute_damage(state, attacker, defender)


@pytest.mark.parametrize("line", [S, C])
def test_artillery_alone_loses_in_the_open(line):
    assert win_rate(UnitType.ARTILLERY, line) <= 0.25


def test_artillery_is_worth_its_price_against_a_fort():
    """Contre un soldat au fort, elle inflige par pièce dépensée au moins 1,2 fois plus qu'un soldat."""
    def per_gold(unit_type):
        damage = Combat.compute_damage(*make_duel(unit_type, S, fort=True))
        return damage / full_cost(unit_type)

    assert per_gold(UnitType.ARTILLERY) >= 1.2 * per_gold(S)


def test_baby_hits_hardest_but_does_not_dominate():
    """Le bébé a la plus forte attaque, mais des soldats de même coût le battent."""
    attacks = {t: cls.BASE_ATTACK for t, cls in UNIT_CLASS_MAP.items()}
    assert max(attacks, key=attacks.get) == UnitType.BABY
    assert win_rate(S, UnitType.BABY) >= 0.75
