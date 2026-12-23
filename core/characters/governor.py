"""
Le gouverneur : il garde sa ville, la bâtit, la relie, agrandit ses terres et sa garnison.

Il réutilise les évaluations de l'IA par utilité (bâtiments, valeur des tuiles, liaisons),
limitées à sa ville, et mène chaque action par sa main, qui en tient le budget.
"""

from config import GameConfig as gc
from core.ai.local_economy import _shortest_link
from core.ai.utility.economy import MIN_TILE_VALUE, resource_kind
from core.characters.model import FORBIDDEN, LIMITS, NEEDS
from core.characters.troops import affordable_upkeep, deliver, strength, wanted_type
from core.occupation import occupier
from core.placement import resource_level
from core.systems.movement import Movement
from core.systems.networks import city_networks, network_of

_WAREHOUSE_FILL = 0.9  # stock au-delà duquel l'entrepôt ne suffit plus
# Intérêt ajouté à chaque bâtiment selon la priorité choisie
_FOCUS = {
    "growth": {"Ferme": 10},
    "production": {"Scierie": 10, "Mine": 8},
    "gold": {"Mine": 10},
    "science": {"Université": 10},
    "balance": {},
}


def play(turn, governor, city) -> None:
    """Joue le tour d'un gouverneur."""
    hand, view = turn.hand, turn.view
    center = city.center_tile_id
    near = view.near(center, governor.alert_radius)
    threats = [u for u in view.armed_enemies() if u.tile_id in near]
    if threats:
        hand.say("danger", f"{len(threats)} ennemi(s) en vue près de {city.name}",
                 threats[0].tile_id)
    urgent = _garrison(turn, governor, city, threats)
    _defend(turn, governor, city, threats)

    actions = governor.actions
    if urgent:
        actions -= 1
    for work in (_fort, _buildings, _warehouse, _roads, _land):
        while actions > 0 and work(turn, governor, city, threats):
            actions -= 1
            if work is not _buildings:
                break


# ---------- Garnison ----------


def _guards(turn, governor, city) -> list:
    """Unités qui gardent la ville : les siennes, et celles que personne ne mène sur ses terres."""
    state, view = turn.state, turn.view
    around = view.near(city.center_tile_id, governor.settings["radius"])
    return [
        u for u in view.units
        if u.BASE_ATTACK > 0 and not u.is_boat and u.tile_id in around
        and (u.id in governor.units
             or state.roster.of_unit(u.id) is None and u.id not in state.orders)
    ]


def _garrison(turn, governor, city, threats) -> bool:
    """Recrute ce qui manque à la garnison. True si l'urgence a pris une action."""
    settings, hand, view = governor.settings, turn.hand, turn.view
    mode = settings["recruit"]
    if mode == FORBIDDEN:
        return False
    wanted = settings["garrison"]
    if turn.state.roster.ordered(governor.owner, "defend"):
        wanted += 1
    if threats and mode == NEEDS:
        wanted = max(wanted + 1, min(len(threats), wanted + 2))
    if mode == LIMITS:
        wanted = min(wanted, settings["limit_size"])
    guards = _guards(turn, governor, city)
    if len(guards) >= wanted:
        return False

    center = city.center_tile_id
    free = [t for t in city.tile_ids
            if not view.tiles[t].units and not view.tiles[t].is_water()]
    if not free:
        return hand.blocked("Aucune tuile libre pour recruter la garnison", center)
    tile_id = min(free, key=lambda t: (turn.state.map.dist(center, t), t))
    unit_type, reason = wanted_type(turn, governor, tile_id, bool(threats))
    if unit_type is None:
        return hand.blocked(f"Garnison incomplète : {reason}", center)
    if not affordable_upkeep(turn, governor, unit_type, bool(threats)):
        return hand.blocked("Garnison incomplète : le royaume ne peut pas l'entretenir", center)
    return hand.recruit(unit_type, tile_id) and bool(threats)


def _defend(turn, governor, city, threats) -> None:
    """La garnison frappe ce qui approche, sans s'éloigner, puis revient au centre."""
    view, military = turn.view, turn.military
    center = city.center_tile_id
    zone = view.near(center, governor.settings["radius"])
    view.limit = lambda unit: zone
    own = [u for u in view.units if u.id in governor.units]
    occupied = occupier(turn.state, city) is not None
    if occupied:
        view.limit = None
        used = deliver(turn, governor, [u for u in own if u.id not in turn.state.orders], [city])
        own = [u for u in own if u.id not in used and u in turn.state.units]
        view.limit = lambda unit: zone
    field = view.field([center])
    for unit in sorted(own, key=lambda u: (field.get(u.tile_id, 10_000), u.id)):
        if threats and military.strike(unit, hold=governor.settings["posture"] != "attack"):
            continue
        holder = next(iter(view.tiles[center].units), None)
        if unit.tile_id != center and (holder is None or unit.tile_id not in zone):
            view.step(unit, field)
    view.limit = None
    guards = _guards(turn, governor, city)
    if occupied and occupier(turn.state, city) is None:
        turn.hand.say("done", f"{city.name} est délivrée", center)
        return
    if threats and (occupied
                    or strength(guards) < strength(threats) * governor.settings["threshold"]):
        turn.ask_help(governor, city, threats)


# ---------- Chantiers ----------


def _fort(turn, governor, city, threats) -> bool:
    tile = turn.view.tiles[city.center_tile_id]
    if not threats or tile.building is not None or not governor.settings["buildings"]["Fort"]:
        return False
    return turn.hand.build(tile.id, "Fort")


def _buildings(turn, governor, city, threats) -> bool:
    """Bâtit le bâtiment le plus utile que ses réglages permettent."""
    settings, economy, view = governor.settings, turn.economy, turn.view
    options, spare, universities = economy.building_options([city])
    if settings["buildings"]["Université"]:
        room = economy._affordable_universities(universities)
        options += [(1.0, t, "Université") for _, t in sorted(spare)[:min(1, room)]]
    order = settings["building_order"]
    focus = _FOCUS[settings["focus"]]
    options = sorted(
        (o for o in options if settings["buildings"].get(o[2])),
        key=lambda o: (-(o[0] + focus.get(o[2], 0)), order.index(o[2]), o[1]),
    )
    refused = None
    for _, tile_id, name in options:
        if ("build", tile_id) in turn.tried or view.tiles[tile_id].building is not None:
            continue
        turn.tried.add(("build", tile_id))
        cls_cost = turn.cost_of(name)
        reason = turn.hand.refusal(cls_cost, turn.engine.paying_network(tile_id, governor.owner))
        if reason is None:
            return turn.hand.build(tile_id, name)
        refused = refused or (name, reason, tile_id)
    if refused:
        turn.hand.blocked(f"{refused[0]} en attente : {refused[1]}", refused[2])
    return False


def _warehouse(turn, governor, city, threats) -> bool:
    if not governor.settings["warehouses"] or city.warehouse_cost is None:
        return False
    network = network_of(turn.state, city)
    full = any(network[name] >= _WAREHOUSE_FILL * network.capacity(name)
               for name in ("wood", "stone", "iron", "food"))
    if not full:
        return False
    needed = sum(v for name, v in city.warehouse_cost.items() if name != "gold")
    if needed > governor.settings["budget_materials"]:
        turn.hand.say("info", f"Entrepôt de {city.name} : il faut un budget de {needed} "
                      "matériaux par tour", city.center_tile_id)
        return False
    return turn.hand.upgrade(city)


def _roads(turn, governor, city, threats) -> bool:
    """Prolonge une route vers les ressources de la ville, ou vers une ville voisine."""
    mode, view = governor.settings["roads"], turn.view
    if mode == "none":
        return False
    tiles = view.tiles
    if mode == "cities":
        own = network_of(turn.state, city)
        others = [n for n in city_networks(turn.state, governor.owner)
                  if city not in n.cities]
        usable = view.known - view.foreign_land
        path = _shortest_link(tiles, [own, *others], usable) if others else []
    else:
        path = _to_resource(tiles, city)
    built = 0
    for tile_id in path:
        if built == governor.capacity or not turn.hand.build(tile_id, "Route"):
            break
        built += 1
    return built > 0


def _to_resource(tiles, city) -> list:
    """Tuiles à paver vers la ressource la plus proche du centre qui n'a pas encore de route."""
    paths, queue = {city.center_tile_id: []}, [city.center_tile_id]
    for current in queue:
        tile = tiles[current]
        if (current != city.center_tile_id and resource_kind(tile)
                and not Movement.has_road(tile)):
            return paths[current]
        for n in sorted(tile.neighbors):
            if n in city.tile_ids and n not in paths and not tiles[n].is_water():
                paths[n] = paths[current] + ([] if Movement.has_road(tiles[n]) else [n])
                queue.append(n)
    return []


def _land(turn, governor, city, threats) -> bool:
    """Annexe la tuile la plus utile, selon la ressource préférée et le prix total permis."""
    wanted = governor.settings["land"]
    price = gc.TILE_BUY_COST["gold"]
    if wanted == "never" or governor.land_spent + price > governor.settings["land_total"]:
        return False
    economy, view = turn.economy, turn.view
    hunger = economy.food_need(city)
    best, best_value = None, MIN_TILE_VALUE
    for tile_id in economy.annexable(city):
        tile = view.tiles[tile_id]
        if wanted == "balance":
            value = economy.tile_value(tile, hunger)
        else:
            value = resource_level(tile) if resource_kind(tile) == wanted.upper() else 0
        if value > best_value and turn.engine.state.map.tiles[tile_id] is tile:
            best, best_value = tile_id, value
    return best is not None and turn.hand.annex(city, best, gc.TILE_BUY_COST)
