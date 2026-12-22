"""Tests du délai, du placement et du contenu des infobulles."""
import math
from types import SimpleNamespace

import pytest

from core.systems.combat import Combat
from helpers import MockGameState, make_linear_map
from ui.labels import names_label
from ui.tooltip import Tooltip, place_tooltip
from ui.tooltip_content import (
    attack_sections,
    city_section,
    construction_lines,
    cost_section,
    hover_sections,
    missing_resources,
    tile_movement_cost,
    tile_section,
    unit_section,
)
from ui.view_mode import ViewMode
from world.biome import Biome
from world.city import City
from world.construction import CONSTRUCTION_CLASSES, Port, Road
from world.kingdom import Kingdom
from world.resources import Resource
from world.unit import Merchant, Archer, Artillery, Boat, Cavalry, Soldier

BOUNDS = (0, 0, 800, 600)


@pytest.fixture
def state():
    """Trois tuiles entièrement visibles."""
    return MockGameState(make_linear_map(3))


@pytest.fixture
def city(state):
    city = City("Nova", 0, 0, state)
    city.tile_ids, city.population, city.age = {0, 1}, 2, 1
    city.production = {"food": 3, "wood": 0, "gold": 1}
    state.cities.append(city)
    return city


@pytest.mark.parametrize("names, expected", [
    (["Nova"], "Nova"),
    (["Nova", "Eden", "Tyr"], "Nova, Eden et Tyr"),
    (["Nova", "Eden", "Prospérité"], "Nova et 2 autres"),
    (["Auffrac-les-Congères", "Eden"], "2 autres villes"),
])
def test_names_fit_in_a_line(names, expected):
    assert names_label(names, 18) == expected


def text_of(*sections):
    return "\n".join(
        line for s in sections for line in (s.title, *(text for text, _ in s.lines))
    )


class TestPlacement:
    def test_below_right_of_the_cursor(self):
        x, y = place_tooltip((100, 100), (200, 80), BOUNDS)
        assert x > 100 and y > 100

    @pytest.mark.parametrize("mouse", [(0, 0), (799, 0), (0, 599), (799, 599), (400, 300)])
    def test_stays_on_screen(self, mouse):
        x, y = place_tooltip(mouse, (300, 200), BOUNDS)
        assert 0 <= x <= 500 and 0 <= y <= 400

    def test_flipping_does_not_cover_the_cursor(self):
        x, y = place_tooltip((790, 590), (300, 200), BOUNDS)
        assert x + 300 < 790 and y + 200 < 590


    def test_avoids_the_menu_on_either_side(self):
        x, _ = place_tooltip((150, 100), (200, 80), BOUNDS, avoid_x=(100, 300))
        assert x >= 300
        x, _ = place_tooltip((700, 100), (200, 80), BOUNDS, avoid_x=(560, 780))
        assert x + 200 <= 560


class TestDelay:
    def test_changing_target_restarts_the_delay(self):
        tooltip = Tooltip(delay=0.3)
        tooltip.update("a", 0.1)
        tooltip.update("a", 0.3)
        assert tooltip.visible
        tooltip.update("b", 0.3)
        assert not tooltip.visible

    def test_nothing_hovered(self):
        tooltip = Tooltip(delay=0.0)
        tooltip.update(None, 1.0)
        assert not tooltip.visible


class TestTile:
    def test_describes_known_tile(self, state, city):
        tile = state.map.tiles[1]
        tile.resource = Resource.WOOD2
        tile.constructions.append(SimpleNamespace(name="Scierie"))
        text = text_of(tile_section(state, tile))
        for expected in ("Plaine", "Bois 2", "Scierie", "Nova", "Déplacement"):
            assert expected in text

    def test_unknown_tile_reveals_nothing(self, state, city):
        state.use_ti = True
        state.discovered = 0
        tile = state.map.tiles[0]
        tile.resource = Resource.GOLD3
        tile.units = [Soldier(0, owner=1)]
        assert text_of(*hover_sections(state, tile)) == "Terra incognita\nZone inexplorée"

    def test_fog_hides_units_and_city_details(self, state, city):
        city.owner = 1
        state.use_fow = True
        state.visibility = 0
        tile = state.map.tiles[0]
        tile.units = [Soldier(0, owner=1)]
        sections = hover_sections(state, tile)
        assert len(sections) == 1
        assert "Hors de vue" in text_of(*sections)

    def test_movement_cost_depends_on_the_unit(self, state):
        tile = state.map.tiles[0]
        tile.biome = Biome.MOUNTAIN
        assert tile_movement_cost(tile) == 2.0
        assert tile_movement_cost(tile, Cavalry(0)) == 2.5
        assert math.isinf(tile_movement_cost(tile, Boat(0)))


class TestUnit:
    def test_stats(self, state):
        unit = Soldier(0, owner=0)
        unit.hp = 41.2
        text = text_of(unit_section(state, unit))
        assert f"PV : 42/{Soldier.BASE_HP}" in text
        assert f"Attaque : {Soldier.BASE_ATTACK}" in text
        assert f"Défense : {Soldier.BASE_DEFENSE}" in text
        assert "Portée : 1" in text

    def test_turn_state_only_for_controlled_units(self, state):
        unit = Soldier(0, owner=1)
        unit.has_moved = True
        unit.turns_without_supply = 2
        assert "bougé" not in text_of(unit_section(state, unit))
        text = text_of(unit_section(state, unit, ViewMode.ADMIN))
        assert "bougé" in text and "Sans ravitaillement : 2 tours" in text


    def test_out_of_supply_before_the_first_missed_turn(self, state):
        unit = Soldier(0, owner=0)
        state.map.tiles[0].units = [unit]
        sections = hover_sections(state, state.map.tiles[0], is_out_of_supply=lambda u: u is unit)
        assert "Hors ravitaillement" in text_of(*sections)
        assert "ravitaillement" not in text_of(*hover_sections(state, state.map.tiles[0]))


class TestAttack:
    @staticmethod
    def place(state, unit):
        state.map.tiles[unit.tile_id].units.append(unit)
        return unit

    def preview(self, state, attacker, tile_id=1):
        return text_of(*attack_sections(state, attacker, state.map.tiles[tile_id]))

    def test_damage_and_counter_attack(self, state):
        attacker = self.place(state, Soldier(0, owner=0))
        defender = self.place(state, Soldier(1, owner=1))
        expected = Combat.preview_damage(state, attacker, defender)
        text = self.preview(state, attacker)
        assert f"Dégâts infligés : {expected['damage']:.0f}" in text
        assert f"Riposte : {expected['counter_damage']:.1f}".removesuffix(".0") in text
        assert "mortel" not in text
        assert defender.hp == Soldier.BASE_HP

    def test_deadly_outcomes(self, state):
        attacker = self.place(state, Soldier(0, owner=0))
        defender = self.place(state, Soldier(1, owner=1))
        attacker.hp = 0.1
        assert "(mortelle)" in self.preview(state, attacker)
        attacker.hp, defender.hp = Soldier.BASE_HP, 0.1
        text = self.preview(state, attacker)
        assert "(mortels)" in text and "Riposte : aucune" in text

    def test_no_counter_attack_out_of_range(self, state):
        attacker = self.place(state, Archer(0, owner=0))
        self.place(state, Soldier(2, owner=1))
        assert "Riposte : aucune" in self.preview(state, attacker, tile_id=2)

    def test_splash_does_not_reveal_hidden_units(self, state):
        attacker = self.place(state, Artillery(0, owner=0))
        self.place(state, Soldier(1, owner=1))
        self.place(state, Archer(2, owner=1))
        assert "Zone, Archer" in self.preview(state, attacker)
        state.use_fow = True
        state.visibility = 0b011
        assert "Zone" not in self.preview(state, attacker)

    def test_nothing_when_the_attack_is_impossible(self, state):
        attacker = self.place(state, Soldier(0, owner=0))
        assert attack_sections(state, attacker, state.map.tiles[1]) == []
        self.place(state, Soldier(1, owner=1))
        attacker.has_attacked = True
        assert attack_sections(state, attacker, state.map.tiles[1]) == []


class TestCity:
    def test_own_city(self, state, city):
        text = text_of(city_section(state, city))
        for expected in ("Nova", "Population : 2", "Âge : 1 tour", "Nourriture +3", "Or +1"):
            assert expected in text
        assert "Bois +" not in text

    def test_enemy_production_is_hidden(self, state, city):
        city.owner = 1
        assert "Production" not in text_of(city_section(state, city))
        assert "Production" in text_of(city_section(state, city, ViewMode.ADMIN))


class TestCost:
    def test_missing_resources(self):
        assert missing_resources({"wood": 5, "stone": 2}, {"wood": 3, "stone": 2}) == {"wood": 2}
        assert missing_resources({"iron": 1}, {}) == {"iron": 1}

    def test_section_tells_what_is_missing(self):
        text = text_of(cost_section("Mine", {"wood": 5, "stone": 2}, {"wood": 3, "stone": 9}))
        assert "Bois : 5 (manque 2)" in text
        assert "Pierre : 2" in text and "Pierre : 2 (" not in text


class TestConstruction:
    @staticmethod
    def lines(state, name):
        cls = CONSTRUCTION_CLASSES[name]
        return "\n".join(text for text, _ in construction_lines(state, cls, state.map.tiles[0]))

    def test_production_depends_on_the_tile_and_technologies(self, state):
        state.map.tiles[0].resource = Resource.FOOD2
        assert "Par tour : Nourriture +2" in self.lines(state, "Ferme")
        state.kingdoms = [Kingdom(0, "Joueur", (0, 0, 0), researched={"agriculture"})]
        assert "Par tour : Nourriture +3" in self.lines(state, "Ferme")

    def test_university_upkeep(self, state):
        text = self.lines(state, "Université")
        assert "Science +3" in text and "Entretien : 6 or par tour" in text

    @pytest.mark.parametrize("name, effect", [("Route", "divisé par 2"), ("Fort", "-50 %")])
    def test_special_effects(self, state, name, effect):
        text = self.lines(state, name)
        assert effect in text and "Entretien : aucun" in text

    def test_every_construction_has_an_effect(self, state):
        for name in CONSTRUCTION_CLASSES:
            assert len(self.lines(state, name).splitlines()) >= 2, name


class TestPort:
    """Villes Nova (tuile 0) et Eden (tuile 2) de part et d'autre de la tuile d'eau 1."""

    @pytest.fixture
    def strait(self, state, city):
        state.map.tiles[1].biome = Biome.WATER
        city.tile_ids = {0}
        state.cities.append(City("Eden", 0, 2, state))
        return state

    @staticmethod
    def build(state, *tile_ids, cls=Port):
        for tile_id in tile_ids:
            tile = state.map.tiles[tile_id]
            tile.constructions.append(cls(tile))

    def site(self, state):
        return TestConstruction.lines(state, "Port")

    def test_site_tells_what_it_would_link(self, strait):
        text = self.site(strait)
        assert "3 tuiles d'eau" in text and "Entretien : 1 or par tour" in text
        assert "Il faudra aussi un port à Eden" in text
        self.build(strait, 2)
        assert "Reliera Eden" in self.site(strait)
        self.build(strait, 0)
        assert "Partage déjà avec Eden" in self.site(strait)

    def test_site_ignores_rivals_and_unknown_waters(self, strait):
        strait.use_ti, strait.discovered = True, 0b101
        assert "Aucune autre de vos villes" in self.site(strait)
        strait.use_ti = False
        strait.cities[1].owner = 1
        assert "Aucune autre de vos villes" in self.site(strait)

    def test_tile_names_the_linked_cities(self, strait):
        self.build(strait, 0)
        assert "Aucun autre port" in text_of(tile_section(strait, strait.map.tiles[0]))
        self.build(strait, 2)
        assert "Route maritime vers Eden" in text_of(tile_section(strait, strait.map.tiles[0]))

    def test_rival_links_stay_hidden_until_discovered(self, strait):
        self.build(strait, 0, 2)
        for city in strait.cities:
            city.owner = 1
        assert "vers Eden" in text_of(tile_section(strait, strait.map.tiles[0]))
        strait.use_ti, strait.discovered = True, 0b011
        text = text_of(tile_section(strait, strait.map.tiles[0]))
        assert "Construction : Port" in text and "Eden" not in text and "Aucun autre" not in text


class TestInventory:
    def test_own_city_shows_its_stock(self, state, city):
        city.warehouse = 1
        city.stock["wood"] = 12
        text = text_of(city_section(state, city))
        assert "Entrepôt niveau 1" in text and "Bois 12/30" in text
        assert "Inventaire :" in text and "Or du royaume : 0/125" in text

    def test_linked_cities_show_their_common_stock(self, state, city):
        other = City("Eden", 0, 2, state)
        state.cities.append(other)
        city.stock["wood"], other.stock["wood"], other.stock["gold"] = 12, 5, 30
        text = text_of(city_section(state, city))
        assert "Bois 12/20" in text and "Or du royaume : 30/200" in text and "Eden" not in text
        for tile in state.map.tiles.values():
            tile.constructions.append(Road(tile))
        text = text_of(city_section(state, city))
        assert "Inventaire partagé avec Eden :" in text and "Bois 17/40" in text

    def test_enemy_stock_is_hidden(self, state, city):
        city.owner = 1
        assert "Inventaire" not in text_of(city_section(state, city))

    def test_merchant_cargo(self, state, city):
        merchant = Merchant(0, owner=0)
        assert "Sans cargaison" in text_of(unit_section(state, merchant))
        merchant.cargo, merchant.target_id = {"wood": 8}, city.id
        text = text_of(unit_section(state, merchant))
        assert "Cargaison : Bois 8" in text and city.name in text
