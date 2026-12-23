"""
Contenu des infobulles : fonctions pures, séparées du dessin (voir ui/tooltip.py).

Les attributs qui n'existent pas sur tous les objets (ou pas encore) sont lus avec un
défaut, et leur ligne est omise s'ils sont absents.
"""

import math
from dataclasses import dataclass

from config import GameConfig as gc
from core.memory import known_state
from core.occupation import occupier
from core.relations import are_hostile
from core.ruins import INTACT, appearance
from core.systems.combat import Combat
from core.systems.diplomacy import name_of
from core.systems.healing import planned_healing
from core.systems.movement import Movement
from core.systems.networks import network_of
from core.systems.orders import next_stop
from core.systems.sea_routes import has_port, sea_reach
from core.treasury import MATERIALS
from ui.diplomacy_content import owner_color, relation_line
from ui.labels import biome_label, kingdom_kind_label, names_label, resource_label, tile_resource_label, unit_label
from ui.palette import C_BLUE_ACC, C_GOLD, C_GREEN, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM
from ui.sea_lanes import known_routes
from ui.unrest_content import unrest_lines
from ui.view_mode import (
    ViewMode, can_control, is_kingdom_known, is_tile_known, is_tile_visible, visible_units,
)
from world.city import BUILDING_TECH_BONUSES
from world.technology import kingdom_effect
from world.unit import UnitType

Line = tuple[str, tuple]  # (texte, couleur)

_PRODUCTION_PER_LINE = 2  # ressources affichées par ligne de production
_NAMES_CHARS = 26  # longueur d'une énumération de villes
_LOW_HP_RATIO = 0.35  # en dessous, les PV s'affichent en rouge


@dataclass(frozen=True)
class TooltipSection:
    """Un bloc d'infobulle : un titre et des lignes colorées."""

    title: str
    lines: tuple[Line, ...] = ()
    title_color: tuple = C_TEXT_BRIGHT


def _number(value: float) -> str:
    """Formate un nombre sans décimale inutile (2.0 -> « 2 », 1.5 -> « 1.5 »)."""
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _turns(count: int) -> str:
    return f"{count} tour{'s' if count > 1 else ''}"


def kingdom_name(state, owner: int) -> str:
    """Nom du royaume, ou un nom générique s'il n'est ni enregistré ni rencontré."""
    if not is_kingdom_known(state, owner):
        return "inconnu"
    for kingdom in getattr(state, "kingdoms", ()):
        if kingdom.kingdom_id == owner:
            return kingdom.name
    return f"Royaume {owner + 1}"


def _owner_line(state, owner: int) -> Line:
    return f"Royaume : {kingdom_name(state, owner)}", owner_color(state, owner)


def _relation_lines(state, owner: int) -> list[Line]:
    """Relation du joueur courant avec un autre royaume, rien pour le sien."""
    if owner == state.current_player or not is_kingdom_known(state, owner):
        return []
    return [relation_line(state, state.current_player, owner)]


def city_owning_tile(state, tile_id: int):
    """Ville dont la tuile fait partie du territoire, ou None."""
    return next((city for city in state.cities if tile_id in city.tile_ids), None)


# --- Tuile, unité, ville ---


def tile_movement_cost(tile, unit=None) -> float:
    """Coût d'entrée sur la tuile pour `unit`, ou pour un soldat à défaut."""
    if unit is not None and not getattr(unit, "land_affinity", True) and not tile.is_water():
        return math.inf
    unit_type = unit.unit_type if unit is not None else UnitType.SOLDIER
    # get_tile_cost tient compte des routes, quand le moteur le propose
    if hasattr(Movement, "get_tile_cost"):
        return Movement.get_tile_cost(tile, unit_type)
    return Movement.get_movement_cost(tile.biome, unit_type)


def _movement_line(tile, unit) -> Line:
    who = unit_label(unit.unit_type) if unit is not None else "à pied"
    if getattr(unit, "FLY", False):
        return f"Déplacement ({who}) : survol", C_TEXT
    cost = tile_movement_cost(tile, unit)
    if math.isinf(cost):
        return f"Déplacement ({who}) : impossible", C_RED
    return f"Déplacement ({who}) : {_number(cost)}", C_TEXT


def tile_section(state, tile, selected_unit=None) -> TooltipSection:
    """Décrit le terrain, sans rien révéler d'une tuile inconnue."""
    if not is_tile_known(state, tile.id):
        return TooltipSection("Terra incognita", (("Zone inexplorée", C_TEXT_DIM),), C_TEXT_DIM)

    state = known_state(state)
    tile = state.map.tiles[tile.id]
    lines: list[Line] = []
    resource = tile_resource_label(tile.resource)
    if resource:
        lines.append((f"Ressource : {resource}", C_GOLD))
    lines += _ruin_lines(state, tile)
    for construction in tile.constructions:
        lines.append((f"Construction : {construction.name}", C_TEXT))
        if construction.name == "Port":
            lines += _sea_link_lines(state, tile)
    if tile.is_water():
        for route, cut in known_routes(state):
            if cut and tile.id in route.water:
                lines += _cut_lines(state, route, " – ".join(city.name for city in route.cities))
    city = city_owning_tile(state, tile.id)
    if city is not None:
        color = owner_color(state, city.owner)
        lines.append((f"Territoire de {city.name}", color))
    lines.append(_movement_line(tile, selected_unit))
    if not is_tile_visible(state, tile.id):
        lines.append(("Hors de vue", C_TEXT_DIM))
    return TooltipSection(biome_label(tile.biome), tuple(lines), C_BLUE_ACC)


def _ruin_lines(state, tile) -> list[Line]:
    """Ce que le joueur sait de la ruine d'une tuile, et comment la fouiller."""
    ruin = appearance(state, tile.id)
    if ruin is None:
        return []
    if ruin == INTACT:
        return [
            ("Ruine à explorer : entrez-y avec une unité", C_GOLD),
            ("Bâtir dessus (hors route) la fouille aussi", C_TEXT_DIM),
        ]
    return [("Ruine déjà fouillée", C_TEXT_DIM)]


def _sea_link_lines(state, tile) -> list[Line]:
    """Villes que relie un port, si le joueur peut le savoir, et ce qui coupe ses liaisons."""
    routes = known_routes(state, tile.id)
    names = [route.cities[1].name for route, cut in routes if not cut]
    lines = []
    if names:
        linked = names_label(list(dict.fromkeys(names)), _NAMES_CHARS)
        lines.append((f"Route maritime vers {linked}", C_TEXT))
    for route, cut in routes:
        if cut:
            lines += _cut_lines(state, route, f"vers {route.cities[1].name}")
    if lines:
        return lines
    city = city_owning_tile(state, tile.id)
    if city is None or city.owner != state.current_player:
        return []
    return [(f"Aucun autre port à {gc.SEA_ROUTE_RANGE} tuiles d'eau au plus", C_TEXT_DIM)]


def _cut_lines(state, route, name: str) -> list[Line]:
    """Dit qu'une liaison est coupée, et par qui si le navire est en vue."""
    lines = [(f"Liaison coupée : {name}", C_RED)]
    if route.blockers:
        owner = route.blockers[0].owner
        culprit = name_of(state, owner) if is_kingdom_known(state, owner) else "un royaume inconnu"
        lines.append((f"Blocus : navire de {culprit}", C_RED))
    else:
        lines.append(("Blocus : navire hors de vue", C_RED))
    a, b = route.cities
    if a.owner == state.current_player and b in network_of(state, a).cities:
        lines.append(("Villes encore reliées autrement", C_TEXT_DIM))
    return lines


def _blockade_lines(state, unit) -> list[Line]:
    """Liaisons connues que coupe un navire."""
    if not unit.is_boat:
        return []
    return [
        (f"Bloque {route.cities[0].name} – {route.cities[1].name}", C_GOLD)
        for route, _ in known_routes(state) if unit in route.blockers
    ]


def _healing_lines(state, unit) -> list[Line]:
    """PV qu'une unité blessée va récupérer, ou ce qui l'en empêche."""
    if unit.hp >= unit.BASE_HP:
        return []
    word = "Réparations" if unit.is_boat else "Soins"
    stop = next_stop(state, unit)
    plan = planned_healing(state, unit, tile_id=stop)
    if plan.refusal is None:
        when = "en fin de tour" if stop == unit.tile_id else "après sa marche"
        return [(f"{word} : +{_number(plan.amount)} PV {when}, sans combat", C_GREEN)]
    if plan.sheltered:
        return [(f"Pas de {word.lower()} : {plan.refusal}", C_GOLD)]
    return [(f"{word} : {plan.refusal}", C_TEXT_DIM)]


def unit_section(
    state, unit, mode: ViewMode = ViewMode.PLAYER, out_of_supply: bool = False
) -> TooltipSection:
    """Décrit une unité ; son état dans le tour n'apparaît que si on la contrôle."""
    max_hp = getattr(unit, "max_hp", unit.BASE_HP)
    attack_range = unit.attack_range
    lines = [
        _owner_line(state, unit.owner),
        *_relation_lines(state, unit.owner),
        (
            f"PV : {max(0, math.ceil(unit.hp))}/{math.ceil(max_hp)}",
            C_RED if unit.hp <= max_hp * _LOW_HP_RATIO else C_TEXT,
        ),
        (
            f"Attaque : {_number(getattr(unit, 'attack', unit.BASE_ATTACK))}"
            f"   Défense : {_number(getattr(unit, 'defense', unit.BASE_DEFENSE))}",
            C_TEXT,
        ),
        (
            f"Portée : {attack_range or 'aucune'}   Mouvement : {_number(unit.max_distance)}",
            C_TEXT,
        ),
    ]
    lines += _blockade_lines(state, unit)
    if can_control(mode, unit.owner, state.current_player):
        lines += _healing_lines(state, unit)
        without_supply = getattr(unit, "turns_without_supply", 0)
        if without_supply:
            lines.append((f"Sans ravitaillement : {_turns(without_supply)}", C_RED))
        elif out_of_supply:
            lines.append(("Hors ravitaillement", C_RED))
        if unit.has_moved:
            lines.append(("A déjà bougé", C_TEXT_DIM))
        if unit.has_attacked:
            lines.append(("A déjà attaqué", C_TEXT_DIM))
    return TooltipSection(unit_label(unit.unit_type), tuple(lines))


def _occupation_lines(state, city) -> list[Line]:
    """Qui occupe la ville, pour sa propriétaire ou qui voit son centre."""
    unit = occupier(state, city)
    if unit is None or (city.owner != state.current_player
                        and not is_tile_visible(state, city.center_tile_id)):
        return []
    if unit.owner == state.current_player:
        return [("Vous l'occupez, prise au prochain tour", C_GOLD)]
    kingdom = state.get_kingdom(unit.owner) if is_kingdom_known(state, unit.owner) else None
    who = kingdom.name if kingdom else "un royaume inconnu"
    return [(f"Occupée par {who}, prise au prochain tour", C_RED)]


def city_section(state, city, mode: ViewMode = ViewMode.PLAYER) -> TooltipSection:
    """Décrit une ville ; sa production n'apparaît que si on la contrôle."""
    kingdom = next((k for k in getattr(state, "kingdoms", ())
                    if k.kingdom_id == city.owner and is_kingdom_known(state, city.owner)), None)
    color = owner_color(state, city.owner)
    controlled = can_control(mode, city.owner, state.current_player)
    level = f"   Entrepôt niveau {city.warehouse}" if controlled and city.warehouse else ""
    lines = [
        (kingdom_kind_label(kingdom), color) if kingdom else _owner_line(state, city.owner),
        *_relation_lines(state, city.owner),
        *_occupation_lines(state, city),
        *(unrest_lines(state, city) if city.owner == state.current_player else ()),
        (f"Population : {city.population}{level}", C_TEXT),
        (f"Âge : {_turns(city.age)}", C_TEXT),
    ]
    if controlled:
        produced = [
            f"{resource_label(name)} +{_number(amount)}"
            for name, amount in city.production.items()
            if amount
        ]
        if produced:
            lines.append(("Production par tour :", C_TEXT_DIM))
        for i in range(0, len(produced), _PRODUCTION_PER_LINE):
            lines.append(("  " + "   ".join(produced[i:i + _PRODUCTION_PER_LINE]), C_TEXT))
        consumption = getattr(city, "food_consumption", None)
        if consumption:
            lines.append((f"Nourriture consommée : {_number(consumption)}", C_TEXT))
        lines += _stock_lines(state, city)
    return TooltipSection(city.name, tuple(lines), C_GOLD)


def _stock_lines(state, city) -> list[Line]:
    """Inventaire commun du réseau d'une ville et or du royaume."""
    network = network_of(state, city)
    partners = [other.name for other in network.cities if other is not city]
    shared = f" partagé avec {names_label(partners, _NAMES_CHARS)}" if partners else ""
    lines = [(f"Inventaire{shared} :", C_TEXT_DIM)]
    stocks = [
        f"{resource_label(name)} {_number(network[name])}/{network.capacity(name)}"
        for name in MATERIALS
    ]
    for i in range(0, len(stocks), _PRODUCTION_PER_LINE):
        lines.append(("  " + "   ".join(stocks[i:i + _PRODUCTION_PER_LINE]), C_TEXT))
    lines.append((f"Or du royaume : {_number(network['gold'])}/{network.capacity('gold')}", C_GOLD))
    return lines


def hover_sections(
    state, tile, mode: ViewMode = ViewMode.PLAYER, selected_unit=None,
    is_out_of_supply=lambda unit: False,
) -> list[TooltipSection]:
    """Sections de l'infobulle d'une tuile : terrain, ville au centre, puis unités visibles.

    `is_out_of_supply` indique si une unité est hors ravitaillement (calcul mis en cache
    par le rendu).
    """
    sections = [tile_section(state, tile, selected_unit)]
    if is_tile_visible(state, tile.id):
        sections += [
            city_section(state, city, mode)
            for city in state.cities
            if city.center_tile_id == tile.id
        ]
    sections += [
        unit_section(state, unit, mode, is_out_of_supply(unit))
        for unit in visible_units(state, tile)
    ]
    return sections


def _damage_line(label: str, damage: float, target_hp: float, deadly: str) -> Line:
    if damage >= target_hp:
        return f"{label} : {_number(damage)} ({deadly})", C_RED
    return f"{label} : {_number(damage)}", C_TEXT


def attack_sections(state, attacker, tile) -> list[TooltipSection]:
    """Issue prévue de l'attaque d'une tuile ; vide si l'attaque est impossible.

    Les victimes de zone cachées par le brouillard ne sont pas comptées.
    """
    # Le moteur attaque la première unité de la tuile
    defender = next(iter(visible_units(state, tile)), None)
    if defender is None or defender.owner == attacker.owner or not attacker.unit_can_attack():
        return []
    if not are_hostile(state, attacker.owner, defender.owner):
        return [TooltipSection(
            f"Attaquer avec {unit_label(attacker.unit_type)}",
            (("Il faudrait déclarer la guerre", C_RED),), C_RED,
        )]

    preview = Combat.preview_damage(state, attacker, defender)
    lines = [_damage_line("Dégâts infligés", preview["damage"], defender.hp, "mortels")]
    if preview["counter_damage"] > 0:
        lines.append(_damage_line("Riposte", preview["counter_damage"], attacker.hp, "mortelle"))
    else:
        lines.append(("Riposte : aucune", C_GREEN))
    for victim, damage in Combat.compute_splash(state, attacker, defender):
        if is_tile_visible(state, victim.tile_id):
            label = f"Zone, {unit_label(victim.unit_type)}"
            lines.append(_damage_line(label, damage, victim.hp, "mortels"))
    return [TooltipSection(f"Attaquer avec {unit_label(attacker.unit_type)}", tuple(lines), C_RED)]


# --- Menu contextuel ---


def missing_resources(cost: dict, resources: dict) -> dict:
    """Ce qui manque pour payer `cost` avec ce stock ; vide s'il suffit."""
    return {
        name: amount - resources.get(name, 0)
        for name, amount in cost.items()
        if resources.get(name, 0) < amount
    }


def cost_section(
    label: str, cost: dict, resources: dict, extra_lines: tuple[Line, ...] = ()
) -> TooltipSection:
    """Coût d'une action, en signalant ce qui manque pour la payer."""
    missing = missing_resources(cost, resources)
    lines = list(extra_lines)
    for name, amount in cost.items():
        text = f"{resource_label(name)} : {_number(amount)}"
        if name in missing:
            lines.append((f"{text} (manque {_number(missing[name])})", C_RED))
        else:
            lines.append((text, C_GREEN))
    if not cost:
        lines.append(("Gratuit", C_GREEN))
    return TooltipSection(label, tuple(lines), C_GOLD)


def unit_class_lines(unit_class) -> tuple[Line, ...]:
    """Caractéristiques d'un type d'unité avant achat."""
    return (
        (
            f"PV : {unit_class.BASE_HP}   Attaque : {unit_class.BASE_ATTACK}"
            f"   Défense : {unit_class.BASE_DEFENSE}",
            C_TEXT,
        ),
        (
            f"Portée : {unit_class.ATTACK_RANGE or 'aucune'}"
            f"   Mouvement : {unit_class.MAX_DISTANCE}",
            C_TEXT,
        ),
        (f"Entretien : {unit_class.UPKEEP_COST} or par tour" if unit_class.UPKEEP_COST
         else "Aucun entretien", C_TEXT_DIM),
    )


def construction_lines(state, construction_class, tile) -> tuple[Line, ...]:
    """Effet et entretien d'une construction si elle était bâtie sur cette tuile."""
    state = known_state(state)
    tile = state.map.tiles.get(tile.id, tile)
    construction = construction_class(tile)
    lines: list[Line] = []
    if construction.name == "Route":
        lines.append((f"Déplacement : coût divisé par {Movement.ROAD_COST_DIVISOR}", C_TEXT))
        lines.append(("Prolonge le ravitaillement des villes", C_TEXT))
        lines.append(("Les villes reliées partagent leurs matériaux", C_TEXT))
    elif construction.name == "Port":
        lines.append((f"Relie deux ports séparés par {gc.SEA_ROUTE_RANGE} tuiles d'eau au plus", C_TEXT))
        lines.append(("Leurs villes partagent leurs matériaux", C_TEXT))
        lines += _port_site_lines(state, tile)
    elif construction.name == Combat.FORT_NAME:
        reduction = round((1 - Combat.FORT_DAMAGE_MODIFIER) * 100)
        lines.append((f"Dégâts subis sur la tuile : -{reduction} %", C_TEXT))
        lines.append(("Sans effet contre l'artillerie", C_TEXT_DIM))
        lines.append(("Arrête les ennemis sur les terres voisines,", C_TEXT))
        lines.append(("sans passage de l'une à l'autre", C_TEXT))
        lines.append(("Neutralisé si un ennemi y entre", C_TEXT_DIM))
    else:
        produced = [
            f"{resource_label(name)} +{_number(amount)}"
            for name, amount in _boosts_with_tech(state, construction).items()
            if amount
        ]
        if produced:
            lines.append((f"Par tour : {', '.join(produced)}", C_TEXT))
        if construction.boost.get("science"):
            lines.append(("Fermée si le trésor est vide", C_TEXT_DIM))
    if construction_class.UPKEEP:
        lines.append((f"Entretien : {_number(construction_class.UPKEEP)} or par tour", C_RED))
    else:
        lines.append(("Entretien : aucun", C_TEXT_DIM))
    return tuple(lines)


def _port_site_lines(state, tile) -> list[Line]:
    """Ce que relierait un port bâti ici, d'après les eaux que le joueur a découvertes."""
    city = city_owning_tile(state, tile.id)
    if city is None:
        return []
    already = {other.id for other in network_of(state, city).cities}
    linked, waiting, useless = {}, {}, {}  # identifiant -> nom
    for shore, water in sea_reach(state.map.tiles, tile.id).items():
        other = city_owning_tile(state, shore)
        if other is None or other is city or other.owner != city.owner:
            continue
        if not all(is_tile_known(state, tile_id) for tile_id in water):
            continue
        if other.id in already:
            useless[other.id] = other.name
        elif has_port(state.map.tiles[shore]):
            linked[other.id] = other.name
        else:
            waiting[other.id] = other.name
    waiting = {key: name for key, name in waiting.items() if key not in linked}
    lines = [
        (f"{label} {names_label(list(names.values()), _NAMES_CHARS)}", color)
        for label, names, color in (
            ("Reliera", linked, C_GREEN),
            ("Il faudra aussi un port à", waiting, C_GOLD),
            ("Partage déjà avec", useless, C_TEXT_DIM),
        ) if names
    ]
    return lines or [("Aucune autre de vos villes à portée", C_RED)]


def _boosts_with_tech(state, construction) -> dict:
    """Production d'un bâtiment, technologies du joueur comprises."""
    boosts = dict(construction.boost)
    for effect, (building, resource) in BUILDING_TECH_BONUSES.items():
        if building == construction.name:
            bonus = kingdom_effect(state, state.current_player, effect)
            boosts[resource] = boosts.get(resource, 0) + bonus
    return boosts
