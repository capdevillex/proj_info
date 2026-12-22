"""
Anticipation économique : simulation légère des premières dizaines de tours d'une ville.

Le premier emplacement décide de l'ouverture : une ville sans nourriture ni or ne gagne
que son revenu de base et reste bloquée. Plutôt que de noter un site par une somme pondérée,
on déroule un modèle réduit de l'économie (achat de tuiles, fermes, croissance, impôts) et
on compare l'or accumulé à l'échéance.
"""

from typing import Dict, Iterable, List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.placement import resource_level
from world.biome import Biome
from world.construction import Farm, Mine
from world.resources import Resource

# Âges auxquels une ville s'agrandit gratuitement
FREE_TILE_AGES = frozenset(gc.CITY_MIN_TURN_EXTENTION_AVAILABLE)
TILE_COST = gc.TILE_BUY_COST["gold"]


class TileYield(NamedTuple):
    """Production d'une tuile, nue puis bâtie."""

    food: float = 0.0
    gold: float = 0.0
    wood: float = 0.0
    stone: float = 0.0
    built_food: float = 0.0  # supplément une fois la ferme ou la mine bâtie
    built_gold: float = 0.0


# Rendement moyen supposé d'une tuile non découverte
UNKNOWN_YIELD = TileYield(food=0.45, gold=0.03, wood=0.25, stone=0.35, built_food=0.4, built_gold=0.03)


def tile_yield(tile) -> TileYield:
    """Production d'une tuile découverte."""
    if tile.resource == Resource.NONE or tile.is_water():
        return TileYield()
    level = resource_level(tile)
    kind = tile.resource.name[:-1]
    if kind == "FOOD":
        farmable = tile.biome in (Biome.PLAIN, Biome.FOREST)
        return TileYield(food=level, built_food=level if farmable else 0)
    if kind == "GOLD":
        return TileYield(gold=level, built_gold=level)
    if kind == "WOOD":
        return TileYield(wood=level)
    if kind == "STONE":
        return TileYield(stone=level)
    return TileYield()


def city_outlook(center: TileYield, around: Iterable[TileYield], turns: int,
                 stock: Optional[Dict[str, float]] = None) -> float:
    """Or gagné en `turns` tours par une ville neuve isolée, dépenses en tuiles comprises.

    Args:
        center: rendement de la tuile centrale, acquise d'emblée.
        around: rendements des tuiles annexables.
        turns: durée simulée.
        stock: ressources du royaume à la fondation (par défaut, celles d'un début de partie).
    """
    owned: List[Tuple[TileYield, bool]] = [(center, False)]  # (rendement, bâtie)
    options = list(around)
    stock = gc.START_RESOURCES if stock is None else stock
    gold, wood, stone = (float(stock.get(name, 0)) for name in ("gold", "wood", "stone"))
    base, earned = gc.CITY_BASE_PRODUCTION, 0.0
    population, growth = 1, 0
    for age in range(1, turns + 1):
        food = base["food"] + sum(y.food + (y.built_food if built else 0) for y, built in owned)
        income = base["gold"] + (population - 1) // gc.CITY_INHABITANTS_PER_TAX_GOLD
        income += sum(y.gold + (y.built_gold if built else 0) for y, built in owned)
        gold += income
        earned += income
        wood += base["wood"] + sum(y.wood for y, _ in owned)
        stone += base["stone"] + sum(y.stone for y, _ in owned)

        if (food - population) / population > gc.CITY_GROWTH_SURPLUS_THRESHOLD:
            growth += 1
            if growth >= gc.CITY_GROWTH_TURNS:
                population, growth = population + 1, 0
        else:
            growth = 0

        def interest(y: TileYield) -> float:
            """Intérêt d'une tuile, selon ce qui manque le plus à la ville."""
            starving = food < 1.5 * population + 2
            no_wood = not any(o.wood for o, _ in owned)
            return 2 * y.gold + (y.food if starving else 0.2 * y.food) + (1.2 if no_wood else 0.1) * min(1, y.wood)

        while gold >= TILE_COST and options:
            best = max(options, key=interest)
            if interest(best) <= 0:
                break
            options.remove(best)
            owned.append((best, False))
            gold -= TILE_COST
        if age in FREE_TILE_AGES and options:
            # Le hasard choisit la tuile : on ajoute un rendement moyen
            n = len(options)
            owned.append((TileYield(*(sum(column) / n for column in zip(*options))), False))

        for i, (y, built) in enumerate(owned):
            if built:
                continue
            if y.built_gold > 0 and wood >= Mine.COST["wood"] and stone >= Mine.COST["stone"]:
                wood, stone = wood - Mine.COST["wood"], stone - Mine.COST["stone"]
            elif y.built_food > 0 and wood >= Farm.COST["wood"]:
                wood -= Farm.COST["wood"]
            else:
                continue
            owned[i] = (y, True)
    return earned
