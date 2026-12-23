"""
Textes de la diplomatie : ce que le joueur peut faire, ce que cela change, et pourquoi c'est
impossible. Fonctions pures, partagées par l'écran de diplomatie, les confirmations et les
infobulles ; les règles viennent de core/systems/diplomacy.py.
"""

from typing import List, NamedTuple, Optional, Tuple

from config import GameConfig as gc
from core.relations import ALLIED, Proposal, Status, are_hostile, status_of
from core.systems import diplomacy as rules
from core.systems import intel
from core.systems.diplomacy import ALLIANCE, EXCHANGE, MAP, PEACE, TRADE, VISION
from ui.labels import resource_label
from ui.rule_values import count
from ui.palette import C_BLUE_ACC, C_GOLD, C_GREEN, C_RED, C_TEXT, C_TEXT_DIM

Line = Tuple[str, tuple]  # (texte, couleur)

# Relation -> (pictogramme, couleur) ; le libellé l'accompagne toujours
STATUS_LOOK = {
    Status.NEUTRAL: ("neutral", C_TEXT),
    Status.WAR: ("swords", C_RED),
    Status.TRUCE: ("peace", C_BLUE_ACC),
    Status.ALLIANCE: ("shield", C_GREEN),
    Status.PROTECTOR: ("crown", C_GREEN),
}


SELL, BUY = "Vendre", "Acheter"


class Action(NamedTuple):
    """Une chose que le joueur peut demander à propos d'un royaume."""

    key: str  # "propose", "end_trade", "gift", "war" ou "break"
    label: str
    effect: str
    error: Optional[str] = None  # raison pour laquelle elle est impossible
    proposal: Optional[Proposal] = None


def truce_left(state, a: int, b: int) -> int:
    """Tours de trêve qui restent entre deux royaumes, 0 hors trêve."""
    if status_of(state, a, b) is not Status.TRUCE:
        return 0
    return state.diplomacy.relation(a, b).truce_until - state.turn


def relation_label(state, player: int, other: int) -> str:
    """État de la relation ; une trêve dit aussi le nombre de tours qu'il lui reste."""
    status = status_of(state, player, other)
    if status is Status.TRUCE:
        return f"{status.value} ({count(truce_left(state, player, other), 'tour')})"
    return status.value


def relation_line(state, player: int, other: int) -> Line:
    """Relation d'un royaume avec le joueur, pour une infobulle."""
    status = status_of(state, player, other)
    text = f"Relation : {relation_label(state, player, other).lower()}"
    if status is Status.PROTECTOR:
        text += " (vous la protégez)" if rules.is_city_state(state, other) else " (il vous protège)"
    return text, STATUS_LOOK[status][1]


def owner_color(state, owner: int) -> tuple:
    """Vert pour le joueur courant, sinon la couleur de sa relation avec ce royaume."""
    if owner == state.current_player:
        return C_GREEN
    return STATUS_LOOK[status_of(state, state.current_player, owner)][1]


def _reputation_line(state, kingdom_id: int) -> Line:
    value = rules.reputation(state, kingdom_id)
    if rules.is_distrusted(state, kingdom_id):
        return f"Réputation : {value}, parole sans valeur", C_RED
    return (f"Réputation : {value}", C_TEXT) if value else ("Réputation : intacte", C_TEXT)


def rumor_line(state, other: int) -> Optional[Line]:
    """Rumeur d'une victoire proche d'un royaume rencontré, sans aucun chiffre, ou None."""
    victory = rules.near_victory(state, other)
    return (f"Proche de la victoire par la {victory}", C_RED) if victory else None


def status_lines(state, player: int, other: int) -> List[Line]:
    """Ce que le joueur sait d'un royaume rencontré et de leur relation."""
    relation, status = state.diplomacy.relation(player, other), status_of(state, player, other)
    color = STATUS_LOOK[status][1]
    since = f" depuis le tour {relation.since}" if relation.since > 0 else ""
    lines = [(f"{status.value}{since}", color)]
    if status is Status.TRUCE:
        left = count(truce_left(state, player, other), "tour")
        lines.append((f"Pas de guerre possible avant le tour {relation.truce_until} ({left})", C_TEXT))
    elif status is Status.ALLIANCE and state.turn < relation.truce_until:
        lines.append((f"Engagement jusqu'au tour {relation.truce_until}", C_TEXT))
    if relation.trade:
        gain = rules.trade_gain(state, player, other)
        lines.append((f"Accord commercial : +{gain} or par tour", C_GOLD))
    if until := intel.vision_until(state, player, other):
        lines.append((f"Sa vision vous est ouverte : encore {count(until - state.turn, 'tour')}", C_GOLD))
    if until := intel.vision_until(state, other, player):
        lines.append((f"Il voit ce que vous voyez : encore {count(until - state.turn, 'tour')}", C_TEXT))
    if rules.is_city_state(state, other):
        return lines + _city_state_lines(state, player, other)
    lines.append(_reputation_line(state, other))
    if rumor := rumor_line(state, other):
        lines.append(rumor)
    known = state.diplomacy.met.get(player, set()) | {player}
    allies = ["vous" if k == player else rules.name_of(state, k)
              for k in rules.allies_of(state, other) if k in known]
    if allies:
        lines.append((f"Allié de : {', '.join(allies)}", C_TEXT))
    enemies = [rules.name_of(state, k) for k in rules.known_kingdoms(state, player)
               if k != other and not rules.is_city_state(state, k) and are_hostile(state, other, k)]
    if enemies:
        lines.append((f"En guerre avec : {', '.join(enemies)}", C_TEXT))
    return lines


def _city_state_lines(state, player: int, city_state: int) -> List[Line]:
    protector = rules.protector_of(state, city_state)
    if protector is None:
        text = "Indépendante, sans protecteur"
    elif protector == player:
        text = f"Vous êtes son protecteur : gardez {gc.INFLUENCE_KEEP} d'influence"
    else:
        text = f"Protégée par {rules.known_name(state, player, protector)}"
    mine = rules.influence(state, player, city_state)
    return [(text, C_TEXT),
            (f"Votre influence : {mine}/{gc.INFLUENCE_MAX}", C_TEXT)]


def actions(state, player: int, other: int) -> List[Action]:
    """Actions qui ont un sens dans la relation actuelle, possibles ou non."""
    relation, status = state.diplomacy.relation(player, other), status_of(state, player, other)
    city_state = rules.is_city_state(state, other)

    def offer(kind: str, label: str, effect: str, gold: int = 0) -> Action:
        proposal = Proposal(kind, player, other, gold=gold)
        return Action("propose", label, effect, rules.proposal_error(state, proposal), proposal)

    if status is Status.WAR:
        return [
            offer(PEACE, "Proposer la paix",
                  f"Trêve de {gc.TRUCE_TURNS} tours, puis neutralité ; commerce possible"),
            offer(PEACE, f"Paix contre {gc.PEACE_GOLD} or",
                  "Plus convaincant ; versés seulement en cas d'accord",
                  gc.PEACE_GOLD),
        ]
    result = []
    if city_state:
        gain = gc.GIFT_INFLUENCE // 2 if rules.is_distrusted(state, player) else gc.GIFT_INFLUENCE
        result.append(Action(
            "gift", f"Donner {gc.GIFT_GOLD} or",
            f"+{gain} d'influence. {gc.INFLUENCE_TRADE} ouvre le commerce, "
            f"{gc.INFLUENCE_PROTECTOR} le protectorat",
            rules.gift_error(state, player, other)))
    gain = rules.trade_gain(state, player, other)
    if relation.trade:
        result.append(Action("end_trade", "Rompre le commerce", f"{gain} or par tour en moins pour chacun"))
    else:
        result.append(offer(TRADE, "Accord commercial",
                            f"+{gain} or par tour chacun, contre {gc.TRADE_OPENING_GOLD} or à l'ouverture"))
    if status in ALLIED:
        loss = (f"{gc.INFLUENCE_AGGRESSION_LOSS} d'influence" if city_state
                else f"{gc.REPUTATION_BETRAYAL} de réputation")
        result.append(Action("break", "Quitter le protectorat" if city_state else "Rompre l'alliance",
                             f"Trêve de {gc.BREAK_TRUCE_TURNS} tours : -{loss}",
                             rules.break_error(state, player, other)))
        return result
    if city_state:
        effect = f"+{gc.CITY_STATE_TRIBUTE} or par tour et ravitaillement ; qui l'attaque vous attaque"
        result.append(offer(ALLIANCE, "La protéger", effect))
    else:
        result.append(offer(ALLIANCE, "Proposer une alliance",
                            "Défense mutuelle et ravitaillement chez l'autre"))
    defenders = [rules.known_name(state, player, k) for k in rules.defenders_of(state, other)]
    effect = f"-{gc.REPUTATION_WAR} de réputation"
    if defenders:
        effect += f". Défense assurée par {', '.join(defenders)}"
    result.append(Action("war", "Déclarer la guerre", effect, rules.war_error(state, player, other)))
    return result


def exchanges(state, player: int, other: int) -> List[Action]:
    """Ventes puis achats possibles par lot, dans l'ordre des matériaux."""
    if are_hostile(state, player, other):
        return []
    result = []
    for selling in (True, False):
        for resource in gc.EXCHANGE_PRICES:
            proposal = Proposal(EXCHANGE, player, other, resource=resource, selling=selling)
            price = rules.exchange_price(state, proposal)
            verb, sign = (SELL, "+") if selling else (BUY, "-")
            result.append(Action(
                "propose", f"{sign}{price} or",
                f"{verb} {gc.EXCHANGE_LOT} {resource_label(resource).lower()} pour {price} or",
                rules.proposal_error(state, proposal), proposal))
    return result


def intel_offers(state, player: int, other: int) -> List[Action]:
    """Achats de sa carte et de sa vision ; aucun en guerre."""
    if are_hostile(state, player, other):
        return []
    result = []
    for kind, label, effect in (
        (MAP, "Sa carte", "Découvrir les tuiles qu'il connaît, sans les voir en direct"),
        (VISION, "Sa vision", f"Voir ce qu'il voit pendant {gc.VISION_TURNS} tours, sauf en cas de guerre"),
    ):
        proposal = Proposal(kind, player, other)
        error = rules.proposal_error(state, proposal)
        if (kind == MAP and intel.map_error(state, player, other)) or (
            kind == VISION and intel.vision_error(state, player, other)
        ):
            text = label  # rien à vendre : le prix n'a pas de sens
        else:
            text = f"{label} : {rules.intel_price(state, proposal)} or"
        result.append(Action("propose", text, effect, error, proposal))
    return result


def offer_text(state, proposal: Proposal) -> str:
    """Offre reçue, du point de vue de celui qui doit répondre."""
    if proposal.kind == PEACE:
        gift = f" et donne {proposal.gold} or" if proposal.gold else ""
        return f"Propose la paix{gift} : trêve de {gc.TRUCE_TURNS} tours"
    if proposal.kind == ALLIANCE:
        return "Propose une alliance : défense mutuelle et ravitaillement chez l'autre"
    if proposal.kind == TRADE:
        gain = rules.trade_gain(state, proposal.sender, proposal.receiver)
        return f"Propose un accord commercial : +{gain} or par tour, {gc.TRADE_OPENING_GOLD} or à l'ouverture"
    if proposal.kind == MAP:
        return f"Propose d'acheter votre carte pour {rules.intel_price(state, proposal)} or"
    if proposal.kind == VISION:
        price = rules.intel_price(state, proposal)
        return f"Propose d'acheter votre vision pendant {gc.VISION_TURNS} tours pour {price} or"
    material = f"{gc.EXCHANGE_LOT} {resource_label(proposal.resource).lower()}"
    verb = "vous vendre" if proposal.selling else "vous acheter"
    return f"Propose de {verb} {material} pour {rules.exchange_price(state, proposal)} or"


def war_lines(state, player: int, other: int) -> List[Line]:
    """Conséquences d'une déclaration de guerre, à lire avant de confirmer."""
    name, relation = rules.name_of(state, other), state.diplomacy.relation(player, other)
    lines = [(f"Vous êtes neutre envers {name}.", C_TEXT)]
    defenders = [rules.known_name(state, player, k) for k in rules.defenders_of(state, other)]
    if defenders:
        lines.append((f"Vous serez aussi en guerre avec {', '.join(defenders)}.", C_RED))
    lines.append((f"Votre réputation perdra {gc.REPUTATION_WAR} points.", C_RED))
    if relation.trade:
        lines.append(("Votre accord commercial sera rompu.", C_RED))
    if rules.is_city_state(state, other):
        lines.append((f"Les autres cités-états vous retireront {gc.INFLUENCE_AGGRESSION_LOSS} "
                      "d'influence.", C_RED))
    lines.append((f"Ses villes ne peuvent être occupées qu'à partir du tour {state.turn + 1},", C_TEXT))
    lines.append(("et tombent si l'occupant y tient un tour.", C_TEXT))
    lines.append((f"Paix négociable à partir du tour {state.turn + gc.WAR_MIN_TURNS}.", C_TEXT_DIM))
    return lines


def break_lines(state, player: int, other: int) -> List[Line]:
    """Conséquences d'une rupture d'alliance ou de protectorat."""
    if rules.is_city_state(state, other):
        loss = f"Vous perdrez {gc.INFLUENCE_AGGRESSION_LOSS} d'influence et son tribut."
    else:
        loss = f"Votre réputation perdra {gc.REPUTATION_BETRAYAL} points."
    return [
        (loss, C_RED),
        ("Vous ne vous défendrez plus l'un l'autre.", C_TEXT),
        (f"Trêve jusqu'au tour {state.turn + gc.BREAK_TRUCE_TURNS}.", C_TEXT_DIM),
    ]
