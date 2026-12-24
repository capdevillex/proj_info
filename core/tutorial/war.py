"""Chapitre « Armées et conquête » : groupes, marches, assauts, villes prises et délivrées."""

from core.occupation import occupier
from core.placement import hop_distances
from core.relations import Status
from core.ruins import Ruin
from core.systems.combat import Combat
from core.systems.formation import SIZE, plan_around
from core.tutorial.kit import (
    Chapter, beside, can_reach, land_near, meet, neighbors_of, new_game, recruit_near, reveal,
    rival, set_relation,
)
from core.tutorial.stage import PLAYER, Pointer, Stage, armed_units, capital
from core.tutorial.steps import Step
from world.resources import Resource
from world.unit import UnitType

OUTPOST = "Fort-Grognon"
_BAND = (UnitType.SOLDIER, UnitType.SOLDIER, UnitType.ARCHER)
_RUIN_DISTANCE = 7  # tuiles au moins entre la capitale et la ruine : plusieurs tours de marche
_OUTPOST_DISTANCE = 5
_OCCUPANT_HP = 0.15  # part de sa vie qui reste à l'occupant, pour qu'un coup suffise
_NEAR = 3  # distance sous laquelle une troupe est à portée d'une étape


def _create():
    engine = new_game()
    state, director = engine.state, Stage(engine)
    foe = rival(state)
    meet(state, foe)
    set_relation(director, foe, Status.WAR, since=-1)
    center = capital(state).center_tile_id
    for unit_type in _BAND:
        recruit_near(director, center, unit_type)
    site = next(t for t in land_near(state, center, _OUTPOST_DISTANCE) if engine.can_found_city(t))
    engine.found_city(engine.spawn_unit(UnitType.COLON, site, foe), OUTPOST)
    tiles, foreign = state.map.tiles, {t for city in state.cities for t in city.tile_ids}
    ruin = next(
        t for t in land_near(state, center, _RUIN_DISTANCE)
        if t not in foreign and tiles[t].resource == Resource.NONE
    )
    state.ruins = {ruin: Ruin()}
    for tile_id in (site, ruin):
        reveal(director, tile_id, 3)
    engine.refresh_discovery(foe)
    engine.diplomacy.look(PLAYER, state.visibility)
    return engine


def _outpost(state):
    return next(city for city in state.cities if city.name == OUTPOST)


def _sister(state):
    """Ville du joueur à assiéger : de préférence ni la capitale ni la conquête."""
    cities = state.get_cities_by_owner(PLAYER)
    return next((c for c in cities[1:] if c.name != OUTPOST), cities[0])


def _around(state, tile_id: int, radius: int = _NEAR) -> list:
    """Unités armées du joueur à peu de distance d'une tuile."""
    near = hop_distances(state.map, [tile_id], limit=radius)
    return [u for u in armed_units(state) if u.tile_id in near]


def _words(stage) -> None:
    city = _sister(stage.state)
    stage.words.update(outpost=OUTPOST, sister=city.name)


def _band(stage) -> bool:
    _words(stage)
    stage.supply({"gold": 30})
    while len(armed_units(stage.state)) < 2:
        if recruit_near(stage, capital(stage.state).center_tile_id) is None:
            return False
    return True


def _ruin(stage) -> bool:
    return bool(stage.state.ruins) and _band(stage)


def _foe(stage) -> bool:
    state, memo = stage.state, stage.memo
    _words(stage)
    foe = memo.get("foe")
    if foe is None:
        foe = _marauder(stage)
        if foe is None:
            return False
        memo["foe"] = foe
    if len(_around(state, foe.tile_id)) < 2:
        beside(stage, foe.tile_id, 2)
    return True


def _marauder(stage):
    """Un maraudeur contre lequel deux soldats suffisent, mais pas un seul."""
    state = stage.state
    tiles = state.map.tiles
    centers = {city.center_tile_id for city in state.cities}
    site = next((
        t for t in land_near(state, capital(state).center_tile_id, 2)
        if sum(n not in centers and not tiles[n].has_units() for n in neighbors_of(state, t)) >= 2
    ), None)
    if site is None:
        return None
    foe = stage.engine.spawn_unit(UnitType.SOLDIER, site, rival(state))
    attacker = beside(stage, site, 2)[0]
    blow = Combat.preview_damage(state, attacker, foe)["damage"]
    foe.hp = max(1, min(foe.BASE_HP, round(blow * 1.4)))
    stage.changed()
    return foe


def _assault(stage) -> bool:
    """Une troupe à portée de la ville adverse, en guerre depuis un tour au moins."""
    state, city = stage.state, _outpost(stage.state)
    _words(stage)
    stage.supply({"gold": 30})
    if city.owner == PLAYER:
        return True
    set_relation(stage, city.owner, Status.WAR, since=-1)
    center = city.center_tile_id
    if occupier(state, city) is None and not _around(state, center, 1) and not any(
        u.can_move() and can_reach(state, u, center) for u in _around(state, center)
    ):
        beside(stage, center, 1)
    return True


def _siege(stage) -> bool:
    """Un ennemi affaibli occupe une ville du joueur, avec de quoi l'en déloger."""
    state, engine, memo = stage.state, stage.engine, stage.memo
    foe, city = memo.get("occupant"), None
    if foe is not None:
        city = state.get_city_by_id(memo["besieged"])
        if foe in state.units and city.owner == PLAYER and occupier(state, city) is foe:
            if not _around(state, city.center_tile_id, 1):
                beside(stage, city.center_tile_id, 1)
            return True
        # La ville est tombée, ou le siège s'est défait : on remet tout en place
        if foe in state.units:
            engine.remove_unit(foe)
        if city.owner != PLAYER:
            engine.capture_city(city, PLAYER)
            engine.diplomacy.tell(PLAYER, f"{city.name} vous est rendue : essayez encore", "info")
    city = city or _sister(state)
    center, enemy = city.center_tile_id, rival(state)
    memo["besieged"] = city.id
    stage.words["sister"] = city.name
    for unit in list(state.map.tiles[center].units):
        engine.remove_unit(unit)
        recruit_near(stage, center, unit.unit_type, unit.owner)
    set_relation(stage, enemy, Status.WAR, since=-1)
    foe = recruit_near(stage, center, owner=enemy)
    if foe is None:
        return False
    foe.hp = max(1, round(foe.BASE_HP * _OCCUPANT_HP))
    if not engine.move_unit(foe, center):
        engine.remove_unit(foe)
        return False
    memo["occupant"] = foe
    beside(stage, center, 2)
    stage.changed()
    return True


def _phalanx(stage) -> bool:
    state = stage.state
    _words(stage)
    stage.supply({"gold": 40})
    kingdom = state.get_kingdom(PLAYER)
    kingdom.researched.update(("forge", "phalange"))
    if kingdom.current_research in kingdom.researched:
        kingdom.current_research = None
    pivot = _pivot(state)
    if pivot is None:
        tiles = state.map.tiles
        site = next((
            t for t in land_near(state, capital(state).center_tile_id, 1)
            if sum(not tiles[n].has_units() for n in neighbors_of(state, t)) >= SIZE - 1
        ), None)
        if site is None:
            return False
        for tile_id in (site, *neighbors_of(state, site)):
            if not state.map.tiles[tile_id].has_units():
                stage.engine.spawn_unit(UnitType.SOLDIER, tile_id, PLAYER)
            if pivot := _pivot(state):
                break
    stage.memo["pivot"] = pivot
    return pivot is not None


def _pivot(state):
    """Soldat qui peut former une phalange sur sa tuile."""
    return next((
        u for u in state.units
        if u.owner == PLAYER and u.unit_type is UnitType.SOLDIER
        and plan_around(state, u, PLAYER).error is None
    ), None)


# ---------- Objectifs ----------


def _ruin_explored(stage) -> bool:
    return any(ruin.explored for ruin in getattr(stage.state, "ruins", {}).values())


def _marching(stage) -> bool:
    return bool(stage.engine.orders.followers(PLAYER)) or _ruin_explored(stage)


def _foe_down(stage) -> bool:
    foe = stage.memo.get("foe")
    return foe is not None and foe not in stage.state.units


def _occupied(stage) -> bool:
    city = _outpost(stage.state)
    unit = occupier(stage.state, city)
    return city.owner == PLAYER or unit is not None and unit.owner == PLAYER


def _taken(stage) -> bool:
    return _outpost(stage.state).owner == PLAYER


def _freed(stage) -> bool:
    foe = stage.memo.get("occupant")
    if foe is None or foe in stage.state.units:
        return False
    return stage.state.get_city_by_id(stage.memo["besieged"]).owner == PLAYER


def _has_phalanx(stage) -> bool:
    return any(u.owner == PLAYER and u.unit_type is UnitType.PHALANX for u in stage.state.units)


# ---------- Ce qu'il faut montrer ----------


def _point_band(stage, selected) -> Pointer:
    return Pointer(tuple(u.tile_id for u in armed_units(stage.state) if u not in stage.chosen)[:3])


def _point_ruin(stage, selected) -> Pointer:
    orders = stage.engine.orders
    followers = orders.followers(PLAYER)
    if followers:
        halted = any(orders.get(unit).halt for unit in followers)
        return Pointer(button="end_turn", hint="halted" if halted else None)
    if stage.chosen:
        return Pointer((next(iter(stage.state.ruins)),))
    return Pointer(tuple(u.tile_id for u in armed_units(stage.state))[:2])


def _strikers(stage, target: int) -> Pointer:
    """Les unités à choisir pour frapper une tuile, puis celle-ci."""
    state = stage.state
    ready = [u for u in _around(state, target, 1) if u.unit_can_attack()]
    missing = [u for u in ready if u not in stage.chosen]
    if not ready:
        return Pointer(button="end_turn", hint="spent")
    if missing:
        return Pointer(tuple(u.tile_id for u in missing))
    return Pointer((target,))


def _point_foe(stage, selected) -> Pointer:
    foe = stage.memo.get("foe")
    return Pointer() if foe is None else _strikers(stage, foe.tile_id)


def _point_siege(stage, selected) -> Pointer:
    foe = stage.memo.get("occupant")
    if foe is None:
        return Pointer()
    ready = [u for u in _around(stage.state, foe.tile_id, 1) if u.unit_can_attack()]
    if not ready:
        return Pointer(button="end_turn", hint="spent")
    if any(u in stage.chosen for u in ready):
        return Pointer((foe.tile_id,))
    return Pointer((ready[0].tile_id,), hint="deselect" if stage.chosen else None)


def _point_outpost(stage, selected) -> Pointer:
    state, center = stage.state, _outpost(stage.state).center_tile_id
    if occupier(state, _outpost(state)) is not None:
        return Pointer(button="end_turn")
    ready = [u for u in _around(state, center) if u.can_move() and can_reach(state, u, center)]
    if not ready:
        return Pointer(button="end_turn", hint="spent")
    unit = next((u for u in ready if u in stage.chosen), ready[0])
    if stage.chosen == [unit]:
        return Pointer((center,))
    return Pointer((unit.tile_id,), hint="deselect" if stage.chosen else None)


def _point_pivot(stage, selected) -> Pointer:
    pivot = stage.memo.get("pivot")
    return Pointer() if pivot is None or pivot not in stage.state.units else Pointer((pivot.tile_id,))


STEPS = (
    Step(
        "groupe", "Plusieurs à la fois",
        "Votre petite armée attend. Choisissez au moins deux unités d'un coup : glissez un "
        "rectangle autour d'elles. Maj + clic en ajoute ou en retire une.",
        goals=(("grouped", "Sélectionner au moins deux unités"),),
        need="band", target="band", praise="En rang par deux. Enfin, presque.", brief=True,
    ),
    Step(
        "marche", "Les longues marches",
        "Un clic loin de là donne un ordre de marche : la troupe avance à chaque fin de tour. La "
        "première qui entre dans la ruine la fouille.",
        goals=(("marching", "Unités choisies, clic sur la ruine dorée"),
               ("ruin", "Finir les tours (Espace) jusqu'à la fouille")),
        need="ruin", target="ruin",
        praise="De l'or, des cailloux ou des ennuis : l'archéologie.",
    ),
    Step(
        "assaut", "Frapper ensemble",
        "Un maraudeur ! Choisissez vos deux soldats, puis cliquez-le : après confirmation, ils "
        "frappent tour à tour. Le survol annonce l'issue.",
        goals=(("foe_down", "Abattre le maraudeur à deux"),),
        need="foe", target="foe",
        praise="À deux, c'est plus poli.",
    ),
    Step(
        "occupation", "Entrer en ville",
        "{outpost} n'a aucun défenseur, mais une ville ne tombe pas d'un coup : une troupe armée "
        "doit d'abord l'occuper.",
        goals=(("occupied", "Amener un soldat au centre de {outpost}"),),
        need="assault", target="outpost",
        praise="Les habitants font semblant de ne rien voir.",
    ),
    Step(
        "prise", "Tenir un tour",
        "La ville sera à vous si votre soldat y est encore au début de votre prochain tour. Son "
        "propriétaire a ce tour pour le déloger.",
        goals=(("taken", "Finir le tour sans bouger le soldat"),),
        need="assault", target="outpost",
        praise="{outpost} est à vous. Changez le nom si vous osez.",
    ),
    Step(
        "delivrance", "Délivrer la vôtre",
        "À leur tour ! Un ennemi occupe {sister}. Abattez-le avant de finir votre tour, et la "
        "ville reste à vous.",
        goals=(("freed", "Attaquer l'occupant de {sister}"),),
        need="siege", target="siege",
        praise="{sister} respire.",
    ),
    Step(
        "phalange", "La phalange",
        "Avec la technologie Phalange, offerte ici, trois soldats voisins n'en font plus qu'un "
        "bloc : très solide, mais lent, et il ne se sépare plus.",
        goals=(("phalanx", "Clic droit sur le soldat fléché, puis « Former une phalange »"),),
        need="phalanx", target="pivot", menu="phalanx",
        praise="Trois hommes, un seul bouclier, beaucoup de coudes.",
    ),
    Step(
        "fin", "Aux armes",
        "Les blessés guérissent chez vous, Suppr démobilise, et un navire ennemi peut couper la "
        "route entre deux ports. L'aide (H) dit tout.",
    ),
)

CHAPTER = Chapter(
    "armees", "Armées et conquête",
    "Groupes, longues marches, assauts, villes à prendre et à délivrer, phalange.",
    STEPS, _create,
    needs={"band": _band, "ruin": _ruin, "foe": _foe, "assault": _assault, "siege": _siege,
           "phalanx": _phalanx},
    goals={"marching": _marching, "ruin": _ruin_explored, "foe_down": _foe_down,
           "occupied": _occupied, "taken": _taken, "freed": _freed, "phalanx": _has_phalanx},
    pointers={"band": _point_band, "ruin": _point_ruin, "foe": _point_foe,
              "outpost": _point_outpost, "siege": _point_siege, "pivot": _point_pivot},
)
