"""Tests unitaires pour core/systems/research.py et les effets économiques."""
import pytest

from core.systems.research import BASE_SCIENCE, Research
from helpers import MockGameState, make_linear_map
from world.city import City
from world.construction import Farm, Mine, Scierie, University
from world.kingdom import Kingdom
from world.technology import TECH_TREE


@pytest.fixture
def state():
    """Royaume 0 avec une ville de quatre tuiles nues, royaume 1 sans ville."""
    state = MockGameState(make_linear_map(4))
    state.kingdoms = [Kingdom(0, "A", (0, 0, 0)), Kingdom(1, "B", (0, 0, 0), is_ai=True)]
    city = City("X", 0, 0, state)
    city.tile_ids = {0, 1, 2, 3}
    state.cities = [city]
    return state


@pytest.fixture
def kingdom(state):
    return state.kingdoms[0]


def build(state, tile_id, cls):
    tile = state.map.tiles[tile_id]
    tile.constructions.append(cls(tile))


class TestChoice:
    def test_available_follows_prerequisites(self, kingdom):
        def ids():
            return {t.id for t in Research.available(kingdom)}

        assert "outillage" in ids() and "monnaie" not in ids()
        kingdom.researched.add("outillage")
        assert "outillage" not in ids() and "monnaie" in ids()

    def test_start(self, kingdom):
        assert Research.start(kingdom, "agriculture")
        assert kingdom.current_research == "agriculture"

    @pytest.mark.parametrize("tech_id", ["monnaie", "inconnue"])
    def test_start_refused(self, kingdom, tech_id):
        assert not Research.start(kingdom, tech_id)
        assert kingdom.current_research is None

    def test_already_researched(self, kingdom):
        kingdom.researched.add("agriculture")
        assert not Research.can_research(kingdom, "agriculture")


class TestScience:
    def test_needs_a_city(self, state):
        assert Research.science_per_turn(state, 0) == BASE_SCIENCE
        assert Research.science_per_turn(state, 1) == 0

    def test_university_needs_gold(self, state):
        build(state, 1, University)
        assert Research.science_per_turn(state, 0) == BASE_SCIENCE
        state.player_resources[0]["gold"] = 1
        assert Research.science_per_turn(state, 0) == BASE_SCIENCE + University.SCIENCE

    def test_science_bonus(self, state, kingdom):
        kingdom.researched.add("ecriture")
        assert Research.science_per_turn(state, 0) == BASE_SCIENCE * 1.25


class TestUpdate:
    def test_completion_keeps_surplus(self, state, kingdom):
        Research.start(kingdom, "agriculture")
        kingdom.research_progress = TECH_TREE["agriculture"].cost - 1
        assert Research.update(state) == [(0, "agriculture")]
        assert kingdom.researched == {"agriculture"}
        assert kingdom.current_research is None
        assert kingdom.research_progress == BASE_SCIENCE - 1

    def test_progress(self, state, kingdom):
        Research.start(kingdom, "agriculture")
        assert Research.update(state) == []
        assert kingdom.research_progress == BASE_SCIENCE

    def test_nothing_without_current_research(self, state, kingdom):
        assert Research.update(state) == []
        assert kingdom.research_progress == 0

    def test_state_without_kingdoms(self):
        assert Research.update(MockGameState(make_linear_map(1))) == []


class TestEconomicEffects:
    @pytest.mark.parametrize("tech_id, building, resource, gain", [
        ("agriculture", Farm, "food", 1),
        ("outillage", Scierie, "wood", 1),
        ("outillage", Mine, "stone", 1),
        ("monnaie", None, "gold", 2),
    ])
    def test_production(self, state, kingdom, tech_id, building, resource, gain):
        city = state.cities[0]
        if building:
            build(state, 1, building)
        city.calculate_production(state.map)
        before = dict(city.production)
        kingdom.researched.add(tech_id)
        city.calculate_production(state.map)
        assert city.production == {**before, resource: before[resource] + gain}

    def test_irrigation_speeds_up_growth(self, state, kingdom):
        def turns_to_grow():
            city = City("Y", 0, 0, state)
            city.production["food"] = 5
            turns = 1
            while not city.update_population(famine=False):
                turns += 1
            return turns

        before = turns_to_grow()
        kingdom.researched.add("irrigation")
        assert (before, turns_to_grow()) == (4, 3)

    def test_get_effect(self, kingdom):
        kingdom.researched.add("monnaie")
        assert Research.get_effect(kingdom, "city_gold_bonus", 0) == 2


class TestQueue:
    @staticmethod
    def _finish(state, kingdom):
        """Termine la recherche en cours, avec 3 points de trop."""
        science = Research.science_per_turn(state, 0)
        kingdom.research_progress = TECH_TREE[kingdom.current_research].cost + 3 - science
        return Research.update(state)

    def test_locked_technology_brings_its_prerequisites_in_order(self, kingdom):
        assert Research.enqueue(kingdom, "logistique")
        plan = Research.plan(kingdom)
        assert plan == ["cartographie", "equitation", "outillage", "monnaie", "logistique"]
        assert (kingdom.current_research, kingdom.research_queue) == (plan[0], plan[1:])

    def test_only_what_is_missing_is_added(self, kingdom):
        kingdom.researched.add("cartographie")
        Research.enqueue(kingdom, "monnaie")
        Research.enqueue(kingdom, "logistique")
        assert Research.plan(kingdom) == ["outillage", "monnaie", "equitation", "logistique"]
        assert not Research.enqueue(kingdom, "monnaie")
        assert not Research.enqueue(kingdom, "cartographie")
        assert not Research.enqueue(kingdom, "inconnue")

    def test_next_one_starts_alone_with_the_surplus(self, state, kingdom):
        Research.enqueue(kingdom, "armures")
        assert self._finish(state, kingdom) == [(0, "forge")]
        assert (kingdom.current_research, kingdom.research_queue) == ("armures", [])
        assert kingdom.research_progress == 3
        Research.update(state)
        assert kingdom.research_progress == 3 + BASE_SCIENCE  # aucun tour de science perdu

    def test_simple_click_replaces_without_a_queue_and_goes_first_with_one(self, kingdom):
        Research.start(kingdom, "forge")
        Research.start(kingdom, "agriculture")
        assert Research.plan(kingdom) == ["agriculture"]
        Research.enqueue(kingdom, "irrigation")
        Research.start(kingdom, "outillage")
        assert Research.plan(kingdom) == ["outillage", "agriculture", "irrigation"]
        assert not Research.start(kingdom, "irrigation")

    def test_removing_takes_what_depends_on_it(self, kingdom):
        Research.enqueue(kingdom, "logistique")
        Research.enqueue(kingdom, "forge")
        assert Research.dependents(kingdom, "outillage") == ["monnaie", "logistique"]
        assert Research.dequeue(kingdom, "outillage")
        assert Research.plan(kingdom) == ["cartographie", "equitation", "forge"]
        Research.dequeue(kingdom, "cartographie")
        assert (kingdom.current_research, kingdom.research_queue) == ("forge", [])
        Research.dequeue(kingdom, "forge")
        assert kingdom.current_research is None and not Research.dequeue(kingdom, "forge")

    def test_moves_respect_prerequisites(self, kingdom):
        Research.enqueue(kingdom, "armures")
        Research.enqueue(kingdom, "agriculture")
        assert "Forge" in Research.move_error(kingdom, "armures", -1)
        assert not Research.move(kingdom, "forge", 1)
        assert not Research.move(kingdom, "forge", -1)
        assert not Research.move(kingdom, "agriculture", 1)
        assert Research.move(kingdom, "agriculture", -1)
        assert Research.move(kingdom, "agriculture", -1)
        assert Research.plan(kingdom) == ["agriculture", "forge", "armures"]

    def test_schedule_is_what_happens(self, state, kingdom):
        build(state, 1, University)
        state.player_resources = {0: {"gold": 50}}
        kingdom.research_progress = 7
        Research.enqueue(kingdom, "philosophie")
        Research.enqueue(kingdom, "agriculture")
        Research.enqueue(kingdom, "astronomie")
        expected, done = Research.schedule(state, kingdom), {}
        for turn in range(1, 2000):
            done.update({tech_id: turn for _, tech_id in Research.update(state)})
            if kingdom.current_research is None:
                break
        assert done == expected and len(done) == 8

    def test_schedule_without_science(self, state, kingdom):
        state.cities = []
        Research.enqueue(kingdom, "monnaie")
        assert Research.schedule(state, kingdom) == {"outillage": None, "monnaie": None}
