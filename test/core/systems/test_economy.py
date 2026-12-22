"""Tests unitaires pour core/systems/economy.py"""
import pytest
from config import GameConfig as gc
from world.city import City
from world.construction import Road, University
from world.unit import Soldier, Colon
from world.resources import Resource
from core.systems.economy import UNPAID_DAMAGE_RATIO, UNPAID_MIN_HP, Economy
from helpers import make_linear_map, make_tile, MockMap, MockGameState


def make_state_with_cities(cities=None, units=None, player=0):
    """Crée un MockGameState enrichi avec villes et unités."""
    state = MockGameState(MockMap())
    state.cities = cities or []
    state.units = units or []
    state.current_player = player
    return state


class FixedCity(City):
    """Ville réelle dont la production ne dépend pas de la carte."""

    def __init__(self, owner, production):
        super().__init__("X", owner, 0, None)
        self.fixed_production = production
        self.population = 0  # ne mange pas

    def calculate_production(self, game_map):
        self.production = dict(self.fixed_production)

    def update_population(self, famine):
        return 0


def make_city(owner=0, **production):
    return FixedCity(owner, {**dict.fromkeys(("food", "wood", "stone", "iron", "gold"), 0), **production})


class TestProcessCityProduction:
    def test_city_production_added_to_resources(self):
        econ = Economy()
        city = make_city(owner=0, food=3, wood=2, gold=5)
        state = make_state_with_cities(cities=[city])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 3
        assert state.player_resources[0]["wood"] == 2
        assert state.player_resources[0]["gold"] == 5

    def test_every_city_crafts_some_materials(self):
        state = make_state_with_cities([make_city(), make_city(wood=4)])
        Economy().process_city_production(state)
        assert [c.stock["wood"] for c in state.cities] == [1, 4]
        assert state.player_resources[0]["iron"] == 2

    def test_surplus_beyond_the_capacity_is_lost(self):
        city = make_city(food=50, wood=5, gold=300)
        Economy().update(make_state_with_cities([city]))
        assert city.stock == {
            "food": gc.CITY_STORAGE, "wood": 5, "stone": 1, "iron": 1, "gold": gc.CITY_GOLD_STORAGE
        }

    def test_multiple_cities_same_owner_accumulate(self):
        econ = Economy()
        c1 = make_city(owner=0, food=2)
        c2 = make_city(owner=0, food=3, wood=1)
        state = make_state_with_cities(cities=[c1, c2])
        econ.process_city_production(state)
        assert state.player_resources[0]["food"] == 5
        assert [c1.stock["food"], c2.stock["food"]] == [2, 3]

    def test_different_owners_separate_resources(self):
        state = make_state_with_cities([make_city(owner=0, food=10), make_city(owner=1, food=5)])
        state.player_resources = {0: {}, 1: {}}
        Economy().process_city_production(state)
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

    def test_upkeep_is_shared_between_cities(self):
        cities = [make_city(), make_city(), make_city()]
        state = make_state_with_cities(cities, [Soldier(0) for _ in range(10)])
        for city, gold in zip(cities, (0, 10, 30)):
            city.stock["gold"] = gold
        Economy().process_upkeep(state)
        assert sum(c.stock["gold"] for c in cities) == 30
        assert cities[0].stock["gold"] == 0 and cities[1].stock["gold"] >= 7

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
        state = make_state_with_cities(units=list(units), cities=[make_city()] if cities else [])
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

    def test_famine_is_local(self):
        """Sans route, l'abondance d'une ville n'en nourrit pas une autre."""
        state = self._make_state(4, 4)
        state.cities[1].stock["food"] = 20
        Economy().update(state)
        assert [c.population for c in state.cities] == [3, 4]

    def _make_linked_state(self, *populations):
        """Mêmes villes sur des tuiles voisines, avec une route au centre de chacune."""
        state = self._make_state(*populations)
        state.map = make_linear_map(len(populations))
        for i, city in enumerate(state.cities):
            city.center_tile_id, city.tile_ids = i, {i}
            state.map.tiles[i].constructions.append(Road(state.map.tiles[i]))
        return state

    def test_linked_cities_feed_each_other(self):
        state = self._make_linked_state(4, 4)
        state.cities[1].stock["food"] = 6
        Economy().update(state)
        assert [c.population for c in state.cities] == [4, 4]
        assert state.player_resources[0]["food"] == 0
        Economy().update(state)
        assert [c.population for c in state.cities] == [3, 3]

    def test_a_network_famine_spares_a_city_that_feeds_itself(self):
        state = self._make_linked_state(4, 1)
        state.cities[1].growth = 2
        Economy().update(state)
        assert [c.population for c in state.cities] == [3, 1]
        assert state.cities[1].growth == 0  # mais elle ne croît pas

    def test_famine_stops_at_one_inhabitant(self):
        state = self._make_state(4)
        for _ in range(10):
            Economy().update(state)
        assert state.cities[0].population == 1
