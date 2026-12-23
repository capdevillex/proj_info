"""
Ce que l'écran des personnages écrit : des rangées de texte et de boutons, sans les dessiner.

Chaque bouton porte l'action qu'un clic demande, sous forme de tuple. ui/character_panel.py met
ces rangées en page, et ui/character_desk.py transmet les actions au moteur.
"""

from typing import NamedTuple, Optional

from config import GameConfig as gc
from core.characters.model import (
    ACT, ATTACK, COMBAT, DEFEND, DEFENSE, EXPLORE, FLEE, FORBIDDEN, GENERAL,
    GOVERNOR, LEVEL_EFFECTS, LIMITS, MISSION_NAMES, NEEDS, PATROL, PAUSE, PRESETS, PROPOSE,
    TRAITS, TROOPS,
)
from ui.labels import unit_label
from ui.palette import C_GOLD, C_GREEN, C_RED, C_TEXT, C_TEXT_BRIGHT, C_TEXT_DIM
from world.unit import UnitType

REPORTS_SHOWN = 8


class Btn(NamedTuple):
    label: str
    action: Optional[tuple]
    active: bool = False
    muted: bool = False


class Text(NamedTuple):
    text: str
    color: tuple = C_TEXT


class Heading(NamedTuple):
    text: str


class Buttons(NamedTuple):
    buttons: list


class Stepper(NamedTuple):
    label: str
    value: str
    minus: Optional[tuple]
    plus: Optional[tuple]


class Card(NamedTuple):
    """Un portrait et, à sa droite, des lignes de texte [(texte, couleur)]."""

    character: object
    lines: list
    factor: int = 2


class Link(NamedTuple):
    """Ligne cliquable : un compte rendu qui mène à sa tuile."""

    text: str
    color: tuple
    action: Optional[tuple]


def stars(value: int) -> str:
    return f"{value}/3"


def skills(character) -> str:
    return f"Capacité {stars(character.capacity)}, réactivité {stars(character.reactivity)}"


def capacity_line(character, role: str) -> str:
    alert = f"alerte à {character.alert_radius} tuiles"
    if role == GOVERNOR:
        actions = "action" if character.actions == 1 else "actions"
        return f"{character.actions} {actions} par tour, {alert}"
    return f"Mène {character.group_size} unités au plus, {alert}"


def price_line(character) -> str:
    return (f"Recrutement : {character.price} or. Solde : {character.salary} or par tour, "
            "en poste seulement")


def trait_line(character) -> str:
    trait = TRAITS[character.trait]
    return f"{trait.name} : {trait.effect.lower()}"


def post_line(state, character) -> str:
    """Où il est et ce qu'il fait."""
    if character.city is not None:
        city = state.get_city_by_id(character.city)
        return f"Gouverne {city.name}" if city is not None else "Sans poste"
    if character.units:
        count = len(character.units)
        units = "1 unité" if count == 1 else f"{count} unités"
        verb = "Explore avec" if character.mission == EXPLORE else "Mène"
        extra = "" if character.mission == EXPLORE else f" : {MISSION_NAMES[character.mission]}"
        return f"{verb} {units} sur {character.group_size}{extra}"
    return "Sans poste"


# ---------- Recrutement ----------


def recruit_rows(engine, owner: int, context) -> list:
    """Candidats du moment ; `context` dit où le recruter d'un même clic."""
    characters = engine.characters
    rows = [Text(f"D'autres candidats se présentent dans {characters.next_candidates_in()} "
                 "tour(s). La solde n'est due qu'en poste.", C_TEXT_DIM)]
    candidates = characters.candidates(owner)
    if not candidates:
        rows.append(Text("Plus personne ne se présente pour le moment.", C_TEXT_DIM))
    for index, c in candidates:
        rows.append(Card(c, [
            (c.name, C_TEXT_BRIGHT),
            (f"{c.title}, {c.age} ans", C_GOLD),
            (skills(c), C_TEXT),
            (capacity_line(c, c.affinity), C_TEXT_DIM),
            (trait_line(c), C_GREEN),
            (price_line(c), C_TEXT),
        ]))
        error = characters.recruit_error(owner, index)
        if context and context[0] == "group" and len(context[1]) > c.group_size:
            error = f"Mène {c.group_size} unités au plus : réduisez la sélection"
        label = "Recruter et nommer" if context else "Recruter"
        action = ("hire" if context else "recruit", index)
        rows.append(Buttons([Btn(f"{label} ({c.price} or)", action, muted=error is not None)]))
        if error:
            rows.append(Text(error, C_RED))
    return rows


# ---------- Un de mes personnages ----------


def detail_rows(engine, character, context, expanded: bool) -> list:
    state = engine.state
    c, cid = character, character.id
    role = c.post or c.affinity
    xp = c.xp.get(role, 0)
    level = c.level(role)
    ahead = f"{xp}/{gc.CHARACTER_LEVELS[level]}" if level < len(gc.CHARACTER_LEVELS) else "maximum"
    lines = [
        (c.name, C_TEXT_BRIGHT),
        (f"{c.title}, {c.age} ans", C_GOLD),
        (post_line(state, c), C_TEXT_BRIGHT),
        (skills(c), C_TEXT),
        (capacity_line(c, role), C_TEXT_DIM),
        (trait_line(c), C_GREEN),
        (f"Niveau {level}, expérience {ahead}. Solde : {c.salary} or", C_TEXT),
    ]
    rows = [Card(c, lines, 3)]
    if role != c.affinity:
        rows.append(Text(f"Hors de son affinité : {c.agree('il', 'elle')} gagne moins "
                         "d'expérience.", C_TEXT_DIM))
    rows.append(Text(f"Par niveau : {LEVEL_EFFECTS[role][0]}", C_TEXT_DIM))
    if c.post is None:
        rows.append(Text(f"Pour {c.agree('le', 'la')} nommer : panneau d'une ville, ou "
                         "sélection d'unités.", C_TEXT_DIM))
    rows += _appoint_rows(engine, c, context)

    buttons = []
    if c.post is not None:
        buttons += [Btn("Voir sur la carte", ("show", cid)),
                    Btn("Retirer du poste", ("relieve", cid))]
    buttons.append(Btn("Congédier", ("dismiss", cid)))
    rows.append(Buttons(buttons))

    if c.proposals:
        rows.append(Heading(f"{c.agree('Il', 'Elle')} propose"))
        for index, proposal in enumerate(c.proposals):
            rows.append(Link(proposal["text"], C_TEXT_BRIGHT, _goto(proposal["tile"])))
            rows.append(Buttons([Btn("Accepter", ("accept", cid, index)),
                                 Btn("Refuser", ("reject", cid, index))]))

    rows.append(Heading("Comptes rendus"))
    if not c.reports:
        rows.append(Text("Rien à signaler pour le moment.", C_TEXT_DIM))
    for turn, kind, text, tile in reversed(c.reports[-REPORTS_SHOWN:]):
        color = C_RED if kind in ("blocked", "danger") else C_TEXT
        mark = "! " if color == C_RED else ""
        rows.append(Link(f"Tour {turn} : {mark}{text}", color, _goto(tile)))

    rows += _order_rows(state, c)
    rows.append(Buttons([Btn("Masquer les détails" if expanded else "Tous les réglages",
                             ("toggle",), active=expanded)]))
    if expanded:
        rows += setting_rows(c)
    return rows


def _goto(tile):
    return None if tile is None else ("goto", tile)


def _appoint_rows(engine, c, context) -> list:
    """Bouton de nomination quand l'écran a été ouvert depuis une ville ou une sélection."""
    if context is None:
        return []
    kind, value = context
    if kind == "city":
        city = engine.state.get_city_by_id(value)
        if city is None:
            return []
        error = engine.characters.appoint_city_error(c.id, city, c.owner)
        label, action = f"Nommer à la tête de {city.name}", ("appoint_city", c.id)
    else:
        units = [u for u in engine.state.units if u.id in value or u.id in c.units]
        error = engine.characters.appoint_group_error(c.id, units, c.owner)
        label = "Ajouter à son groupe" if c.units else "Lui confier ces unités"
        action = ("appoint_group", c.id)
    rows = [Buttons([Btn(label, action, muted=error is not None)])]
    if error:
        rows.append(Text(error, C_RED))
    return rows


def _order_rows(state, c) -> list:
    """Les réglages les plus utiles : préréglage, activité, mission et cible."""
    cid, settings = c.id, c.settings
    rows = [Heading("Consignes")]
    buttons = [Btn(name, ("preset", cid, key), active=settings["preset"] == key)
               for key, (name, _) in PRESETS.items()]
    if settings["preset"] == "custom":
        buttons.append(Btn("Personnalisé", None, active=True))
    rows.append(Buttons(buttons))
    rows.append(_choice(c, "activity", ((ACT, "Agit"), (PROPOSE, "Propose seulement"),
                                        (PAUSE, "En pause"))))
    if not c.units:
        return rows
    rows.append(Text("Mission :", C_TEXT_DIM))
    rows.append(Buttons([Btn(name, ("mission", cid, key), active=c.mission == key)
                         for key, name in MISSION_NAMES.items()]))
    goal = {COMBAT: "Ville à prendre", DEFENSE: "Position à tenir",
            PATROL: "Parcours", EXPLORE: "Secteur à explorer"}[c.mission]
    if c.mission == PATROL:
        chosen = f"{len(c.patrol)} point(s)" if c.patrol else "à désigner"
    else:
        free = {COMBAT: "au choix parmi les ennemis", DEFENSE: "la ville la plus proche",
                EXPLORE: "toute la carte"}[c.mission]
        chosen = "choix fait sur la carte" if c.target is not None else free
    rows.append(Text(f"{goal} : {chosen}", C_TEXT))
    buttons = [Btn("Désigner sur la carte", ("target", cid))]
    if c.target is not None or c.patrol:
        place = c.patrol[0] if c.patrol else c.target
        buttons += [Btn("Voir", ("goto", place)), Btn("Effacer", ("clear_target", cid))]
    rows.append(Buttons(buttons))
    return rows


# ---------- Tous les réglages ----------


def _choice(c, key: str, options) -> Buttons:
    return Buttons([Btn(label, ("set", c.id, key, value), active=c.settings[key] == value)
                    for value, label in options])


def _step(c, label: str, key: str, step, low, high, text=str) -> Stepper:
    value = c.settings[key]

    def to(new):
        new = round(max(low, min(high, new)), 2)
        return None if new == value else ("set", c.id, key, new)

    return Stepper(label, text(value), to(value - step), to(value + step))


def _on_off(c, label: str, key: str) -> list:
    return [Text(label, C_TEXT_DIM), _choice(c, key, ((True, "Oui"), (False, "Non")))]


def setting_rows(c) -> list:
    role = c.post or c.affinity
    rows = [Heading("Dépenses par tour")]
    rows += [_step(c, "Budget en or", "budget_gold", 5, 0, 500),
             _step(c, "Budget en matériaux", "budget_materials", 5, 0, 500),
             Heading("Ne jamais descendre sous")]
    rows += [_step(c, label, f"reserve_{key}", step, 0, high) for key, label, step, high in (
        ("gold", "Or", 10, 1000), ("food", "Nourriture", 5, 500), ("wood", "Bois", 5, 500),
        ("stone", "Pierre", 5, 500), ("iron", "Fer", 5, 500))]

    rows.append(Heading("Recrutement d'unités"))
    rows.append(_choice(c, "recruit", ((NEEDS, "Selon ses besoins"), (LIMITS, "Avec limites"),
                                       (FORBIDDEN, "Interdit"))))
    if c.settings["recruit"] == LIMITS:
        rows += [_step(c, "Effectif maximal", "limit_size", 1, 1, 8),
                 _step(c, "Prix maximal par unité (or)", "limit_price", 5, 0, 200),
                 _step(c, "Entretien total maximal", "limit_upkeep", 1, 0, 40)]
    if c.settings["recruit"] != FORBIDDEN:
        troops = c.settings["troops"]
        buttons = []
        for name in TROOPS:
            new = [t for t in TROOPS if (t in troops) != (t == name)]
            buttons.append(Btn(unit_label(UnitType[name]), ("set", c.id, "troops", new),
                               active=name in troops))
        rows += [Text("Types autorisés :", C_TEXT_DIM), Buttons(buttons)]

    if role == GOVERNOR:
        return rows + _governor_rows(c)
    rows.append(Heading("Face à l'ennemi"))
    rows.append(_choice(c, "posture", ((FLEE, "Fuir"), (DEFEND, "Se défendre"),
                                       (ATTACK, "Attaquer"))))
    rows += [
        _step(c, "Attaque à partir d'une force de", "threshold", 0.1, 0.5, 3.0,
              lambda v: f"x{v:g}"),
        _step(c, "Repli pour soigner sous", "retreat_hp", 0.1, 0.0, 0.9,
              lambda v: f"{round(v * 100)} % PV"),
        _step(c, "S'éloigne du ravitaillement de", "supply_turns", 1, 0, 6,
              lambda v: f"{v} tour(s)"),
    ]
    if role == GENERAL:
        rows += [Text("Après la guerre, peut renvoyer :", C_TEXT_DIM),
                 _choice(c, "disband", (("never", "Personne"), ("recruits", "Ses recrues"),
                                        ("all", "Tout surplus")))]
    return rows


def _governor_rows(c) -> list:
    settings = c.settings
    rows = [Heading("Développement"),
            _choice(c, "focus", (("balance", "Équilibré"), ("growth", "Croissance"),
                                 ("production", "Production"), ("gold", "Or"),
                                 ("science", "Science"))),
            Text("Bâtiments permis, dans l'ordre de préférence :", C_TEXT_DIM)]
    order = settings["building_order"]
    for index, name in enumerate(order):
        allowed = settings["buildings"].get(name, False)
        permit = {**settings["buildings"], name: not allowed}
        higher = list(order)
        if index:
            higher[index - 1], higher[index] = higher[index], higher[index - 1]
        rows.append(Buttons([
            Btn(f"{index + 1}. {name} : {'oui' if allowed else 'non'}",
                ("set", c.id, "buildings", permit), active=allowed),
            Btn("Monter", ("set", c.id, "building_order", higher), muted=not index),
        ]))
    rows += _on_off(c, "Améliore les entrepôts :", "warehouses")
    rows += [Text("Routes :", C_TEXT_DIM),
             _choice(c, "roads", (("cities", "Relier les villes"),
                                  ("resources", "Vers les ressources"), ("none", "Aucune"))),
             Heading("Achat de terres"),
             _choice(c, "land", (("balance", "Au mieux"), ("never", "Jamais"),
                                 ("food", "Nourriture"), ("wood", "Bois"),
                                 ("stone", "Pierre"), ("iron", "Fer"), ("gold", "Or"))),
             _step(c, "Or dépensé en terres au total", "land_total", 10, 0, 500),
             Heading("Garnison"),
             _step(c, "Unités à garder", "garrison", 1, 0, 5),
             _step(c, "Rayon de surveillance", "radius", 1, 1, 6)]
    return rows
