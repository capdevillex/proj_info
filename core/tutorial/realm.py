"""Chapitre « Gouverner » : révoltes, soins, démobilisation, file de recherches et carte."""

from core.systems.events import UNREST, ActiveEvent
from core.systems.unrest import appease_cost, troubled_city
from core.tutorial.kit import Chapter, new_game, recruit_near, rest
from core.tutorial.stage import PLAYER, Pointer, Stage, armed_units, capital
from core.tutorial.steps import Step
from world.unit import UnitType

_WOUNDED_HP = 0.5  # part de sa vie qui reste au blessé
_REVOLT_STOCK = {"food": 40, "gold": 60}


def _create():
    engine = new_game()
    director = Stage(engine)
    for _ in range(2):
        recruit_near(director, capital(engine.state).center_tile_id)
    return engine


def _at_home(state) -> set:
    return {t for city in state.get_cities_by_owner(PLAYER) for t in city.tile_ids}


def _troubled(stage) -> bool:
    """Une ville gronde, et le trésor permet de l'apaiser."""
    state = stage.state
    city = troubled_city(state, PLAYER)
    if city is None:
        state.active_events = [e for e in state.active_events if e.kingdom_id != PLAYER]
        city = capital(state)
        city.population = max(city.population, 2)
        state.active_events.append(ActiveEvent(UNREST, PLAYER, 1, city.id))
        stage.changed()
    stage.supply(appease_cost(state, city))
    return True


def _home_soldier(stage):
    """Soldat reposé sur les terres du joueur, à défaut un nouveau venu."""
    state = stage.state
    home = _at_home(state)
    unit = next((u for u in armed_units(state)
                 if u.tile_id in home and not u.has_moved and not u.has_attacked), None)
    if unit is not None:
        return unit
    tiles = state.map.tiles
    free = next((t for t in sorted(home) if not tiles[t].is_water() and not tiles[t].has_units()),
                None)
    return None if free is None else stage.engine.spawn_unit(UnitType.SOLDIER, free, PLAYER)


def _wounded(stage) -> bool:
    """Un blessé à l'abri, que rien n'empêchera de guérir."""
    state = stage.state
    stage.supply(_REVOLT_STOCK)
    unit = stage.memo.get("wounded")
    if unit in state.units and unit.tile_id in _at_home(state) and unit.hp < unit.BASE_HP:
        if unit.has_fought:
            unit.has_fought = False
        return True
    unit = _home_soldier(stage)
    if unit is None:
        return False
    unit.hp = unit.BASE_HP * _WOUNDED_HP
    rest(unit)
    stage.memo["wounded"] = unit
    stage.changed()
    return True


def _spare(stage) -> bool:
    unit = _home_soldier(stage)
    stage.memo["spare"] = unit
    return unit is not None


def _ready(stage) -> bool:
    return True


# ---------- Ce qu'il faut montrer ----------


def _point_unrest(stage, selected) -> Pointer:
    city = troubled_city(stage.state, PLAYER)
    return Pointer(button="unrest") if city is not None else Pointer()


def _point_wounded(stage, selected) -> Pointer:
    return Pointer(button="end_turn")


def _point_spare(stage, selected) -> Pointer:
    unit = stage.memo.get("spare")
    return Pointer() if unit is None or unit not in stage.state.units else Pointer((unit.tile_id,))


STEPS = (
    Step(
        "revolte", "Une ville gronde",
        "Une révolte s'annonce un tour avant : la ville perdra un habitant, puis une part de sa "
        "production pendant {revolt_turns}. Payer l'évite.",
        goals=(("appeased", "Cliquer l'alerte à droite, puis « Apaiser »"),),
        need="troubled", target="unrest", panel="city",
        panel_text="Cliquez « Apaiser ».",
        praise="La fourche retourne à la grange.",
    ),
    Step(
        "soins", "Soigner",
        "Un blessé resté chez vous récupère {healing} de sa vie en fin de tour, s'il n'a pas "
        "combattu et si la ville a de quoi manger.",
        goals=(("healed", "Finir le tour (Espace) sans bouger le blessé"),),
        need="wounded", target="wounded",
        praise="Une soupe, et ça repart.",
    ),
    Step(
        "demobiliser", "Démobiliser",
        "Une troupe coûte de l'or à chaque tour. La renvoyer supprime la solde, et rend chez vous "
        "{disband_share} de ses matériaux.",
        goals=(("disbanded", "Choisir le soldat fléché, puis Suppr, ou clic droit, "
                             "« Démobiliser »"),),
        need="spare", target="spare", menu="disband",
        praise="Il rentre cultiver ses navets.",
    ),
    Step(
        "file", "Penser à l'avance",
        "Une technologie verrouillée rejoint la file, derrière ses prérequis, et les recherches "
        "s'enchaînent. Maj + clic ou « + » ajoute à la fin.",
        goals=(("queued", "Touche T : cliquer une technologie verrouillée, ou « + »"),),
        need="ready", target="research", panel="research",
        panel_text="Cliquez par exemple « Urbanisme », « Médecine » ou « Ambassades ».",
        praise="La chèvre a un agenda.",
    ),
    Step(
        "minicarte", "La minicarte",
        "Un clic y amène la vue ; N la cache. Hors de vue, plus sombre, la carte montre seulement "
        "ce que vous avez observé en dernier.",
        goals=(("minimap", "Cliquer la minicarte, en bas à droite"),),
        need="ready", target="minimap", panel="research",
        panel_text="Échap referme d'abord la recherche.",
        praise="Quel voyage, sans quitter le trône.",
    ),
    Step(
        "suivi", "Où en êtes-vous ?",
        "Le suivi des victoires dit votre avance, et ce que vous savez de vos rivaux.",
        goals=(("victory", "Ouvrir le suivi des victoires : touche V"),),
        need="ready", target="victory", panel="victory",
        panel_text="Domination, technologie et richesse. Échap referme.",
        praise="Encore un petit effort.",
    ),
    Step(
        "fin", "Les caprices du ciel",
        "Tempêtes, famines, incendies et âges d'or se voient sur la carte. Aucun ne détruit un "
        "royaume à lui seul. La suite est dans l'aide (H).",
    ),
)

CHAPTER = Chapter(
    "royaume", "Gouverner",
    "Révoltes, soins, démobilisation, file de recherches, minicarte et victoires.",
    STEPS, _create,
    needs={"troubled": _troubled, "wounded": _wounded, "spare": _spare, "ready": _ready},
    goals={"queued": lambda stage: bool(stage.state.get_kingdom(PLAYER).research_queue)},
    pointers={"unrest": _point_unrest, "wounded": _point_wounded, "spare": _point_spare},
)
