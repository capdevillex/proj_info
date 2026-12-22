"""Tests unitaires pour core/systems/economy.py"""
import pytest
from unittest.mock import MagicMock, patch
from world.city import City
from world.construction import University
from world.unit import Soldier, Colon
from world.resources import Resource
from core.systems.economy import UNPAID_DAMAGE_RATIO, UNPAID_MIN_HP, Economy
from helpers import make_tile, MockMap, MockGameState


def make_state_with_cities(cities=None, units=None, player=0):
    """Crée un MockGameState enrichi avec villes et unités."""
    state = MockGameState(MockMap())
    state.cities = cities or []
    state.units = units or []
    state.current_player = player
    return state


def make_city_mock(owner=0, production=None):
    """Crée un mock de City avec une production connue."""
    city = MagicMock()
    city.owner = owner
    city.production = production or {"food": 1, "wood": 0, "stone": 0, "iron": 0, "gold": 1}
    city.calculate_production = MagicMock()
    city.get_constructions_upkeep.return_value = 0
    city.food_consumption = 0
    city.update_population.return_value = 0
    return city


class TestProcessCityProduction:
    def test_city_production_added_to_resources(self):
        econ = Economy()
        city = make_city_mock(owner=0, production={"food": 3, "wood": 2, "stone": 0, "iron": 0, "gold": 5})
        state = make_state_with_cities(cities=[city])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 3
        assert state.player_resources[0]["wood"] == 2
        assert state.player_resources[0]["gold"] == 5

    def test_minimum_supply_is_per_kingdom(self):
        state = make_state_with_cities([make_city_mock(), make_city_mock()])
        Economy().process_city_production(state)
        for material in ("wood", "stone", "iron"):
            assert state.player_resources[0][material] == 1

    def test_storage_limits_harvest_without_destroying_stocks(self):
        state = make_state_with_cities([make_city_mock(), make_city_mock()])
        stock = state.player_resources[0]
        stock.update(wood=64, iron=35, stone=100)
        Economy().process_city_production(state)
        assert stock["wood"] == 65 and stock["iron"] == 35 and stock["stone"] == 100
        state.cities.pop()
        Economy().process_city_production(state)
        assert stock["wood"] == 65 and stock["iron"] == 35 and stock["stone"] == 100

    def test_calculate_production_called(self):
        econ = Economy()
        city = make_city_mock(owner=0)
        state = make_state_with_cities(cities=[city])
        econ.process_city_production(state)
        city.calculate_production.assert_called_once_with(state.map)

    def test_multiple_cities_same_owner_accumulate(self):
        econ = Economy()
        c1 = make_city_mock(owner=0, production={"food": 2, "wood": 0, "stone": 0, "iron": 0, "gold": 0})
        c2 = make_city_mock(owner=0, production={"food": 3, "wood": 1, "stone": 0, "iron": 0, "gold": 0})
        state = make_state_with_cities(cities=[c1, c2])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 5
        assert state.player_resources[0]["wood"] == 1

    def test_creates_resources_for_new_owner(self):
        econ = Economy()
        city = make_city_mock(owner=7, production={"food": 1, "wood": 0, "stone": 0, "iron": 0, "gold": 0})
        state = make_state_with_cities(cities=[city])
        econ.process_city_production(state)
        assert 7 in state.player_resources
        assert state.player_resources[7]["food"] == 1

    def test_different_owners_separate_resources(self):
        econ = Economy()
        c0 = make_city_mock(owner=0, production={"food": 10, "wood": 0, "stone": 0, "iron": 0, "gold": 0})
        c1 = make_city_mock(owner=1, production={"food": 5, "wood": 0, "stone": 0, "iron": 0, "gold": 0})
        state = make_state_with_cities(cities=[c0, c1])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 10
        assert state.player_resources[1]["food"] == 5

    def test_no_cities_no_change(self):
        econ = Economy()
        state = make_state_with_cities(cities=[])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 0


class TestEconomyUpdate:
    def test_unit_upkeep_deducted_from_current_player(self):
        econ = Economy()
        u = Soldier(tile_id=0, owner=0)
        state = make_state_with_cities(units=[u], player=0)
        state.player_resources[0]["gold"] = 10
        econ.update(state)
        # Upkeep du Soldier = 1
        assert state.player_resources[0]["gold"] == 10 - Soldier.UPKEEP_COST

    def test_other_player_units_not_deducted(self):
        econ = Economy()
        u = Soldier(tile_id=0, owner=1)  # propriétaire 1
        state = make_state_with_cities(units=[u], player=0)
        state.player_resources[0]["gold"] = 10
        econ.update(state)
        # L'unité appartient au joueur 1, pas 0 → aucune déduction sur joueur 0
        assert state.player_resources[0]["gold"] == 10

    def test_multiple_units_cumulative_upkeep(self):
        econ = Economy()
        u1 = Soldier(tile_id=0, owner=0)
        u2 = Colon(tile_id=1, owner=0)
        state = make_state_with_cities(units=[u1, u2], player=0)
        state.player_resources[0]["gold"] = 50
        econ.update(state)
        # Soldier upkeep=1, Colon upkeep=10
        expected = 50 - Soldier.UPKEEP_COST - Colon.UPKEEP_COST
        assert state.player_resources[0]["gold"] == expected

    def test_update_calls_process_city_production(self):
        econ = Economy()
        city = make_city_mock(owner=0, production={"food": 2, "wood": 0, "stone": 0, "iron": 0, "gold": 0})
        state = make_state_with_cities(cities=[city], player=0)
        econ.update(state)
        # La production de la ville doit avoir été traitée
        city.calculate_production.assert_called_once()

    def test_every_kingdom_pays_its_upkeep(self):
        econ = Economy()
        state = make_state_with_cities(units=[Soldier(0, owner=0), Soldier(1, owner=1)], player=0)
        state.player_resources[0]["gold"] = 10
        state.player_resources[1] = {"food": 0, "wood": 0, "stone": 0, "iron": 0, "gold": 7}
        econ.update(state)
        assert state.player_resources[0]["gold"] == 10 - Soldier.UPKEEP_COST
        assert state.player_resources[1]["gold"] == 7 - Soldier.UPKEEP_COST

    def test_construction_upkeep_deducted(self):
        tile = make_tile(0)
        tile.constructions.append(University(tile))
        state = MockGameState(MockMap({0: tile}))
        state.cities = [City("X", 0, 0, state)]
        state.player_resources[0]["gold"] = 10
        Economy().process_upkeep(state)
        assert state.player_resources[0]["gold"] == 10 - University.UPKEEP

    def test_gold_never_goes_negative(self):
        """Un royaume insolvable vide son trésor, sans dette."""
        econ = Economy()
        u = Colon(tile_id=0, owner=0)  # upkeep=10
        state = make_state_with_cities(units=[u], player=0)
        state.player_resources[0]["gold"] = 5
        econ.update(state)
        assert state.player_resources[0]["gold"] == 0


class TestUnpaidUpkeep:
    """Une solde impayée affaiblit l'armée sans jamais la détruire."""

    def make_state(self, *units, gold=0, cities=True):
        state = make_state_with_cities(units=list(units), cities=[make_city_mock()] if cities else [])
        state.player_resources[0]["gold"] = gold
        return state

    def test_paid_army_keeps_its_health(self):
        unit = Soldier(0, owner=0)
        Economy().process_upkeep(self.make_state(unit, gold=Soldier.UPKEEP_COST))
        assert unit.hp == Soldier.BASE_HP

    def test_damage_follows_the_unpaid_share(self):
        nothing_paid, half_paid = Soldier(0, owner=0), [Soldier(0, owner=0), Soldier(1, owner=0)]
        Economy().process_upkeep(self.make_state(nothing_paid))
        Economy().process_upkeep(self.make_state(*half_paid, gold=Soldier.UPKEEP_COST))
        assert nothing_paid.hp == pytest.approx(Soldier.BASE_HP * (1 - UNPAID_DAMAGE_RATIO))
        for unit in half_paid:
            assert unit.hp == pytest.approx(Soldier.BASE_HP * (1 - UNPAID_DAMAGE_RATIO / 2))

    def test_long_bankruptcy_never_kills(self):
        unit = Soldier(0, owner=0)
        state = self.make_state(unit)
        for _ in range(50):
            Economy().process_upkeep(state)
        assert unit.hp == UNPAID_MIN_HP and state.units == [unit]

    def test_kingdom_without_a_city_is_spared(self):
        unit = Soldier(0, owner=0)
        Economy().process_upkeep(self.make_state(unit, cities=False))
        assert unit.hp == Soldier.BASE_HP

    def test_colons_and_other_kingdoms_are_spared(self):
        colon, rival = Colon(0, owner=0), Soldier(1, owner=1)
        state = self.make_state(colon, rival)
        state.player_resources[1] = {"gold": 10}
        Economy().process_upkeep(state)
        assert colon.hp == Colon.BASE_HP and rival.hp == Soldier.BASE_HP


class TestProcessPopulation:
    """Villes réelles sans tuile : 1 nourriture produite par tour et par ville."""

    def _make_state(self, *populations, food=0):
        state = MockGameState(MockMap())
        for population in populations:
            city = City("X", 0, 0, state)
            city.population = population
            state.cities.append(city)
        state.player_resources[0]["food"] = food
        return state

    def test_new_city_is_self_sufficient(self):
        state = self._make_state(1)
        for _ in range(30):
            Economy().update(state)
        assert state.cities[0].population == 1
        assert state.player_resources[0]["food"] == 0

    def test_stock_covers_deficit(self):
        state = self._make_state(4, food=10)
        Economy().update(state)
        assert state.player_resources[0]["food"] == 10 + 1 - 4
        assert state.cities[0].population == 4

    def test_famine_empties_stock_and_kills(self):
        state = self._make_state(4, food=1)
        Economy().update(state)
        assert state.player_resources[0]["food"] == 0
        assert state.cities[0].population == 3

    def test_famine_spares_self_sufficient_cities(self):
        state = self._make_state(4, 1)
        Economy().update(state)
        assert [c.population for c in state.cities] == [3, 1]

    def test_famine_stops_at_one_inhabitant(self):
        state = self._make_state(4)
        for _ in range(10):
            Economy().update(state)
        assert state.cities[0].population == 1
