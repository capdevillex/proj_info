"""Tests de la mise en scène des actions du moteur (ui/animation.py), sans dessin."""
import random

import pytest

from ai_helpers import add_city, make_grid_map, make_state
from core.game_engine import GameEngine
from ui.animation import (
    MAX_BACKLOG, MAX_EFFECTS, Animator, idle_lift, read_enabled, write_enabled,
)
from world.unit import UnitType

LENGTH = 9


@pytest.fixture
def engine():
    """Couloir de tuiles, un joueur (0) et deux royaumes IA, sans brouillard."""
    map_ = make_grid_map(LENGTH, 1)
    map_.grid = [list(range(LENGTH))]
    return GameEngine(make_state(map_, ai_kingdoms=2))


@pytest.fixture
def animator(engine):
    result = Animator()
    engine.on_action = lambda action: result.play(engine.state, action)
    return result


def spawn(engine, animator, unit_type, tile_id, owner=0, hp=None):
    """Unité en place, son arrivée déjà terminée."""
    unit = engine.spawn_unit(unit_type, tile_id, owner)
    if hp is not None:
        unit.hp = hp
    animator.clear()
    return unit


def show_only(engine, *tile_ids):
    """Brouillard fixe, qui ne dépend plus des unités du joueur."""
    state = engine.state
    state.use_fow = True
    state.visibility = sum(1 << i for i in tile_ids)
    state.update_fow = lambda: None


def pose(animator, unit):
    return animator.actors[unit].pose(animator.now)


def column(place):
    """Tuile du couloir sous ce point : 2.5 à mi-chemin entre les tuiles 2 et 3."""
    return place.x - 0.5


def play_out(animator, step=1 / 60):
    """Avance jusqu'à la fin et retourne la durée écoulée."""
    elapsed = 0.0
    while animator.active:
        animator.update(step)
        elapsed += step
        assert elapsed < 10, "animation sans fin"
    return elapsed


def positions(animator, unit, step=0.01):
    """Tuiles successives, fractions comprises, où l'unité est montrée, None quand elle est cachée."""
    seen = []
    while unit in animator.actors:
        current = pose(animator, unit)
        seen.append(current and column(current.place))
        animator.update(step)
    return seen


# --- Déroulement ---


def test_move_goes_from_tile_to_tile_then_ends(engine, animator):
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 3)
    assert soldier.tile_id == 3  # l'état n'attend pas
    track = positions(animator, soldier)
    assert track[0] == 0 and track[-1] == pytest.approx(3, abs=0.2)
    assert track == sorted(track)
    assert play_out(animator) < 1
    assert not animator.actors and not animator.effects and animator.now == 0


def test_the_unit_leaves_the_ground_and_is_squashed(engine, animator):
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 2)
    poses = []
    while soldier in animator.actors:
        poses.append(pose(animator, soldier))
        animator.update(0.01)
    assert max(p.lift for p in poses) > 4
    assert min(p.squash for p in poses) < 0 < max(p.squash for p in poses)


@pytest.mark.parametrize("unit_type", [t for t in UnitType if t is not UnitType.BOAT])
def test_every_type_moves(engine, animator, unit_type):
    unit = spawn(engine, animator, unit_type, 0)
    engine.move_unit(unit, 1)
    assert positions(animator, unit)[0] == 0
    play_out(animator)


def test_chained_moves_follow_each_other(engine, animator):
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 2)
    soldier.reset_turn()
    engine.move_unit(soldier, 4)
    track = positions(animator, soldier)
    assert track == sorted(track)  # sans revenir ni sauter
    assert max(b - a for a, b in zip(track, track[1:])) < 0.5


def test_spawn_is_hidden_until_it_pops(engine, animator):
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0)
    assert pose(animator, soldier).scale < 0.5
    animator.update(0.1)
    assert pose(animator, soldier).scale > 1
    play_out(animator)


def test_clear_forgets_everything(engine, animator):
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 3)
    animator.clear()
    assert not animator.active


def test_disabled_animator_keeps_nothing(engine, animator):
    animator.set_enabled(False)
    soldier = engine.spawn_unit(UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 3)
    assert not animator.active and animator.time_to_hit(soldier) == 0


def test_pile_offset_fades_while_leaving(engine, animator):
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    animator.slots[soldier] = 5
    engine.move_unit(soldier, 2)
    first = pose(animator, soldier)
    animator.update(0.15)
    later = pose(animator, soldier)
    assert (first.slot, first.arrival) == (5, 0)
    assert 0 < later.slot < 5 and 0 < later.arrival < 1


# --- Combat ---


def test_counter_attack_reads_after_the_attack(engine, animator):
    attacker = spawn(engine, animator, UnitType.SOLDIER, 0)
    defender = spawn(engine, animator, UnitType.SOLDIER, 1, owner=1)
    full = attacker.hp
    engine.attack_unit(attacker, 1)
    hit, counter = animator.time_to_hit(defender), animator.time_to_hit(attacker)
    assert 0 < hit < counter
    assert attacker.hp < full
    # Les barres de vie ne baissent qu'à l'impact
    animator.update(hit - 0.02)
    assert pose(animator, defender).hp == full and pose(animator, attacker).hp == full
    animator.update(0.04)
    assert pose(animator, defender).hp == pytest.approx(defender.hp)
    assert pose(animator, attacker).hp == pytest.approx(full)
    animator.update(counter - hit)
    assert pose(animator, attacker).hp == pytest.approx(attacker.hp)
    assert play_out(animator) < 2


def test_waiting_victim_stands_still(engine, animator):
    attacker = spawn(engine, animator, UnitType.SOLDIER, 0)
    defender = spawn(engine, animator, UnitType.SOLDIER, 1, owner=1)
    engine.attack_unit(attacker, 1)
    waiting = pose(animator, defender)
    assert not waiting.flash and waiting.squash == 0 and waiting.grounded


@pytest.mark.parametrize("unit_type, distance, image", [
    (UnitType.ARCHER, 2, "arrow"), (UnitType.ARTILLERY, 3, "ball"), (UnitType.PLANE, 5, "bomb"),
])
def test_ranged_units_shoot(engine, animator, unit_type, distance, image):
    attacker = spawn(engine, animator, unit_type, 0)
    spawn(engine, animator, UnitType.SOLDIER, distance, owner=1)
    engine.attack_unit(attacker, distance)
    assert [e.image for e in animator.effects].count(image) == 1
    play_out(animator)


def test_dead_unit_is_shown_until_its_exit(engine, animator):
    attacker = spawn(engine, animator, UnitType.SOLDIER, 0)
    victim = spawn(engine, animator, UnitType.SOLDIER, 1, owner=1, hp=1)
    engine.attack_unit(attacker, 1)
    assert victim not in engine.state.units
    actor = animator.actors[victim]
    assert actor.gone and pose(animator, victim).grounded
    animator.update(animator.time_to_hit(victim) + 0.2)
    assert not pose(animator, victim).grounded
    assert any(e.image == "ghost" for e in animator.effects)
    play_out(animator)


def test_unit_killed_while_moving_arrives_first(engine, animator):
    runner = spawn(engine, animator, UnitType.SOLDIER, 0)
    enemy = spawn(engine, animator, UnitType.SOLDIER, 4, owner=1)
    engine.move_unit(runner, 3)
    runner.hp = 1
    engine.attack_unit(enemy, 3)
    track = positions(animator, runner)
    assert track[0] == 0 and track == sorted(track) and track[-1] == 3


def test_newcomer_waits_for_the_tile_to_be_free(engine, animator):
    first = spawn(engine, animator, UnitType.SOLDIER, 0)
    second = spawn(engine, animator, UnitType.CAVALRY, 2, owner=0)
    victim = spawn(engine, animator, UnitType.SOLDIER, 1, owner=1, hp=1)
    engine.attack_unit(first, 1)
    engine.move_unit(second, 1)
    animator.update(animator.time_to_hit(victim))
    assert column(pose(animator, second).place) == 2


# --- Villes ---


def test_founding_shows_one_exit_without_ghost(engine, animator):
    colon = spawn(engine, animator, UnitType.COLON, 4)
    assert engine.found_city(colon)
    assert len(animator.actors[colon].clips) == 1
    assert not any(e.image == "ghost" for e in animator.effects)
    play_out(animator)


def test_capture_is_celebrated(engine, animator):
    add_city(engine.state, 1, 2)
    soldier = spawn(engine, animator, UnitType.SOLDIER, 0)
    engine.move_unit(soldier, 2)
    assert engine.state.cities[0].owner == 1  # occupée : rien à fêter encore
    assert not any(e.image == "confetti" for e in animator.effects)
    play_out(animator)
    engine.end_turn()
    assert engine.state.cities[0].owner == 0
    assert any(e.image == "confetti" for e in animator.effects)
    play_out(animator)


# --- Brouillard ---


def test_hidden_actions_are_ignored(engine, animator):
    mover = spawn(engine, animator, UnitType.SOLDIER, 0, owner=1)
    attacker = spawn(engine, animator, UnitType.SOLDIER, 5, owner=1)
    spawn(engine, animator, UnitType.SOLDIER, 6, owner=2, hp=1)
    show_only(engine, 8)
    engine.move_unit(mover, 2)
    engine.attack_unit(attacker, 6)
    engine.spawn_unit(UnitType.SOLDIER, 7, owner=1)
    assert not animator.active


def test_enemy_leaving_is_shown_up_to_the_fog(engine, animator):
    enemy = spawn(engine, animator, UnitType.SOLDIER, 0, owner=1)
    show_only(engine, 0, 1)
    engine.move_unit(enemy, 3)
    track = positions(animator, enemy)
    assert track[0] == 0 and max(track) <= 1


def test_enemy_arriving_is_shown_from_the_fog(engine, animator):
    enemy = spawn(engine, animator, UnitType.SOLDIER, 0, owner=1)
    show_only(engine, 2, 3)
    engine.move_unit(enemy, 3)
    track = [x for x in positions(animator, enemy) if x is not None]
    assert min(track) >= 2 and track[-1] == pytest.approx(3, abs=0.2)


def test_enemy_plane_is_only_shown_over_visible_tiles(engine, animator):
    plane = spawn(engine, animator, UnitType.PLANE, 0, owner=1)
    show_only(engine, 5, 6, 7, 8)
    engine.move_unit(plane, 8)
    track = [x for x in positions(animator, plane) if x is not None]
    assert min(track) >= 5


@pytest.mark.parametrize("unit_type, distance", [
    (UnitType.ARCHER, 2), (UnitType.ARTILLERY, 3), (UnitType.PLANE, 4),
])
def test_hidden_shooter_is_not_betrayed(engine, animator, unit_type, distance):
    shooter = spawn(engine, animator, unit_type, distance, owner=1)
    victim = spawn(engine, animator, UnitType.COLON, 0)
    show_only(engine, 0)
    engine.attack_unit(shooter, 0)
    assert shooter not in animator.actors and victim in animator.actors
    # Le projectile tombe à la verticale : rien n'indique d'où il vient
    shot = next(e for e in animator.effects if e.image in ("arrow", "ball", "bomb"))
    assert {column(shot.spot(p / 10).place) for p in range(11)} == {0}


def test_shown_attacker_does_not_point_at_a_hidden_target(engine, animator):
    attacker = spawn(engine, animator, UnitType.SOLDIER, 0, owner=1)
    target = spawn(engine, animator, UnitType.SOLDIER, 1, owner=2, hp=1)
    show_only(engine, 0)
    engine.attack_unit(attacker, 1)
    assert target not in animator.actors and not animator.active


# --- Charge ---


def test_backlog_is_bounded(engine, animator):
    """Un long siège pendant un tour d'IA se joue en accéléré."""
    target = spawn(engine, animator, UnitType.SOLDIER, 1)
    enemies = [spawn(engine, animator, UnitType.SOLDIER, i, owner=1) for i in (0, 2)]
    for _ in range(20):
        for enemy in enemies:
            target.hp = enemy.hp = 100
            enemy.has_attacked = False
            engine.attack_unit(enemy, 1)
    assert len(animator.effects) <= MAX_EFFECTS
    assert animator.rate > 1
    elapsed = 0.0
    while animator.actors:
        animator.update(1 / 60)
        elapsed += 1 / 60
    assert elapsed < MAX_BACKLOG + 0.1
    play_out(animator)
    assert animator.rate == 1


def test_the_random_generator_of_the_game_is_untouched(engine, animator):
    random.seed(3)
    before = random.getstate()
    attacker = spawn(engine, animator, UnitType.ARTILLERY, 0)
    spawn(engine, animator, UnitType.SOLDIER, 2, owner=1, hp=1)
    engine.attack_unit(attacker, 2)
    play_out(animator)
    assert random.getstate() == before


def test_idle_units_do_not_hop_together(engine, animator):
    units = [spawn(engine, animator, UnitType.SOLDIER, i) for i in range(6)]
    hops = [[idle_lift(unit, t / 20) for t in range(200)] for unit in units]
    assert all(0 < sum(h) < 20 for h in hops)  # bref et rare
    assert max(map(sum, zip(*hops))) <= 2


def test_choice_is_remembered(tmp_path):
    path = tmp_path / "imperium-novum" / "animations"
    assert read_enabled(path)
    write_enabled(path, False)
    assert not read_enabled(path)
    write_enabled(path, True)
    assert read_enabled(path) and not path.exists()
