"""Chapitre « Diplomatie et commerce » : les cinq relations, et ce qui s'achète."""

from config import GameConfig as gc
from core.ai.base_ai import BaseAI
from core.placement import hop_distances
from core.relations import Status, status_of
from core.systems import diplomacy as rules
from core.systems import intel
from core.tutorial.kit import Chapter, meet, new_game, rival, set_relation
from core.tutorial.stage import PLAYER, Stage, city_state
from core.tutorial.steps import Step

_RIVAL_REVEAL = 9  # tuiles que les voisins connaissent autour de leur capitale


class _Sleeper(BaseAI):
    """Voisin du tutoriel : il ne joue pas, et accepte tout ce qu'on lui propose."""

    def play_turn(self, state, engine) -> None:
        pass

    def answer(self, state, engine, proposal):
        return None


def _create():
    engine = new_game()
    state, director = engine.state, Stage(engine)
    for kingdom in state.kingdoms:
        if kingdom.is_ai:
            engine.register_ai(_Sleeper(kingdom.kingdom_id, {}))
            meet(state, kingdom.kingdom_id)
    other = rival(state)
    center = state.get_cities_by_owner(other)[0].center_tile_id
    for tile_id in hop_distances(state.map, [center], limit=_RIVAL_REVEAL):
        engine.reveal(other, 1 << tile_id)
    engine.refresh_discovery(other)
    _stock_rival(director)
    return engine


def _stock_rival(stage) -> None:
    """Les voisins gardent de quoi payer, et de quoi vendre comme acheter."""
    state = stage.state
    other = rival(state)
    state.player_resources[other]["gold"] = max(state.player_resources[other]["gold"], 80)
    for city in state.get_cities_by_owner(other):
        city.stock["wood"] = max(city.stock["wood"], 2 * gc.EXCHANGE_LOT)
        city.stock["iron"] = 0


def _words(stage) -> None:
    other = city_state(stage.state)
    stage.words["city_state"] = rules.name_of(stage.state, other) if other is not None else ""


def _talk(stage) -> bool:
    """Les deux royaumes se connaissent."""
    _words(stage)
    meet(stage.state, rival(stage.state))
    return True


def _peaceful(stage) -> bool:
    """Sans guerre avec les voisins, et de quoi traiter."""
    _talk(stage)
    other = rival(stage.state)
    if status_of(stage.state, PLAYER, other) is Status.WAR:
        set_relation(stage, other, Status.NEUTRAL)
    _stock_rival(stage)
    stage.supply({"gold": 60, "wood": gc.EXCHANGE_LOT, "iron": gc.EXCHANGE_LOT})
    return True


def _spying(stage) -> bool:
    _peaceful(stage)
    state, other = stage.state, rival(stage.state)
    for kind, price in (("map_bought", intel.map_price), ("vision_bought", intel.vision_price)):
        if not _GOALS[kind](stage):
            stage.supply({"gold": price(state, PLAYER, other)})
    return True


def _neutral(stage) -> bool:
    _talk(stage)
    other = rival(stage.state)
    if status_of(stage.state, PLAYER, other) is not Status.NEUTRAL:
        set_relation(stage, other, Status.NEUTRAL)
    return True


def _at_war(stage) -> bool:
    _talk(stage)
    state, other = stage.state, rival(stage.state)
    since = state.turn - gc.WAR_MIN_TURNS
    relation = state.diplomacy.relation(PLAYER, other)
    if relation.status is not Status.WAR or relation.since > since:
        set_relation(stage, other, Status.WAR, since=since)
    return True


def _bonds(stage) -> bool:
    """Alliance et protection possibles sur-le-champ."""
    _talk(stage)
    state, other, small = stage.state, rival(stage.state), city_state(stage.state)
    since = state.turn - gc.ALLIANCE_PEACE_TURNS
    if status_of(state, PLAYER, other) is Status.WAR:
        set_relation(stage, other, Status.NEUTRAL, since=since)
    elif state.diplomacy.relation(PLAYER, other).since > since:
        set_relation(stage, other, status_of(state, PLAYER, other), since=since)
    if small is None:
        return False
    meet(state, small)
    if status_of(state, PLAYER, small) is Status.WAR:
        set_relation(stage, small, Status.NEUTRAL)
    key = PLAYER, small
    if state.diplomacy.influence.get(key, 0) < gc.INFLUENCE_PROTECTOR:
        state.diplomacy.influence[key] = gc.INFLUENCE_PROTECTOR
        stage.changed()
    return True


# ---------- Objectifs ----------


def _status(stage) -> Status:
    return status_of(stage.state, PLAYER, rival(stage.state))


def _trading(stage) -> bool:
    return stage.state.diplomacy.relation(PLAYER, rival(stage.state)).trade


def _exchanged(stage) -> bool:
    diplomacy = stage.state.diplomacy
    return any(kingdom == PLAYER for kingdom, _ in (*diplomacy.bought, *diplomacy.sold))


def _map_bought(stage) -> bool:
    return not intel.new_tiles(stage.state, PLAYER, rival(stage.state))


def _vision_bought(stage) -> bool:
    return (PLAYER, rival(stage.state)) in stage.state.diplomacy.vision


def _protector(stage) -> bool:
    small = city_state(stage.state)
    return small is None or rules.protector_of(stage.state, small) == PLAYER


_GOALS = {
    "trading": _trading,
    "exchanged": _exchanged,
    "map_bought": _map_bought,
    "vision_bought": _vision_bought,
    "at_war": lambda stage: _status(stage) is Status.WAR,
    "at_truce": lambda stage: _status(stage) in (Status.TRUCE, Status.ALLIANCE),
    "allied": lambda stage: _status(stage) is Status.ALLIANCE,
    "protector": _protector,
}

_PANEL = "diplomacy"


def _step(id_, title, text, goals, need, panel_text, praise) -> Step:
    return Step(id_, title, text, goals=goals, need=need, target=_PANEL, panel=_PANEL,
                panel_text=panel_text, praise=praise)


STEPS = (
    _step(
        "relations", "Cinq relations",
        "Tout le monde commence neutre : ni ami, ni ennemi. On peut ensuite être en guerre, en "
        "trêve, allié, ou protecteur d'une cité-état.",
        (("diplomacy", "Ouvrir la diplomatie : touche P"),), "talk",
        "Vos voisins à gauche, ce que vous pouvez faire à droite.",
        "Les présentations sont faites.",
    ),
    _step(
        "accord", "Commercer",
        "Un accord commercial coûte {trade_cost} or à chacun, puis rapporte de l'or à tous les "
        "deux à chaque tour.",
        (("trading", "Proposer un accord commercial aux {rival}"),), "peaceful",
        "Choisissez {rival}, puis « Accord commercial ».",
        "Ils signent. Ils ont lu la première ligne.",
    ),
    _step(
        "echange", "Les matériaux",
        "Ils s'échangent par {exchange_lot}. Le prix suit les stocks : ce qui leur manque se vend "
        "cher, ce dont ils débordent s'achète bon marché.",
        (("exchanged", "Vendre ou acheter un lot aux {rival}"),), "peaceful",
        "Choisissez {rival}, puis un prix sur la ligne « Vendre » ou « Acheter ».",
        "Une affaire. Pour l'un de vous deux.",
    ),
    _step(
        "renseignements", "Acheter leurs yeux",
        "Leur carte découvre le terrain qu'ils connaissent, sans les villes. Leur vision montre "
        "tout ce qu'ils voient pendant {vision_turns}.",
        (("map_bought", "Acheter « Sa carte »"), ("vision_bought", "Acheter « Sa vision »")),
        "spying", "Choisissez {rival} : les deux boutons sont tout en bas.",
        "Vous voyez chez eux. Faites comme si de rien n'était.",
    ),
    _step(
        "guerre", "Déclarer la guerre",
        "Sans guerre déclarée, on ne se bat pas. La déclarer coûte {war_reputation} de "
        "réputation, rompt le commerce, et leurs villes ne s'occupent qu'au tour suivant.",
        (("at_war", "Déclarer la guerre aux {rival}"),), "neutral",
        "Choisissez {rival}, « Déclarer la guerre », puis confirmez.",
        "C'est fait. Les tambours sont en location.",
    ),
    _step(
        "paix", "Faire la paix",
        "La paix se négocie après {war_turns} de guerre : ici, c'est fait. Elle ouvre une trêve "
        "de {truce_turns}, sans guerre possible.",
        (("at_truce", "Proposer la paix aux {rival}"),), "at_war",
        "Choisissez {rival}, puis « Proposer la paix ».",
        "La guerre la plus courte de l'histoire.",
    ),
    _step(
        "liens", "Alliés et protégés",
        "Une alliance, après {alliance_turns} de paix, lie vos défenses. Une cité-état gagnée par "
        "vos dons se place sous votre protection et vous paie {tribute} or par tour.",
        (("allied", "Proposer une alliance aux {rival}"),
         ("protector", "Protéger {city_state} : « La protéger »")),
        "bonds", "Choisissez un nom à gauche, puis le bouton à droite.",
        "Vous voilà entouré. Comptez les couverts.",
    ),
    Step(
        "fin", "La parole donnée",
        "Ici, vos voisins acceptent tout ; les vrais pèsent chaque offre, et fuient les parjures. "
        "La suite est dans l'aide (H), page Diplomatie.",
    ),
)

CHAPTER = Chapter(
    "diplomatie", "Diplomatie et commerce",
    "Les cinq relations, le commerce, l'achat de cartes, la guerre et la paix.",
    STEPS, _create,
    needs={"talk": _talk, "peaceful": _peaceful, "spying": _spying, "neutral": _neutral,
           "at_war": _at_war, "bonds": _bonds},
    goals=_GOALS,
)
