"""
Chiffres des règles, prêts à être cités dans un texte (« {city_spacing} » -> « 5 tuiles »).

Tout vient de config.py et des classes du jeu : l'aide et le tutoriel restent justes quand
l'équilibrage change.
"""

from config import GameConfig as gc
from core.map_size import MapSize
from core.saves import AUTO_COUNT
from core.systems.combat import Combat
from core.systems.economy import CRAFTED_MATERIALS, UNPAID_DAMAGE_RATIO
from core.systems.logistics import Logistics
from core.systems.movement import Movement
from core.systems.research import BASE_SCIENCE
from core.tutorial.stage import (
    PLAYER, SISTER_NAME, capital, city_state, suggested_building, suggested_technology,
)
from ui.labels import biome_label, resource_label, unit_label
from world.biome import Biome
from world.construction import CONSTRUCTION_CLASSES, Port, Road, University
from world.technology import TECH_TREE
from world.unit import UNIT_CLASS_MAP, Phalanx, UnitType

# Unités que l'on peut recruter, dans l'ordre où l'aide les présente
RECRUITS = (
    UnitType.SOLDIER, UnitType.ARCHER, UnitType.CAVALRY, UnitType.ARTILLERY,
    UnitType.COLON, UnitType.BOAT, UnitType.PLANE,
)
TROOPS = (*RECRUITS, UnitType.PHALANX)  # avec celle qui se forme sur la carte


def decimal(number) -> str:
    """Nombre écrit à la française : « 1,25 »."""
    return f"{number:g}".replace(".", ",")


def count(number, word: str) -> str:
    """Nombre et nom accordé : « 1 tuile », « 5 tuiles »."""
    return f"{decimal(number)} {word}{'s' if number >= 2 else ''}"


def percent(ratio: float) -> str:
    return f"{round(100 * ratio)} %"


def cost_label(cost: dict) -> str:
    """Prix en toutes lettres : « 20 or, 4 fer »."""
    return ", ".join(f"{amount} {resource_label(name).lower()}" for name, amount in cost.items())


def favourite_targets(unit_type) -> list:
    """Types d'unités contre lesquels celui-ci est nettement efficace."""
    return [
        target for target, factor in Combat.EFFECTIVENESS.get(unit_type, {}).items() if factor > 1
    ]


def _triangle() -> str:
    """Qui bat qui, parmi les trois unités de base."""
    trio = (UnitType.SOLDIER, UnitType.CAVALRY, UnitType.ARCHER)
    pairs = [
        f"{unit_label(unit).lower()} bat {unit_label(target).lower()}"
        for unit in trio for target in favourite_targets(unit) if target in trio
    ]
    return ", ".join(pairs)


def _strengths() -> str:
    """Toutes les unités avantagées contre d'autres."""
    pairs = [
        (unit, " et ".join(unit_label(target).lower() for target in favourite_targets(unit)))
        for unit in TROOPS
    ]
    return ", ".join(f"{unit_label(unit).lower()} bat {targets}" for unit, targets in pairs if targets)


def _terrain_costs() -> str:
    costs = sorted(Movement.TERRAIN_COSTS.items(), key=lambda item: item[1])
    return ", ".join(
        f"{biome_label(biome).lower()} {decimal(cost)}" for biome, cost in costs
        if biome.name != "BLANK"
    )


def _slow_sailors() -> str:
    """Troupes qu'une seule tuile d'eau occupe tout un tour (un colon n'en fait jamais plus)."""
    names = [
        f"{unit_label(unit).lower()}" for unit in TROOPS
        if UNIT_CLASS_MAP[unit].EMBARKS and not UNIT_CLASS_MAP[unit].WATER_AFFINITY
        and UNIT_CLASS_MAP[unit].MAX_DISTANCE <= Movement.TERRAIN_COSTS[Biome.WATER]
    ]
    return " et ".join(names)


def _terrain_defense() -> str:
    return ", ".join(
        f"{biome_label(biome).lower()} ×{decimal(factor)}"
        for biome, factor in Combat.TERRAIN_DEFENSE_MODIFIER.items()
        if factor > 1
    )


def rule_values(wealth_goal: int = None) -> dict:
    """Chiffres des règles, indépendants de la partie sauf l'or de la victoire par richesse."""
    return {
        "autosaves": AUTO_COUNT,
        "journal_entries": gc.JOURNAL_MAX_ENTRIES,
        # Personnages
        "character_price_min": gc.CHARACTER_BASE_PRICE,
        "character_price_max": gc.CHARACTER_BASE_PRICE + 4 * gc.CHARACTER_STAR_PRICE,
        "character_period": count(gc.CHARACTER_PERIOD, "tour"),
        "group_min": gc.CHARACTER_GROUP_BASE + gc.CHARACTER_GROUP_STEP,
        "group_max": gc.CHARACTER_GROUP_BASE + 3 * gc.CHARACTER_GROUP_STEP,
        "death_capture": f"{round(100 * gc.CHARACTER_DEATH_CAPTURE)} %",
        "death_defeat": f"{round(100 * gc.CHARACTER_DEATH_DEFEAT)} %",
        # Déplacements
        "colon_move": count(UNIT_CLASS_MAP[UnitType.COLON].MAX_DISTANCE, "tuile"),
        "terrain_costs": _terrain_costs(),
        "water_cost": count(Movement.TERRAIN_COSTS[Biome.WATER], "point"),
        "slow_sailors": _slow_sailors(),
        "road_divisor": decimal(Movement.ROAD_COST_DIVISOR),
        # Villes
        "city_spacing": count(gc.CITY_MIN_SPACING, "tuile"),
        "city_radius": count(gc.CITY_EXTENSION_RADIUS, "tuile"),
        "tile_cost": cost_label(gc.TILE_BUY_COST),
        "food_per_inhabitant": gc.CITY_FOOD_PER_INHABITANT,
        "growth_turns": count(gc.CITY_GROWTH_TURNS, "tour"),
        "growth_food": decimal(1 + gc.CITY_GROWTH_SURPLUS_THRESHOLD),
        "tax_inhabitants": count(gc.CITY_INHABITANTS_PER_TAX_GOLD, "habitant"),
        "city_gold": gc.CITY_BASE_PRODUCTION["gold"],
        "crafted": ", ".join(resource_label(name).lower() for name in CRAFTED_MATERIALS),
        # Inventaires
        "city_storage": gc.CITY_STORAGE,
        "city_gold_storage": gc.CITY_GOLD_STORAGE,
        "warehouse_storage": gc.WAREHOUSE_STORAGE[1],
        "warehouse_gold": gc.WAREHOUSE_GOLD_STORAGE[1],
        "warehouse_levels": len(gc.WAREHOUSE_COSTS),
        "warehouse_max": gc.WAREHOUSE_STORAGE[-1],
        "warehouse_max_gold": gc.WAREHOUSE_GOLD_STORAGE[-1],
        "warehouse_cost": cost_label(gc.WAREHOUSE_COSTS[0]),
        "conversion_rate": gc.CITY_CONVERSION_RATE,
        "conversion_speed": count(gc.CITY_CONVERSION_PER_INHABITANT, "unité"),
        "road_cost": cost_label(Road.COST),
        "port_cost": cost_label(Port.COST),
        "port_upkeep": Port.UPKEEP,
        "sea_range": f"{count(gc.SEA_ROUTE_RANGE, 'tuile')} d'eau",
        # Recherche
        "tech_count": len(TECH_TREE),
        "base_science": BASE_SCIENCE,
        "university_science": University.SCIENCE,
        "university_upkeep": University.UPKEEP,
        "university_cost": cost_label(University.COST),
        # Armée
        "phalanx_size": Phalanx.RANKS,
        "soldier_upkeep": f"{UNIT_CLASS_MAP[UnitType.SOLDIER].UPKEEP_COST} or",
        "disband_share": percent(gc.DISBAND_MATERIAL_SHARE),
        "healing": percent(gc.HEALING_RATIO),
        "unpaid": percent(UNPAID_DAMAGE_RATIO),
        "triangle": _triangle(),
        "strengths": _strengths(),
        "counter": percent(Combat.COUNTER_DAMAGE_RATIO),
        "embarked": percent(Combat.EMBARKED_ATTACK[Biome.WATER]),
        "splash": percent(Combat.SPLASH_DAMAGE_RATIO),
        "fort_cut": percent(1 - Combat.FORT_DAMAGE_MODIFIER),
        "terrain_defense": _terrain_defense(),
        "supply_range": count(Logistics.SUPPLY_RANGE, "tuile"),
        "supply_grace": count(Logistics.GRACE_TURNS, "tour"),
        "attrition": percent(Logistics.ATTRITION_RATIO),
        # Diplomatie
        "war_turns": count(gc.WAR_MIN_TURNS, "tour"),
        "truce_turns": count(gc.TRUCE_TURNS, "tour"),
        "alliance_turns": count(gc.ALLIANCE_PEACE_TURNS, "tour"),
        "war_reputation": gc.REPUTATION_WAR,
        "betrayal": gc.REPUTATION_BETRAYAL,
        "distrust": gc.DIPLOMACY_DISTRUST,
        "trade_cost": gc.TRADE_OPENING_GOLD,
        "exchange_lot": gc.EXCHANGE_LOT,
        "resale_turns": count(gc.MARKET_RESALE_TURNS, "tour"),
        "vision_turns": count(gc.VISION_TURNS, "tour"),
        "gift_gold": gc.GIFT_GOLD,
        "gift_influence": gc.GIFT_INFLUENCE,
        "influence_trade": gc.INFLUENCE_TRADE,
        "influence_protector": gc.INFLUENCE_PROTECTOR,
        "influence_keep": gc.INFLUENCE_KEEP,
        "tribute": gc.CITY_STATE_TRIBUTE,
        # Événements et victoires
        "event_grace": count(gc.EVENT_GRACE_TURNS, "tour"),
        "revolt_turns": count(gc.EVENT_DURATIONS["revolt"], "tour"),
        "appease_base": gc.APPEASE_BASE_GOLD,
        "appease_inhabitants": count(gc.APPEASE_INHABITANTS_PER_GOLD, "habitant"),
        "wealth_gold": MapSize.LARGE.wealth_goal if wealth_goal is None else wealth_goal,
        "wealth_turns": count(gc.VICTORY_WEALTH_TURNS, "tour"),
    }


def tutorial_values(state) -> dict:
    """Ce que citent les textes du tutoriel : les règles, et les noms de cette partie."""
    city, building, tech = capital(state), suggested_building(state), suggested_technology(state)
    names = {cls: name for name, cls in CONSTRUCTION_CLASSES.items()}
    known = {k.kingdom_id: k.name for k in state.kingdoms}
    rival = next((k.name for k in state.kingdoms if k.is_ai and not k.is_city_state), "voisins")
    others = [c.name for c in state.get_cities_by_owner(PLAYER)[1:]]
    return {
        **rule_values(MapSize.of(state.map).wealth_goal),
        "capital": city.name if city else "votre ville",
        "sister": others[0] if others else SISTER_NAME,
        "building": names[building[1]] if building else "Fort",
        "tech": tech.name if tech else "",
        "city_state": known.get(city_state(state), "La cité-état"),
        "rival": rival,
    }
