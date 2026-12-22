"""Tests unitaires pour core/systems/combat.py"""
import pytest
from world.unit import UnitType, Soldier, Cavalry, Archer, Colon, Baby, Boat, Artillery, UNIT_CLASS_MAP
from world.biome import Biome
from world.construction import Construction, Farm
from core.systems.combat import Combat
from helpers import make_tile, make_linear_map, MockMap, MockGameState


@pytest.fixture
def combat():
    return Combat()


def make_state_with_units(attacker, defender):
    """Crée un MockGameState avec deux tuiles : attaquant en 0, défenseur en 1."""
    tiles = {
        0: make_tile(0, biome=Biome.PLAIN),
        1: make_tile(1, biome=Biome.PLAIN),
    }
    tiles[0].neighbors.add(1)
    tiles[1].neighbors.add(0)
    map_ = MockMap(tiles)
    tiles[0].add_unit(attacker)
    tiles[1].add_unit(defender)
    state = MockGameState(map_)
    return state


#  Triangle d'efficacité

class TestEffectivenessTable:
    def test_soldier_vs_cavalry_advantage(self):
        eff = Combat.EFFECTIVENESS
        assert eff[UnitType.SOLDIER][UnitType.CAVALRY] == 1.5

    def test_soldier_vs_archer_disadvantage(self):
        assert Combat.EFFECTIVENESS[UnitType.SOLDIER][UnitType.ARCHER] == 0.6

    def test_cavalry_vs_archer_advantage(self):
        assert Combat.EFFECTIVENESS[UnitType.CAVALRY][UnitType.ARCHER] == 1.5

    def test_cavalry_vs_soldier_disadvantage(self):
        assert Combat.EFFECTIVENESS[UnitType.CAVALRY][UnitType.SOLDIER] == 0.7

    def test_archer_vs_soldier_advantage(self):
        assert Combat.EFFECTIVENESS[UnitType.ARCHER][UnitType.SOLDIER] == 1.5

    def test_archer_vs_cavalry_disadvantage(self):
        assert Combat.EFFECTIVENESS[UnitType.ARCHER][UnitType.CAVALRY] == 0.7


class TestBaseStats:
    def test_every_unit_type_has_stats(self):
        """Le bateau manquait à la table, alors qu'il combat."""
        assert set(Combat.BASE_STATS) == set(UnitType)

    def test_stats_match_unit_classes(self):
        for unit_type, cls in UNIT_CLASS_MAP.items():
            assert Combat.BASE_STATS[unit_type] == {
                "attack": cls.BASE_ATTACK, "defense": cls.BASE_DEFENSE, "hp": cls.BASE_HP,
            }


#  compute_damage

class TestComputeDamage:
    def test_damage_is_positive_soldier_vs_colon(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        dmg = combat.compute_damage(state, atk, dfn)
        # Soldier BASE_ATTACK=32, Colon BASE_DEFENSE=3, terrain=1.0, hp_ratio=1.0
        # damage = (32 - 3*1.0) * 1.0 * 1.0 = 29
        assert dmg == pytest.approx(29.0)

    def test_type_advantage_increases_damage(self, combat):
        """Soldat vs Cavalerie : modificateur 1.5 doit augmenter les dégâts."""
        atk = Soldier(tile_id=0, owner=0)
        atk_type = atk.unit_type  # SOLDIER
        dfn = Cavalry(tile_id=1, owner=1)

        state = make_state_with_units(atk, dfn)
        base_dmg = combat.compute_damage(state, atk, dfn)

        # Vérifie que le modificateur de type est appliqué
        expected_modifier = Combat.EFFECTIVENESS[atk_type].get(dfn.unit_type, 1.0)
        assert expected_modifier == 1.5
        # Les dégâts doivent être supérieurs à ceux sans modificateur
        no_mod_dmg = (Soldier.BASE_ATTACK - Cavalry.BASE_DEFENSE * 1.0) * 1.0 * 1.0
        assert base_dmg == pytest.approx(no_mod_dmg * 1.5)

    def test_type_disadvantage_reduces_damage(self, combat):
        """Soldat vs Archer : modificateur 0.6 doit réduire les dégâts."""
        atk = Soldier(tile_id=0, owner=0)
        dfn = Archer(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        dmg = combat.compute_damage(state, atk, dfn)
        no_mod_dmg = (Soldier.BASE_ATTACK - Archer.BASE_DEFENSE * 1.0) * 1.0 * 1.0
        assert dmg == pytest.approx(no_mod_dmg * 0.6)

    def test_forest_defense_modifier(self, combat):
        """La forêt donne +50% de défense au défenseur."""
        atk = Cavalry(tile_id=0, owner=0)
        dfn = Archer(tile_id=1, owner=1)
        tiles = {
            0: make_tile(0, biome=Biome.PLAIN),
            1: make_tile(1, biome=Biome.FOREST),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        state = MockGameState(MockMap(tiles))
        tiles[0].add_unit(atk)
        tiles[1].add_unit(dfn)

        forest_dmg_formula = Cavalry.BASE_ATTACK - Archer.BASE_DEFENSE * 1.5
        dmg = combat.compute_damage(state, atk, dfn)
        # modificateur Cavalry vs Archer = 1.5, hp=1.0
        assert dmg == pytest.approx(forest_dmg_formula * 1.5)

    def test_mountain_defense_modifier(self, combat):
        """La montagne double la défense."""
        atk = Cavalry(tile_id=0, owner=0)
        dfn = Archer(tile_id=1, owner=1)
        tiles = {
            0: make_tile(0, biome=Biome.PLAIN),
            1: make_tile(1, biome=Biome.MOUNTAIN),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        state = MockGameState(MockMap(tiles))
        tiles[0].add_unit(atk)
        tiles[1].add_unit(dfn)

        dmg = combat.compute_damage(state, atk, dfn)
        expected = (Cavalry.BASE_ATTACK - Archer.BASE_DEFENSE * 2.0) * 1.5 * 1.0
        assert dmg == pytest.approx(expected)

    def test_low_hp_reduces_damage(self, combat):
        """Un attaquant à 50% HP fait moins de dégâts."""
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        atk.hp = atk.BASE_HP // 2  # 50% HP
        state = make_state_with_units(atk, dfn)
        dmg = combat.compute_damage(state, atk, dfn)
        full_dmg_formula = (Baby.BASE_ATTACK - Colon.BASE_DEFENSE * 1.0) * 1.0 * 1.0
        assert dmg == pytest.approx(full_dmg_formula * 0.5)

    def test_full_hp_ratio_is_1(self, combat):
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        dmg = combat.compute_damage(state, atk, dfn)
        expected = (Baby.BASE_ATTACK - Colon.BASE_DEFENSE * 1.0) * 1.0
        assert dmg == pytest.approx(expected)

    def test_neutral_matchup_modifier_is_1(self, combat):
        """Baby vs Colon : aucun modificateur de type (défaut 1.0)."""
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        dmg = combat.compute_damage(state, atk, dfn)
        expected = (Baby.BASE_ATTACK - Colon.BASE_DEFENSE) * 1.0 * 1.0
        assert dmg == pytest.approx(expected)

    def test_minimum_damage_when_defense_cancels_attack(self, combat, monkeypatch):
        """Une défense supérieure à l'attaque ne rend pas invulnérable."""
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        monkeypatch.setattr(dfn, "BASE_DEFENSE", 2 * Soldier.BASE_ATTACK, raising=False)
        state = make_state_with_units(atk, dfn)
        expected = Soldier.BASE_ATTACK * Combat.MIN_DAMAGE_RATIO
        assert combat.compute_damage(state, atk, dfn) == pytest.approx(expected)

    def test_minimum_damage_scales_with_hp(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        full = combat.compute_damage(state, atk, dfn)
        atk.hp = atk.BASE_HP / 2
        assert combat.compute_damage(state, atk, dfn) == pytest.approx(full / 2)

    def test_colon_deals_no_damage(self, combat):
        atk = Colon(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        assert combat.compute_damage(state, atk, dfn) == 0


#  Spécialisation selon le terrain

class TestUnitTerrainBonus:
    def damage(self, combat, atk_cls, dfn_cls, atk_biome, dfn_biome):
        atk, dfn = atk_cls(tile_id=0, owner=0), dfn_cls(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        state.map.tiles[0].biome = atk_biome
        state.map.tiles[1].biome = dfn_biome
        return combat.compute_damage(state, atk, dfn)

    def test_cavalry_charges_in_the_open(self, combat):
        dmg = self.damage(combat, Cavalry, Colon, Biome.PLAIN, Biome.PLAIN)
        assert dmg == pytest.approx((Cavalry.BASE_ATTACK - Colon.BASE_DEFENSE) * 1.25)

    def test_soldier_bonus_against_target_in_forest(self, combat):
        dmg = self.damage(combat, Soldier, Colon, Biome.PLAIN, Biome.FOREST)
        assert dmg == pytest.approx((Soldier.BASE_ATTACK - Colon.BASE_DEFENSE * 1.5) * 1.1)

    def test_archer_shoots_better_from_mountain(self, combat):
        low = self.damage(combat, Archer, Colon, Biome.PLAIN, Biome.PLAIN)
        high = self.damage(combat, Archer, Colon, Biome.MOUNTAIN, Biome.PLAIN)
        assert high == pytest.approx(low * 1.25)

    @pytest.mark.parametrize("cls", [Soldier, Cavalry, Archer])
    def test_embarked_troops_fight_at_half_strength(self, combat, cls):
        ashore = self.damage(combat, cls, Colon, Biome.PLAIN, Biome.PLAIN)
        assert self.damage(combat, cls, Colon, Biome.WATER, Biome.PLAIN) == pytest.approx(ashore / 2)

    def test_boat_bonus_on_water_only(self, combat):
        naval = self.damage(combat, Boat, Boat, Biome.WATER, Biome.WATER)
        assert naval == pytest.approx((Boat.BASE_ATTACK - Boat.BASE_DEFENSE * 0.8) * 1.25)
        coastal = self.damage(combat, Boat, Colon, Biome.WATER, Biome.PLAIN)
        assert coastal == pytest.approx(Boat.BASE_ATTACK - Colon.BASE_DEFENSE)


#  Fort

class TestFort:
    @pytest.mark.parametrize("dfn_cls", [Colon, Soldier])
    def test_fort_protects_defender(self, combat, dfn_cls):
        """Le fort réduit d'une même part les dégâts, quelle que soit la défense."""
        atk, dfn = Soldier(tile_id=0, owner=0), dfn_cls(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        tile = state.map.tiles[1]
        base = combat.compute_damage(state, atk, dfn)
        tile.constructions.append(Construction("Fort", {}, tile))
        dmg = combat.compute_damage(state, atk, dfn)
        assert dmg == pytest.approx(base * Combat.FORT_DAMAGE_MODIFIER)

    def test_fort_under_attacker_and_other_buildings_do_not_protect(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        base = combat.compute_damage(state, atk, dfn)
        tiles = state.map.tiles
        tiles[0].constructions.append(Construction("Fort", {}, tiles[0]))
        tiles[1].constructions.append(Farm(tiles[1]))
        assert combat.compute_damage(state, atk, dfn) == pytest.approx(base)


#  can_attack

class TestCanAttack:
    def test_allied_cannot_attack(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=0)  # même propriétaire
        state = make_state_with_units(atk, dfn)
        assert combat.can_attack(state, atk, dfn) is False

    def test_already_attacked_cannot_attack(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        atk.has_attacked = True
        state = make_state_with_units(atk, dfn)
        assert combat.can_attack(state, atk, dfn) is False

    def test_target_out_of_range_returns_false(self, combat):
        # Soldat a portée 1 ; défenseur à 2 hops
        tiles = {i: make_tile(i) for i in range(4)}
        for i in range(3):
            tiles[i].neighbors.add(i + 1)
            tiles[i + 1].neighbors.add(i)
        map_ = MockMap(tiles)
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=2, owner=1)
        tiles[0].add_unit(atk)
        tiles[2].add_unit(dfn)
        state = MockGameState(map_)
        assert combat.can_attack(state, atk, dfn) is False

    def test_valid_attack_returns_true(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        assert combat.can_attack(state, atk, dfn) is True

    def test_cavalry_after_move_can_attack(self, combat):
        """La cavalerie avec DASH peut attaquer même après s'être déplacée."""
        atk = Cavalry(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        atk.has_moved = True  # a déjà bougé
        state = make_state_with_units(atk, dfn)
        assert combat.can_attack(state, atk, dfn) is True

    def test_cavalry_after_move_still_needs_range(self, combat):
        """DASH permet d'attaquer après un déplacement, pas d'ignorer la portée."""
        map_ = make_linear_map(4)
        atk = Cavalry(tile_id=0, owner=0)
        dfn = Soldier(tile_id=3, owner=1)
        atk.has_moved = True
        map_.tiles[0].add_unit(atk)
        map_.tiles[3].add_unit(dfn)
        assert combat.can_attack(MockGameState(map_), atk, dfn) is False


#  resolve

class TestResolve:
    def test_damage_applied_to_defender(self, combat):
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        initial_hp = dfn.hp
        combat.resolve(state, atk, dfn)
        assert dfn.hp < initial_hp

    def test_has_attacked_set_after_resolve(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        combat.resolve(state, atk, dfn)
        assert atk.has_attacked is True

    def test_has_moved_set_for_non_escape_unit(self, combat):
        """Un soldat (pas ESCAPE) doit aussi être marqué has_moved après une attaque."""
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        combat.resolve(state, atk, dfn)
        assert atk.has_moved is True

    def test_escape_unit_move_not_consumed(self, combat):
        """Une unité avec ESCAPE ne doit pas avoir has_moved après avoir attaqué."""
        atk = Cavalry(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        combat.resolve(state, atk, dfn)
        assert atk.has_moved is False

    def test_defender_killed_flag_when_lethal(self, combat):
        """Si les dégâts tuent le défenseur, defender_killed doit être True."""
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        dfn.hp = 1  # presque mort
        state = make_state_with_units(atk, dfn)
        result = combat.resolve(state, atk, dfn)
        assert result["defender_killed"] is True

    def test_defender_not_killed_flag(self, combat):
        """Défenseur avec beaucoup de HP ne doit pas être marqué tué."""
        atk = Baby(tile_id=0, owner=0)
        dfn = Soldier(tile_id=1, owner=1)
        dfn.hp = 9999
        state = make_state_with_units(atk, dfn)
        result = combat.resolve(state, atk, dfn)
        assert result["defender_killed"] is False

    def test_result_contains_damage_key(self, combat):
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        result = combat.resolve(state, atk, dfn)
        assert "damage" in result
        assert result["damage"] > 0


#  execute_attack

class TestExecuteAttack:
    def test_no_unit_on_target_tile(self, combat):
        tiles = {
            0: make_tile(0),
            1: make_tile(1),
        }
        tiles[0].neighbors.add(1)
        tiles[1].neighbors.add(0)
        map_ = MockMap(tiles)
        atk = Soldier(tile_id=0, owner=0)
        tiles[0].add_unit(atk)
        state = MockGameState(map_)
        result = combat.execute_attack(state, atk, 1)
        assert result["success"] is False

    def test_target_out_of_range(self, combat):
        map_ = make_linear_map(4)
        atk = Soldier(tile_id=0, owner=0)
        dfn = Soldier(tile_id=3, owner=1)
        map_.tiles[0].add_unit(atk)
        map_.tiles[3].add_unit(dfn)
        state = MockGameState(map_)
        result = combat.execute_attack(state, atk, 3)
        assert result["success"] is False

    def test_valid_attack_success(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        result = combat.execute_attack(state, atk, 1)
        assert result["success"] is True
        assert result["damage"] > 0

    def test_defender_at_exactly_zero_hp_is_killed(self, combat):
        """Une unité tombée à exactement 0 PV est morte (ancien bug : elle survivait)."""
        atk = Baby(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        # Terrain neutre, aucun modificateur de type : dégâts = attaque - défense
        dfn.hp = Baby.BASE_ATTACK - Colon.BASE_DEFENSE
        state = make_state_with_units(atk, dfn)
        result = combat.execute_attack(state, atk, 1)
        assert dfn.hp == 0
        assert result["defender_killed"] is True

    def test_surviving_defender_is_not_killed(self, combat):
        atk = Soldier(tile_id=0, owner=0)
        dfn = Colon(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        result = combat.execute_attack(state, atk, 1)
        assert dfn.hp > 0
        assert result["defender_killed"] is False


#  Riposte et prévision

class TestCounterAttack:
    def test_surviving_defender_strikes_back(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        result = combat.execute_attack(state, atk, 1)
        # Le défenseur riposte avec les PV qu'il lui reste
        expected = combat.compute_damage(state, dfn, atk) * Combat.COUNTER_DAMAGE_RATIO
        assert result["counter_damage"] == pytest.approx(expected)
        assert atk.hp == pytest.approx(Soldier.BASE_HP - expected)
        assert result["attacker_killed"] is False

    def test_dead_defender_does_not_strike_back(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        dfn.hp = 1
        result = combat.execute_attack(make_state_with_units(atk, dfn), atk, 1)
        assert result["counter_damage"] == 0
        assert atk.hp == Soldier.BASE_HP

    def test_no_counter_when_attacker_out_of_range(self, combat):
        map_ = make_linear_map(3)
        atk, dfn = Archer(tile_id=0, owner=0), Soldier(tile_id=2, owner=1)
        map_.tiles[0].add_unit(atk)
        map_.tiles[2].add_unit(dfn)
        result = combat.execute_attack(MockGameState(map_), atk, 2)
        assert result["success"] is True
        assert result["counter_damage"] == 0

    def test_colon_does_not_strike_back(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Colon(tile_id=1, owner=1)
        result = combat.execute_attack(make_state_with_units(atk, dfn), atk, 1)
        assert result["counter_damage"] == 0

    def test_attacker_killed_by_counter(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Baby(tile_id=1, owner=1)
        atk.hp = 1
        result = combat.execute_attack(make_state_with_units(atk, dfn), atk, 1)
        assert result["attacker_killed"] is True
        assert result["defender_killed"] is False

    def test_failed_attack_has_same_keys(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        ok = combat.execute_attack(state, atk, 1)
        refused = combat.execute_attack(state, atk, 1)  # a déjà attaqué
        assert refused["success"] is False
        assert refused.keys() == ok.keys()


class TestPreviewDamage:
    def test_matches_real_attack(self, combat):
        atk, dfn = Cavalry(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        preview = Combat.preview_damage(state, atk, dfn)
        assert set(preview) == {"damage", "counter_damage"}
        result = combat.execute_attack(state, atk, 1)
        assert preview["damage"] == result["damage"]
        assert preview["counter_damage"] == result["counter_damage"] > 0

    def test_has_no_side_effect(self, capsys):
        atk, dfn = Soldier(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        before = (dict(vars(atk)), dict(vars(dfn)))
        Combat.preview_damage(state, atk, dfn)
        assert (vars(atk), vars(dfn)) == before
        assert capsys.readouterr().out == ""


#  Artillerie

class TestArtillery:
    @pytest.fixture
    def field(self):
        """Artillerie alliée en 0, cible en 2, ennemi en 3, ennemi hors zone en 4."""
        map_ = make_linear_map(5)
        units = {
            0: Artillery(tile_id=0, owner=0),
            2: Soldier(tile_id=2, owner=1),
            3: Colon(tile_id=3, owner=2),
            4: Colon(tile_id=4, owner=1),
        }
        for tile_id, unit in units.items():
            map_.tiles[tile_id].add_unit(unit)
        return MockGameState(map_), units

    def test_splash_hits_neighbours_of_target(self, combat, field):
        state, units = field
        expected = combat.compute_damage(state, units[0], units[3]) * Combat.SPLASH_DAMAGE_RATIO
        result = combat.execute_attack(state, units[0], 2)
        assert result["splash"] == [(units[3], pytest.approx(expected), False)]
        assert units[3].hp == pytest.approx(Colon.BASE_HP - expected)
        assert units[4].hp == Colon.BASE_HP

    def test_splash_spares_allies_and_attacker(self, combat):
        map_ = make_linear_map(4)
        atk, dfn = Artillery(tile_id=1, owner=0), Soldier(tile_id=2, owner=1)
        ally = Soldier(tile_id=3, owner=0)
        for unit in (atk, dfn, ally):
            map_.tiles[unit.tile_id].add_unit(unit)
        dfn.hp = 1  # meurt : aucune riposte ne vient brouiller les PV
        result = combat.execute_attack(MockGameState(map_), atk, 2)
        assert result["splash"] == []
        assert ally.hp == Soldier.BASE_HP
        assert atk.hp == Artillery.BASE_HP

    def test_splash_reports_kills(self, combat, field):
        state, units = field
        units[3].hp = 1
        [(victim, _, killed)] = combat.execute_attack(state, units[0], 2)["splash"]
        assert victim is units[3]
        assert killed is True

    def test_other_units_have_no_splash(self, combat):
        atk, dfn = Soldier(tile_id=0, owner=0), Soldier(tile_id=1, owner=1)
        state = make_state_with_units(atk, dfn)
        assert combat.execute_attack(state, atk, 1)["splash"] == []

    def test_siege_ignores_fort(self, combat, field):
        state, units = field
        base = combat.compute_damage(state, units[0], units[2])
        tile = state.map.tiles[2]
        tile.constructions.append(Construction("Fort", {}, tile))
        assert combat.compute_damage(state, units[0], units[2]) == pytest.approx(base)

    def test_cavalry_is_strong_against_artillery(self):
        assert Combat.EFFECTIVENESS[UnitType.CAVALRY][UnitType.ARTILLERY] == 1.5
