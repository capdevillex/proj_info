"""Chapitre « Personnages » : recruter, nommer, régler, et reprendre la main."""

from config import GameConfig as gc
from core.characters.model import PROPOSE
from core.tutorial.kit import Chapter, new_game, recruit_near, rest
from core.tutorial.stage import PLAYER, Pointer, Stage, armed_units, capital
from core.tutorial.steps import Step

_TROOPS = 3
_BUDGET = {"gold": 120, "food": 60, "wood": 60, "stone": 60, "iron": 40}


def _create():
    engine = new_game()
    director = Stage(engine)
    center = capital(engine.state).center_tile_id
    for _ in range(_TROOPS):
        recruit_near(director, center)
    director.supply(_BUDGET)
    return engine


def _mine(stage) -> list:
    return stage.engine.characters.of(PLAYER)


def _governors(stage) -> list:
    return [c for c in _mine(stage) if c.city is not None]


def _leaders(stage) -> list:
    return [c for c in _mine(stage) if c.units]


def _treasury(stage) -> bool:
    """De quoi recruter n'importe quel candidat."""
    stage.supply({"gold": gc.CHARACTER_BASE_PRICE + 4 * gc.CHARACTER_STAR_PRICE})
    return True


def _recruit(stage, affinity: str):
    """Personnage sans poste, à défaut un candidat recruté d'office. None si aucun ne se présente."""
    idle = next((c for c in _mine(stage) if c.post is None), None)
    if idle is not None:
        return idle
    _treasury(stage)
    characters = stage.engine.characters
    candidates = sorted(characters.candidates(PLAYER), key=lambda item: item[1].affinity != affinity)
    if not candidates:
        return None
    character = characters.recruit(PLAYER, candidates[0][0])
    stage.changed()
    return character


def _governed(stage) -> bool:
    """La capitale a un gouverneur."""
    if _governors(stage):
        return True
    character = _recruit(stage, "governor")
    return character is not None and stage.engine.characters.appoint_city(
        character.id, capital(stage.state), PLAYER)


def _advised(stage) -> bool:
    """Un gouverneur qui propose, avec de quoi avoir des idées."""
    if not _governed(stage):
        return False
    stage.memo.setdefault("turn", stage.state.turn)
    governor = _governors(stage)[0]
    if governor.settings["activity"] != PROPOSE:
        stage.engine.characters.set_setting(governor.id, "activity", PROPOSE, PLAYER)
        stage.changed()
    if not governor.proposals:
        stage.supply(_BUDGET)
    return True


def _led_units(stage) -> list:
    return [u for u in armed_units(stage.state) if stage.state.roster.of_unit(u.id)]


def _free_troops(stage) -> list:
    return [u for u in armed_units(stage.state) if stage.state.roster.of_unit(u.id) is None]


def _troops(stage) -> bool:
    """Au moins deux unités sans chef, et de quoi recruter leur général."""
    _treasury(stage)
    while len(_free_troops(stage)) < 2:
        if recruit_near(stage, capital(stage.state).center_tile_id) is None:
            return False
    return True


def _led(stage) -> bool:
    """Un général mène des unités."""
    if _leaders(stage):
        return True
    if not _troops(stage):
        return False
    character = _recruit(stage, "general")
    units = _free_troops(stage)
    if character is None:
        return False
    return stage.engine.characters.appoint_group(character.id, units[:character.group_size], PLAYER)


def _rested(stage) -> bool:
    """Au moins deux unités menées, reposées une fois pour qu'on puisse les choisir."""
    if not _led(stage):
        return False
    if len(_led_units(stage)) < 2:
        leader = _leaders(stage)[0]
        units = [u for u in armed_units(stage.state) if u.id in leader.units]
        if not _troops(stage):
            return False
        units += _free_troops(stage)[:2 - len(units)]
        stage.engine.characters.appoint_group(leader.id, units, PLAYER)
        stage.memo.pop("rested", None)
    if not stage.memo.get("rested"):
        stage.memo["rested"] = True
        for unit in armed_units(stage.state):
            rest(unit)
        stage.changed()
    return True


# ---------- Ce qu'il faut montrer ----------


def _point_capital(stage, selected) -> Pointer:
    return Pointer((capital(stage.state).center_tile_id,))


def _point_free(stage, selected) -> Pointer:
    if len(stage.chosen) >= 2:
        return Pointer()
    units = [u for u in _free_troops(stage) if u not in stage.chosen]
    return Pointer(tuple(u.tile_id for u in units)[:3])


def _point_led(stage, selected) -> Pointer:
    """Les unités menées qu'il reste à choisir : il en faut deux pour voir le panneau du groupe."""
    led = _led_units(stage)
    if len(stage.chosen) >= 2 and any(u in stage.chosen for u in led):
        return Pointer()
    return Pointer(tuple(u.tile_id for u in led if u not in stage.chosen)[:3])


STEPS = (
    Step(
        "conseil", "Des lieutenants",
        "Gouverneurs, généraux et explorateurs agissent pour vous à la fin de votre tour. Ils ne "
        "déclarent pas de guerre et ne fondent pas de ville.",
        goals=(("characters", "Ouvrir les personnages : touche O"),),
        need="treasury", target="characters", panel="characters",
        panel_text="Voici les candidats du moment. Personne n'est encore à vous.",
        praise="Que de beaux visages. Enfin, des visages.",
    ),
    Step(
        "gouverneur", "Un gouverneur",
        "Le recrutement coûte de {character_price_min} à {character_price_max} or, puis une solde "
        "par tour en poste. Un gouverneur se nomme depuis sa ville.",
        goals=(("governor", "Clic droit sur {capital}, « Gérer {capital} », puis « Nommer un "
                            "gouverneur »"),),
        need="treasury", target="capital", menu="manage_city", panel="city characters",
        panel_text="« Nommer un gouverneur », puis « Recruter et nommer ». Absent ? Échap, puis "
                   "{capital}.",
        praise="{capital} a un chef. Un autre que vous.",
    ),
    Step(
        "consignes", "Les consignes",
        "« Propose seulement » : il prépare chaque action et attend votre accord. Prudent, "
        "Équilibré ou Offensif règlent son tempérament, « Tous les réglages » le reste.",
        goals=(("proposing", "Personnages (O) : choisir « Propose seulement »"),),
        need="governed", target="characters", panel="characters",
        panel_text="Choisissez votre gouverneur à gauche, puis « Propose seulement ».",
        praise="Il demandera avant de dépenser. Quelle audace.",
    ),
    Step(
        "avis", "Dire oui ou non",
        "Finissez le tour : il vous soumettra ses idées, comptées sur le bouton des personnages. "
        "Ses comptes rendus sont juste en dessous.",
        goals=(("next_turn", "Finir le tour (Espace)"),
               ("answered", "Accepter ou refuser une proposition (O)")),
        need="advised", target="advice", panel="characters",
        panel_text="Sous « propose » : « Accepter » ou « Refuser ».",
        praise="Vous avez tranché. C'est tout un métier.",
    ),
    Step(
        "general", "Un général",
        "Un général mène {group_min} à {group_max} unités : défense, patrouille ou conquête. Un "
        "explorateur, lui, part voir le monde. On les nomme depuis une sélection.",
        goals=(("leader", "Choisir des soldats, puis « Confier à un personnage »"),),
        need="troops", target="free", panel="characters",
        panel_text="« Recruter et nommer » sous un portrait. Absent ? Échap, puis vos soldats.",
        praise="Ils ont un chef. Ils avaient surtout des ampoules.",
    ),
    Step(
        "urgence", "Une consigne d'urgence",
        "Deux boutons rappellent tout le monde d'un coup : « Tous en défense » et « Plus aucune "
        "dépense ». « Retour à la normale » les annule.",
        goals=(("urgency", "Personnages (O) : cliquer « Tous en défense »"),),
        need="led", target="characters", panel="characters",
        panel_text="En haut : « Tous en défense ».",
        praise="Tout le monde aux abris, bannières comprises.",
    ),
    Step(
        "reprendre", "Reprendre la main",
        "Vos ordres priment toujours. Choisissez des unités menées, d'un clic ou d'un "
        "rectangle, pour les rendre à votre seul commandement.",
        goals=(("take_back", "Choisir une ou plusieurs unités menées, puis « Reprendre au personnage »"),),
        need="rested", target="led",
        praise="Elle est à vous. Le général fait la moue.",
    ),
    Step(
        "fin", "Et après ?",
        "Vos personnages gagnent de l'expérience, et peuvent mourir avec leur ville ou leur "
        "troupe. La page Personnages de l'aide (H) détaille le tout.",
    ),
)

CHAPTER = Chapter(
    "personnages", "Personnages",
    "Gouverneurs et généraux : recruter, nommer, régler, et reprendre la main.",
    STEPS, _create,
    needs={"treasury": _treasury, "governed": _governed, "advised": _advised, "troops": _troops,
           "led": _led, "rested": _rested},
    goals={
        "governor": lambda stage: bool(_governors(stage)),
        "proposing": lambda stage: any(c.settings["activity"] == PROPOSE for c in _mine(stage)),
        "next_turn": lambda stage: stage.state.turn > stage.memo.get("turn", stage.state.turn),
        "leader": lambda stage: bool(_leaders(stage)),
        "urgency": lambda stage: stage.state.roster.ordered(PLAYER, "defend"),
    },
    pointers={"capital": _point_capital, "free": _point_free, "led": _point_led,
              "advice": lambda stage, selected: Pointer(
                  button="characters" if any(c.proposals for c in _mine(stage)) else "end_turn")},
)
