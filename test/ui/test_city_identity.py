"""Identité du propriétaire dans les étiquettes et infobulles de villes."""
from types import SimpleNamespace

import pygame
import pytest

from ui.labels import kingdom_kind_label, kingdom_map_label
from ui.renderer import RenderPipeline
from ui.tooltip_content import city_section
from world.kingdom import Kingdom


@pytest.mark.parametrize("kingdom, expected", [
    (Kingdom(0, "Alice", (1, 2, 3)), "Humain · Alice"),
    (Kingdom(1, "Barbares", (1, 2, 3), is_ai=True, ai_params={"profile": "agressif"}), "IA · Barbares · Agressif"),
    (Kingdom(2, "Marchands", (1, 2, 3), is_ai=True, ai_params={"profile": "batisseur"}), "IA · Marchands · Bâtisseur"),
    (Kingdom(3, "Sparte", (1, 2, 3), is_ai=True, is_city_state=True), "Cité-État · Sparte"),
    (Kingdom(4, "Bot", (1, 2, 3), is_ai=True, ai_params={"strategy": "basic", "profile": "agressif"}), "IA · Bot"),
    (Kingdom(5, "Bot", (1, 2, 3), is_ai=True, ai_params={"profile": "absent"}), "IA · Bot · Équilibré"),
    (None, "Royaume inconnu"),
])
def test_kingdom_kind(kingdom, expected):
    assert kingdom_kind_label(kingdom) == expected


def test_city_tooltip_shows_owner_identity():
    kingdom = Kingdom(1, "Barbares", (1, 2, 3), is_ai=True, ai_params={"profile": "agressif"})
    state = SimpleNamespace(kingdoms=[kingdom], current_player=0)
    city = SimpleNamespace(owner=1, name="Rome", population=1, age=0)
    assert any(line == "IA · Barbares · Agressif" for line, _ in city_section(state, city).lines)


def test_city_label_cache_includes_owner_identity():
    pygame.font.init()
    renderer = RenderPipeline.__new__(RenderPipeline)
    renderer._labels = {}
    renderer.font = renderer._small_font = pygame.font.Font(None, 18)
    city = SimpleNamespace(name="Rome")
    renderer._city_label(city, (100, 100, 100), False, "Humain · Alice")
    renderer._city_label(city, (100, 100, 100), False, "IA · Barbares · Agressif")
    assert len(renderer._labels) == 2


def test_short_labels_on_map():
    assert kingdom_map_label(Kingdom(3, "Tyr", (1, 2, 3), is_ai=True, is_city_state=True)) == "Cité-État"
    assert kingdom_map_label(Kingdom(1, "Barbares", (1, 2, 3), is_ai=True)) == "IA Barbares"
    assert kingdom_map_label(Kingdom(0, "Joueur 1", (1, 2, 3))) == "J1"
