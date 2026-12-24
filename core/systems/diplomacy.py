"""
Diplomatie : guerre, paix, alliances, commerce et cités-états.

Les cinq états et leurs passages permis sont décrits dans core/relations.py. Règles, chiffrées
dans config.py :

    Neutre      État de départ de tous. Chacun traverse librement le territoire, les forts et
                les unités de l'autre, sans zone de contrôle, mais ne s'arrête pas au centre de
                ses villes et ne bâtit rien chez lui. L'attaque d'une unité ne vaut pas
                déclaration : il faut déclarer la guerre d'abord.
    Guerre      La déclarer à un royaume neutre coûte de la réputation et attire ses alliés
                dans le conflit. Aucune ville de la victime ne peut être prise le tour même.
    Trêve       Une paix se négocie après quelques tours de guerre, avec de l'or si l'on veut.
                Elle ouvre une trêve pendant laquelle la guerre ne peut pas être déclarée,
                puis les deux royaumes redeviennent neutres.
    Alliance    Se noue après une assez longue paix. Les alliés se défendent (attaquer l'un, c'est
                attaquer l'autre) et ravitaillent leurs unités. Ils ne partagent pas leur vue, et
                l'un n'est pas entraîné dans une guerre que l'autre déclare. La rompre coûte
                cher en réputation et ouvre une courte trêve.
    Commerce    Un accord rapporte de l'or à chaque tour aux deux signataires, contre des frais
                d'ouverture perdus si la guerre éclate. Les matériaux s'échangent aussi par lots.
    Cité-état   Dons, accord commercial et ennemis abattus près d'elle donnent de l'influence ;
                assez d'influence permet d'en devenir le protecteur, qui touche un tribut et se
                ravitaille chez elle. L'attaquer, c'est entrer en guerre avec son protecteur.
                Elle reste neutre dans les guerres de celui-ci.

Toute trêve a une fin et une paix ne se signe qu'à deux : la guerre redevient toujours possible,
donc la Domination aussi, qui exige d'éliminer même ses alliés (voir victory.py).

Les fonctions répondent aux questions sans rien modifier ; la classe Diplomacy, attribut
`diplomacy` du moteur, est le seul moyen d'agir pour l'interface comme pour les IA.
"""

import traceback
from typing import Callable, List, NamedTuple, Optional

from config import GameConfig as gc
from core import journal
from core.history import WAR
from core.map_size import MapSize
from core.relations import ALLIED, Proposal, Status, are_allied, are_hostile, status_of
from core.systems import intel, market
from core.systems.movement import Movement
from core.systems.networks import Network, city_networks
from core.systems.victory import Victory
from world.technology import TECH_TREE

PEACE, ALLIANCE, TRADE, EXCHANGE = "peace", "alliance", "trade", "exchange"
MAP, VISION = "map", "vision"  # l'expéditeur achète la carte ou la vision du destinataire


class Reply(NamedTuple):
    """Suite donnée à une proposition ; accepted vaut None si un humain doit encore répondre."""

    accepted: Optional[bool]
    text: str


# ---------- Questions ----------


def name_of(state, kingdom_id: int) -> str:
    kingdom = state.get_kingdom(kingdom_id)
    return kingdom.name if kingdom else f"Royaume {kingdom_id + 1}"


def known_name(state, viewer: int, kingdom_id: int) -> str:
    """Nom d'un royaume pour un autre, sans révéler celui qu'il n'a pas rencontré."""
    known = kingdom_id == viewer or state.diplomacy.knows(viewer, kingdom_id)
    return name_of(state, kingdom_id) if known else "un royaume inconnu"


def is_city_state(state, kingdom_id: int) -> bool:
    kingdom = state.get_kingdom(kingdom_id)
    return kingdom is not None and kingdom.is_city_state


def in_play(state, kingdom_id: int) -> bool:
    """Le royaume existe et n'a pas perdu toutes ses villes et tous ses colons."""
    return state.get_kingdom(kingdom_id) is not None and Victory.has_foothold(state, kingdom_id)


def known_kingdoms(state, kingdom_id: int) -> List[int]:
    """Royaumes encore en jeu que celui-ci a rencontrés, dans l'ordre de la partie."""
    met = state.diplomacy.met.get(kingdom_id, ())
    return [k.kingdom_id for k in state.kingdoms if k.kingdom_id in met and in_play(state, k.kingdom_id)]


def allies_of(state, kingdom_id: int) -> List[int]:
    return [
        k.kingdom_id for k in state.kingdoms
        if are_allied(state, kingdom_id, k.kingdom_id) and in_play(state, k.kingdom_id)
    ]


def protector_of(state, city_state: int) -> Optional[int]:
    """Royaume qui protège une cité-état, None si elle est indépendante."""
    return next(iter(allies_of(state, city_state)), None)


def defenders_of(state, kingdom_id: int) -> List[int]:
    """Royaumes qui entreront en guerre contre l'agresseur de celui-ci."""
    # Une cité-état protégée reste neutre dans les guerres de son protecteur
    return [k for k in allies_of(state, kingdom_id) if not is_city_state(state, k)]


def reputation(state, kingdom_id: int) -> int:
    return state.diplomacy.reputation.get(kingdom_id, 0)


def is_distrusted(state, kingdom_id: int) -> bool:
    """Le royaume a trop trahi pour qu'une IA s'engage avec lui."""
    return reputation(state, kingdom_id) <= gc.DIPLOMACY_DISTRUST


def influence(state, kingdom_id: int, city_state: int) -> int:
    return state.diplomacy.influence.get((kingdom_id, city_state), 0)


def near_victory(state, kingdom_id: int) -> Optional[str]:
    """Victoire dont un grand royaume s'approche (« richesse » ou « technologie »), ou None.

    C'est une rumeur que tous ceux qui le connaissent entendent : le joueur la lit dans l'écran
    de diplomatie, et les IA en tiennent compte.
    """
    kingdom = state.get_kingdom(kingdom_id)
    if kingdom is None or kingdom.is_city_state:
        return None
    if len(kingdom.researched) >= gc.VICTORY_RUMOR_SHARE * len(TECH_TREE):
        return "technologie"
    gold = state.player_resources[kingdom_id].get("gold", 0)
    if gold >= gc.VICTORY_RUMOR_SHARE * MapSize.of(state.map).wealth_goal:
        return "richesse"
    return None


def trade_gain(state, a: int, b: int) -> int:
    """Or que rapporte à chacun, par tour, un accord commercial entre deux royaumes."""
    smallest = min(len(state.get_cities_by_owner(a)), len(state.get_cities_by_owner(b)))
    return gc.TRADE_BASE_GOLD + smallest // gc.TRADE_CITIES_PER_GOLD if smallest else 0


def income(state, kingdom_id: int) -> int:
    """Or que le royaume reçoit à chaque tour de ses accords et des cités-états qu'il protège."""
    total = 0
    for kingdom in state.kingdoms:
        other = kingdom.kingdom_id
        relation = state.diplomacy.relation(kingdom_id, other)
        if other == kingdom_id or relation.status is Status.WAR:
            continue
        if relation.trade:
            total += trade_gain(state, kingdom_id, other)
        if relation.status is Status.PROTECTOR and kingdom.is_city_state and in_play(state, other):
            total += gc.CITY_STATE_TRIBUTE
    return total


def contact_error(state, a: int, b: int) -> Optional[str]:
    """Raison pour laquelle a ne peut pas traiter avec b, ou None."""
    if a == b or not in_play(state, a) or not in_play(state, b):
        return "Ce royaume n'est plus en jeu"
    return None if state.diplomacy.knows(a, b) else "Vous ne l'avez pas encore rencontré"


def war_error(state, a: int, b: int) -> Optional[str]:
    """Raison pour laquelle a ne peut pas déclarer la guerre à b, ou None."""
    status = status_of(state, a, b)
    if error := contact_error(state, a, b):
        return error
    if status is Status.WAR:
        return "Vous êtes déjà en guerre"
    if status is Status.ALLIANCE:
        return "Rompez d'abord l'alliance"
    if status is Status.PROTECTOR:
        return "Quittez d'abord le protectorat"
    if status is Status.TRUCE:
        return f"Trêve jusqu'au tour {state.diplomacy.relation(a, b).truce_until}"
    for ally in defenders_of(state, b):
        link = status_of(state, a, ally)
        if link is Status.ALLIANCE:
            return f"Défendu par {name_of(state, ally)}, votre allié"
        if link is Status.TRUCE:
            until = state.diplomacy.relation(a, ally).truce_until
            return f"Défendu par {known_name(state, a, ally)} : trêve jusqu'au tour {until}"
    return None


def break_error(state, a: int, b: int) -> Optional[str]:
    """Raison pour laquelle a ne peut pas rompre son alliance avec b, ou None."""
    relation = state.diplomacy.relation(a, b)
    if relation.status not in ALLIED:
        return "Vous n'êtes pas alliés"
    if state.turn < relation.truce_until:
        return f"Engagement jusqu'au tour {relation.truce_until}"
    return None


def gift_error(state, a: int, city_state: int) -> Optional[str]:
    """Raison pour laquelle a ne peut pas faire un don à une cité-état, ou None."""
    if error := contact_error(state, a, city_state):
        return error
    if not is_city_state(state, city_state) or is_city_state(state, a):
        return "Seule une cité-état reçoit des dons"
    if are_hostile(state, a, city_state):
        return "Vous êtes en guerre"
    if influence(state, a, city_state) >= gc.INFLUENCE_MAX:
        return "Votre influence est au maximum"
    again = state.diplomacy.gifts.get((a, city_state), -gc.GIFT_COOLDOWN) + gc.GIFT_COOLDOWN
    if state.turn < again:
        return f"Prochain don au tour {again}"
    if state.player_resources[a]["gold"] < gc.GIFT_GOLD:
        return f"Il faut {gc.GIFT_GOLD} or"
    return None


def topic(proposal: Proposal) -> str:
    """Sujet d'une proposition : un refus ne bloque que les suivantes sur le même sujet."""
    if proposal.kind == EXCHANGE:
        return f"{EXCHANGE}:{proposal.resource}:{proposal.selling}"
    return proposal.kind


def proposal_error(state, proposal: Proposal, new: bool = True) -> Optional[str]:
    """Raison pour laquelle une proposition est impossible, ou None.

    Args:
        new: vérifie aussi qu'elle peut être envoyée (refus récent, réponse en attente).
    """
    a, b, diplomacy = proposal.sender, proposal.receiver, state.diplomacy
    if error := contact_error(state, a, b):
        return error
    if new:
        if any((p.sender, p.receiver, topic(p)) == (a, b, topic(proposal)) for p in diplomacy.proposals):
            return "Votre offre attend une réponse"
        wait = gc.EXCHANGE_COOLDOWN if proposal.kind == EXCHANGE else gc.PROPOSAL_COOLDOWN
        again = diplomacy.refusals.get((a, b, topic(proposal)), -wait) + wait
        if state.turn < again:
            return f"Refusé récemment : réessayez au tour {again}"
    if proposal.gold > state.player_resources[a]["gold"]:
        return f"Il faut {proposal.gold} or"
    return _TERMS[proposal.kind](state, a, b, proposal)


def _peace_error(state, a: int, b: int, proposal: Proposal) -> Optional[str]:
    relation = state.diplomacy.relation(a, b)
    if relation.status is not Status.WAR:
        return "Vous n'êtes pas en guerre"
    if state.turn < relation.since + gc.WAR_MIN_TURNS:
        return f"Négociable à partir du tour {relation.since + gc.WAR_MIN_TURNS}"
    return None


def _alliance_error(state, a: int, b: int, proposal: Proposal) -> Optional[str]:
    relation = state.diplomacy.relation(a, b)
    if relation.status in ALLIED:
        return "Vous êtes déjà alliés"
    if relation.status is Status.WAR:
        return "Il faut d'abord faire la paix"
    if is_city_state(state, b):
        return _protection_error(state, a, b)
    if is_city_state(state, a):
        return "Une cité-état ne choisit pas son protecteur"
    if state.turn < relation.since + gc.ALLIANCE_PEACE_TURNS:
        return f"Trop tôt : possible au tour {relation.since + gc.ALLIANCE_PEACE_TURNS}"
    for one, other in ((a, b), (b, a)):
        for ally in defenders_of(state, one):
            if are_hostile(state, ally, other):
                whose = "votre allié" if one == a else f"allié de {name_of(state, one)}"
                return f"Guerre entre {name_of(state, other)} et {known_name(state, a, ally)}, {whose}"
    return None


def _protection_error(state, a: int, city_state: int) -> Optional[str]:
    mine, protector = influence(state, a, city_state), protector_of(state, city_state)
    needed = gc.INFLUENCE_PROTECTOR
    if protector is not None:
        needed = max(needed, influence(state, protector, city_state) + gc.INFLUENCE_TAKEOVER)
        if needed > gc.INFLUENCE_MAX:
            return f"Fidèle à {known_name(state, a, protector)}"
    return f"Influence insuffisante : {mine}/{needed}" if mine < needed else None


def _trade_error(state, a: int, b: int, proposal: Proposal) -> Optional[str]:
    relation = state.diplomacy.relation(a, b)
    if relation.trade:
        return "Accord déjà en cours"
    if relation.status is Status.WAR:
        return "Il faut d'abord faire la paix"
    for kingdom_id in (a, b):
        if not state.get_cities_by_owner(kingdom_id):
            return f"Aucune ville : {name_of(state, kingdom_id)}"
    if state.player_resources[a]["gold"] < gc.TRADE_OPENING_GOLD:
        return f"Il faut {gc.TRADE_OPENING_GOLD} or"
    if is_city_state(state, b) and influence(state, a, b) < gc.INFLUENCE_TRADE:
        return f"Influence insuffisante : {influence(state, a, b)}/{gc.INFLUENCE_TRADE}"
    if not is_city_state(state, b) and state.player_resources[b]["gold"] < gc.TRADE_OPENING_GOLD:
        return f"Or insuffisant : {name_of(state, b)}"
    return None


def exchange_price(state, proposal: Proposal) -> int:
    """Or que coûte le lot d'un échange : le prix de l'IA concernée, sinon celui de référence.

    Entre deux IA, c'est celle qui reçoit l'offre qui fixe le prix.
    """
    if proposal.price:
        return proposal.price
    humans = state.human_ids
    ai = next((k for k in (proposal.receiver, proposal.sender) if k not in humans), None)
    if ai is None:
        return gc.EXCHANGE_PRICES[proposal.resource]
    seller = proposal.sender if proposal.selling else proposal.receiver
    return market.quote(state, ai, proposal.resource, sells=seller == ai)


def _resale_error(state, kingdom_id: int, resource: str, selling: bool) -> Optional[int]:
    """Tour à partir duquel un royaume peut vendre (ou acheter) ce matériau, None s'il le peut."""
    past = state.diplomacy.bought if selling else state.diplomacy.sold
    again = past.get((kingdom_id, resource), -gc.MARKET_RESALE_TURNS) + gc.MARKET_RESALE_TURNS
    return again if state.turn < again else None


def _exchange_error(state, a: int, b: int, proposal: Proposal) -> Optional[str]:
    relation = state.diplomacy.relation(a, b)
    if relation.status is Status.WAR:
        return "Il faut d'abord faire la paix"
    if relation.last_exchange == state.turn:
        return "Un seul échange par tour"
    seller, buyer = (a, b) if proposal.selling else (b, a)
    stock, room = _seller_network(state, seller, proposal.resource), _buyer_network(state, buyer, proposal.resource)
    if stock is None or stock[proposal.resource] < gc.EXCHANGE_LOT:
        return "Votre stock est insuffisant" if seller == a else f"Stock insuffisant : {name_of(state, b)}"
    if room is None or _room(room, proposal.resource) < gc.EXCHANGE_LOT:
        return "La place manque dans vos villes" if buyer == a else f"Place insuffisante : {name_of(state, b)}"
    for kingdom_id, selling, deed in ((seller, True, "acheté"), (buyer, False, "vendu")):
        if again := _resale_error(state, kingdom_id, proposal.resource, selling):
            who = "Vous venez" if kingdom_id == a else f"{name_of(state, b)} vient"
            return f"{who} d'en avoir {deed} : possible au tour {again}"
    price = exchange_price(state, proposal)
    if state.player_resources[buyer]["gold"] < price:
        return f"Il faut {price} or" if buyer == a else f"Or insuffisant : {name_of(state, b)}"
    return None


def intel_price(state, proposal: Proposal) -> int:
    """Or demandé pour une carte ou une vision : celui de l'offre envoyée, sinon le prix du jour."""
    price = intel.map_price if proposal.kind == MAP else intel.vision_price
    return proposal.price or price(state, proposal.sender, proposal.receiver)


def _intel_error(state, a: int, b: int, proposal: Proposal) -> Optional[str]:
    if status_of(state, a, b) is Status.WAR:
        return "Il faut d'abord faire la paix"
    check = intel.map_error if proposal.kind == MAP else intel.vision_error
    if error := check(state, a, b):
        return error
    price = intel_price(state, proposal)
    return f"Il faut {price} or" if state.player_resources[a]["gold"] < price else None


_INTEL = (MAP, VISION)
_TERMS = {
    PEACE: _peace_error, ALLIANCE: _alliance_error, TRADE: _trade_error, EXCHANGE: _exchange_error,
    MAP: _intel_error, VISION: _intel_error,
}


def _seller_network(state, kingdom_id: int, resource: str) -> Optional[Network]:
    """Réseau qui livre un matériau vendu : le mieux fourni."""
    return max(city_networks(state, kingdom_id), key=lambda n: n[resource], default=None)


def _room(network: Network, resource: str) -> float:
    return network.capacity(resource) - network[resource]


def _buyer_network(state, kingdom_id: int, resource: str) -> Optional[Network]:
    """Réseau qui reçoit un matériau acheté : celui qui a le plus de place."""
    return max(city_networks(state, kingdom_id), key=lambda n: _room(n, resource), default=None)


# ---------- Actions ----------


class Diplomacy:
    """Actions diplomatiques d'une partie ; chacune vérifie sa règle avant de s'appliquer."""

    def __init__(self, engine):
        self._engine = engine
        self.on_event: Optional[Callable] = None  # observateur (type, royaume, royaume), pour les mesures

    @property
    def state(self):
        return self._engine.state

    @property
    def _data(self):
        return self._engine.state.diplomacy

    # ---------- Rencontres et nouvelles ----------

    def look(self, kingdom_id: int, mask: int) -> None:
        """Fait connaître à un royaume ceux dont il voit une unité ou le territoire."""
        state = self.state
        met = self._data.met.setdefault(kingdom_id, set())
        unknown = {k.kingdom_id for k in state.kingdoms} - met - {kingdom_id}
        if not unknown:
            return
        seen = {u.owner for u in state.units if u.owner in unknown and mask >> u.tile_id & 1}
        seen |= {
            c.owner for c in state.cities
            if c.owner in unknown - seen and any(mask >> t & 1 for t in c.tile_ids)
        }
        for other in sorted(seen):
            self._introduce(kingdom_id, other)

    def _introduce(self, kingdom_id: int, other: int) -> None:
        if not self._data.knows(kingdom_id, other):
            self._data.met.setdefault(kingdom_id, set()).add(other)
            status = status_of(self.state, kingdom_id, other)
            self.tell(
                kingdom_id, f"Rencontre : {name_of(self.state, other)} ({status.value.lower()})", "info"
            )

    def tell(self, kingdom_id: int, text: str, level: str, tile_id: Optional[int] = None) -> None:
        """Garde une nouvelle pour un joueur humain, jusqu'à son tour, et l'inscrit au journal."""
        if kingdom_id in self.state.human_ids:
            self._data.news.setdefault(kingdom_id, []).append((text, level))
            self._engine.note(kingdom_id, journal.NEWS, level, text, tile_id)

    def _announce(self, kind: str, a: int, b: int, text: str, level: str = "info") -> None:
        """Annonce un événement à ses deux acteurs, et aux joueurs qui les connaissent tous deux."""
        for kingdom_id in self.state.human_ids:
            known = self._data.met.get(kingdom_id, set()) | {kingdom_id}
            if {a, b} <= known:
                self.tell(kingdom_id, text, level if kingdom_id in (a, b) else "info")
        if self.on_event is not None:
            self.on_event(kind, a, b)

    def pop_news(self, kingdom_id: int) -> list:
        """Nouvelles en attente d'un joueur : [(texte, niveau)]. Elles ne sont données qu'une fois."""
        return self._data.news.pop(kingdom_id, [])

    def received(self, kingdom_id: int) -> List[Proposal]:
        """Offres qui attendent la réponse d'un joueur humain."""
        return [p for p in self._data.proposals if p.receiver == kingdom_id]

    # ---------- Guerre et ruptures ----------

    def declare_war(self, a: int, b: int) -> bool:
        """Déclare la guerre à un royaume en paix ; ses alliés le défendent."""
        if war_error(self.state, a, b) is not None:
            return False
        state, names = self.state, [name_of(self.state, k) for k in (a, b)]
        defenders = defenders_of(state, b)
        self._introduce(b, a)
        self._damage_reputation(a, gc.REPUTATION_WAR)
        self._open_war(a, b)
        self._announce("war", a, b, f"Guerre déclarée : {names[0]} contre {names[1]}", "danger")
        if is_city_state(state, b):
            self._offend_city_states(a, b)
        for ally in defenders:
            if not are_hostile(state, a, ally):
                self._introduce(ally, a)
                self._introduce(a, ally)
                self._open_war(a, ally)
                self._announce(
                    "defence", ally, a,
                    f"Guerre pour défendre {names[1]} : {name_of(state, ally)} contre {names[0]}", "danger",
                )
        return True

    def _open_war(self, a: int, b: int) -> None:
        self.state.history.note(self.state.turn, WAR, a, b)
        relation = self._data.edit(a, b)
        relation.status, relation.since = Status.WAR, self.state.turn
        relation.truce_until, relation.trade = 0, False
        self._data.influence.pop((a, b), None)
        self._data.influence.pop((b, a), None)
        self._data.proposals = [p for p in self._data.proposals if {p.sender, p.receiver} != {a, b}]
        if any([self._data.vision.pop(key, None) for key in ((a, b), (b, a))]):
            self._refresh_view()

    def _damage_reputation(self, kingdom_id: int, loss: int) -> None:
        self._data.reputation[kingdom_id] = max(gc.REPUTATION_MIN, reputation(self.state, kingdom_id) - loss)

    def _offend_city_states(self, aggressor: int, victim: int) -> None:
        """Les autres cités-états se méfient de qui s'en prend à l'une d'elles."""
        for kingdom in self.state.kingdoms:
            if kingdom.is_city_state and kingdom.kingdom_id != victim:
                self._add_influence(aggressor, kingdom.kingdom_id, -gc.INFLUENCE_AGGRESSION_LOSS)

    def _add_influence(self, kingdom_id: int, city_state: int, amount: int) -> None:
        value = influence(self.state, kingdom_id, city_state) + amount
        self._data.influence[kingdom_id, city_state] = max(-gc.INFLUENCE_MAX, min(gc.INFLUENCE_MAX, value))

    def break_alliance(self, a: int, b: int) -> bool:
        """Rompt une alliance, ou une protection : une courte trêve s'ensuit."""
        if break_error(self.state, a, b) is not None:
            return False
        self._set_status(a, b, Status.TRUCE, gc.BREAK_TRUCE_TURNS)
        if is_city_state(self.state, b):
            self._add_influence(a, b, -gc.INFLUENCE_AGGRESSION_LOSS)
        else:
            self._damage_reputation(a, gc.REPUTATION_BETRAYAL)
        self._announce(
            "break", a, b, f"Alliance avec {name_of(self.state, b)} rompue par {name_of(self.state, a)}", "danger"
        )
        return True

    def end_trade(self, a: int, b: int) -> bool:
        """Dénonce un accord commercial. Les frais d'ouverture sont perdus."""
        if not self._data.relation(a, b).trade:
            return False
        self._data.edit(a, b).trade = False
        self._announce(
            "trade_end", a, b, f"Commerce avec {name_of(self.state, b)} rompu par {name_of(self.state, a)}"
        )
        return True

    # ---------- Propositions ----------

    def propose(self, proposal: Proposal) -> Reply:
        """Envoie une offre. Une IA répond aussitôt ; un joueur humain, à son tour de jeu."""
        proposal.turn = self.state.turn
        error = proposal_error(self.state, proposal)
        if error is not None:
            return Reply(False, error)
        a, b = proposal.sender, proposal.receiver
        if proposal.kind == EXCHANGE:
            proposal.price = exchange_price(self.state, proposal)
        elif proposal.kind in _INTEL:
            proposal.price = intel_price(self.state, proposal)
        self._introduce(b, a)
        if b in self.state.human_ids:
            self._data.proposals.append(proposal)
            return Reply(None, "Offre envoyée : réponse à son prochain tour")
        reason = self._ask(proposal)
        if reason is not None:
            self._data.refusals[a, b, topic(proposal)] = self.state.turn
            return Reply(False, reason)
        self._apply(proposal)
        return Reply(True, "Accepté")

    def _ask(self, proposal: Proposal) -> Optional[str]:
        """Raison du refus d'une IA, None si elle accepte."""
        controller = self._engine.controller_of(proposal.receiver)
        if controller is None:
            return "Personne ne répond"
        try:
            return controller.answer(self.state, self._engine, proposal)
        except Exception:
            print(f"[IA] Erreur dans la réponse du royaume {proposal.receiver}, offre refusée")
            traceback.print_exc()
            return "Personne ne répond"

    def answer(self, proposal: Proposal, accept: bool) -> Optional[str]:
        """Réponse d'un joueur humain à une offre reçue.

        Returns:
            Raison pour laquelle l'offre acceptée ne peut plus s'appliquer, ou None.
        """
        if proposal not in self._data.proposals:
            return "Cette offre n'est plus valable"
        self._data.proposals.remove(proposal)
        error = proposal_error(self.state, proposal, new=False) if accept else None
        if accept and error is None:
            self._apply(proposal)
            return None
        self._refuse(proposal, "Offre refusée par")
        return error

    def _refuse(self, proposal: Proposal, outcome: str) -> None:
        self._data.refusals[proposal.sender, proposal.receiver, topic(proposal)] = self.state.turn
        self.tell(proposal.sender, f"{outcome} {name_of(self.state, proposal.receiver)}", "info")

    def close_turn(self, kingdom_id: int) -> None:
        """Fin du tour d'un joueur : les offres restées sans réponse valent un refus."""
        for proposal in self.received(kingdom_id):
            self._data.proposals.remove(proposal)
            self._refuse(proposal, "Offre restée sans réponse de")

    def _apply(self, proposal: Proposal) -> None:
        """Exécute une offre acceptée, dont les conditions ont été vérifiées."""
        a, b, state = proposal.sender, proposal.receiver, self.state
        names = f"{name_of(state, a)} et {name_of(state, b)}"
        self._introduce(a, b)
        self._introduce(b, a)
        self._transfer_gold(a, b, proposal.gold)
        if proposal.kind == PEACE:
            self._set_status(a, b, Status.TRUCE, gc.TRUCE_TURNS)
            self._announce(PEACE, a, b, f"Paix entre {names}", "success")
        elif proposal.kind == ALLIANCE and is_city_state(state, b):
            self._protect(a, b)
        elif proposal.kind == ALLIANCE:
            self._set_status(a, b, Status.ALLIANCE, gc.ALLIANCE_MIN_TURNS)
            self._announce(ALLIANCE, a, b, f"Alliance entre {names}", "success")
        elif proposal.kind == TRADE:
            self._data.edit(a, b).trade = True
            for kingdom_id in (a, b):
                if not is_city_state(state, kingdom_id):
                    self._transfer_gold(kingdom_id, None, gc.TRADE_OPENING_GOLD)
            self._announce(TRADE, a, b, f"Accord commercial entre {names}", "success")
        elif proposal.kind == MAP:
            self._sell_map(proposal)
        elif proposal.kind == VISION:
            self._sell_vision(proposal)
        else:
            self._exchange(proposal)

    def _set_status(self, a: int, b: int, status: Status, truce: int) -> None:
        relation = self._data.edit(a, b)
        relation.status, relation.since = status, self.state.turn
        relation.truce_until = self.state.turn + truce

    def _transfer_gold(self, giver: Optional[int], receiver: Optional[int], amount: int) -> None:
        if amount and giver is not None:
            self.state.player_resources[giver]["gold"] -= amount
        if amount and receiver is not None:
            self.state.player_resources[receiver]["gold"] += amount

    def _exchange(self, proposal: Proposal) -> None:
        a, b, state, resource = proposal.sender, proposal.receiver, self.state, proposal.resource
        seller, buyer = (a, b) if proposal.selling else (b, a)
        _seller_network(state, seller, resource).pay({resource: gc.EXCHANGE_LOT})
        _buyer_network(state, buyer, resource).deposit(resource, gc.EXCHANGE_LOT)
        self._transfer_gold(buyer, seller, exchange_price(state, proposal))
        self._data.bought[buyer, resource] = state.turn
        self._data.sold[seller, resource] = state.turn
        self._data.edit(a, b).last_exchange = state.turn
        if self.on_event is not None:
            self.on_event(EXCHANGE, a, b)
        self.tell(a, f"Échange accepté par {name_of(state, b)}", "success")

    def _sell_map(self, proposal: Proposal) -> None:
        a, b, state = proposal.sender, proposal.receiver, self.state
        gained = intel.new_tiles(state, a, b)
        self._transfer_gold(a, b, intel_price(state, proposal))
        self._engine.reveal(a, gained)
        self.tell(a, f"Carte de {name_of(state, b)} : {gained.bit_count()} tuiles nouvelles", "success")
        self.tell(b, f"{name_of(state, a)} a votre carte", "info")
        if self.on_event is not None:
            self.on_event(MAP, a, b)

    def _sell_vision(self, proposal: Proposal) -> None:
        a, b, state = proposal.sender, proposal.receiver, self.state
        self._transfer_gold(a, b, intel_price(state, proposal))
        self._data.vision[a, b] = state.turn + gc.VISION_TURNS
        self._refresh_view()
        self.tell(a, f"Vous voyez ce que voit {name_of(state, b)} pendant {gc.VISION_TURNS} tours", "success")
        self.tell(b, f"{name_of(state, a)} voit ce que vous voyez pendant {gc.VISION_TURNS} tours", "info")
        if self.on_event is not None:
            self.on_event(VISION, a, b)

    def _refresh_view(self) -> None:
        """La vision achetée a changé : le joueur courant ne voit plus la même chose."""
        state = self.state
        if state.current_player in state.human_ids:
            state.update_fow()
            self.look(state.current_player, state.visibility)

    def _end_visions(self) -> None:
        """Oublie les visions qui s'achèvent avec ce tour, ou dont un des deux a disparu."""
        state = self.state
        for (a, b), until in list(self._data.vision.items()):
            if until <= state.turn + 1 or not (in_play(state, a) and in_play(state, b)):
                del self._data.vision[a, b]
                self.tell(a, f"Fin de la vision de {name_of(state, b)}", "info")

    # ---------- Cités-états ----------

    def give(self, a: int, city_state: int) -> bool:
        """Offre de l'or à une cité-état contre de l'influence, réduite si l'on se méfie du royaume."""
        if gift_error(self.state, a, city_state) is not None:
            return False
        self._transfer_gold(a, city_state, gc.GIFT_GOLD)
        gain = gc.GIFT_INFLUENCE // 2 if is_distrusted(self.state, a) else gc.GIFT_INFLUENCE
        self._add_influence(a, city_state, gain)
        self._data.gifts[a, city_state] = self.state.turn
        if self.on_event is not None:
            self.on_event("gift", a, city_state)
        return True

    def _protect(self, a: int, city_state: int) -> None:
        """Fait d'un royaume le protecteur d'une cité-état, à la place du précédent."""
        state, former = self.state, protector_of(self.state, city_state)
        if former is not None:
            self._set_status(former, city_state, Status.NEUTRAL, 0)
            self.tell(former, f"{name_of(state, city_state)} se choisit un autre protecteur", "danger")
        self._set_status(a, city_state, Status.PROTECTOR, 0)
        self._announce(
            "protect", a, city_state,
            f"Protecteur de {name_of(state, city_state)} : {name_of(state, a)}", "success",
        )

    def on_kill(self, killer: int, victim) -> None:
        """Récompense qui abat une unité en guerre contre une cité-état, près de celle-ci."""
        state = self.state
        if is_city_state(state, killer):
            return
        near = None
        for city in state.cities:
            if not is_city_state(state, city.owner) or are_hostile(state, killer, city.owner):
                continue
            if not are_hostile(state, city.owner, victim.owner):
                continue
            if near is None:
                near = {victim.tile_id} | Movement.get_tiles_in_range(
                    state.map, victim.tile_id, gc.RESCUE_RADIUS
                )
            if city.center_tile_id in near:
                self._add_influence(killer, city.owner, gc.RESCUE_INFLUENCE)
                self.tell(
                    killer, f"{name_of(state, city.owner)} vous est reconnaissante (+{gc.RESCUE_INFLUENCE} "
                    "influence)", "success",
                )

    def on_capture(self, old_owner: int, new_owner: int) -> None:
        """Conséquences de la prise d'une ville : celle d'une cité-état indigne tout le monde."""
        state = self.state
        if is_city_state(state, old_owner):
            self._damage_reputation(new_owner, gc.REPUTATION_CITY_STATE)
            self._offend_city_states(new_owner, old_owner)
            self._announce(
                "conquest", new_owner, old_owner,
                f"Chute de {name_of(state, old_owner)}, prise par {name_of(state, new_owner)}", "danger",
            )

    # ---------- Fin de round ----------

    def update(self) -> None:
        """Passe un tour : réputation, influence, protections, puis revenus de la diplomatie."""
        state, data = self.state, self._data
        data.proposals = [p for p in data.proposals if contact_error(state, p.sender, p.receiver) is None]
        for kingdom_id, value in data.reputation.items():
            data.reputation[kingdom_id] = min(0, value + 1)
        for (kingdom_id, city_state), value in data.influence.items():
            if value > 0:
                change = 1 if data.relation(kingdom_id, city_state).trade else -1
            else:
                change = min(1, -value)
            data.influence[kingdom_id, city_state] = min(gc.INFLUENCE_MAX, value + change)
        self._end_truces()
        self._end_visions()
        for kingdom in state.kingdoms:
            if kingdom.is_city_state:
                self._check_protection(kingdom.kingdom_id)
            else:
                self._transfer_gold(None, kingdom.kingdom_id, income(state, kingdom.kingdom_id))

    def _end_truces(self) -> None:
        """Les trêves qui s'achèvent avec ce tour laissent les royaumes neutres."""
        for (a, b), relation in self._data.relations.items():
            if relation.status is Status.TRUCE and self.state.turn + 1 >= relation.truce_until:
                relation.status = Status.NEUTRAL
                if in_play(self.state, a) and in_play(self.state, b):
                    self._announce(
                        "truce_end", a, b,
                        f"Fin de la trêve entre {name_of(self.state, a)} et {name_of(self.state, b)}",
                    )

    def _check_protection(self, city_state: int) -> None:
        """Une cité-état négligée quitte son protecteur."""
        protector = protector_of(self.state, city_state)
        if protector is not None and influence(self.state, protector, city_state) < gc.INFLUENCE_KEEP:
            self._set_status(protector, city_state, Status.NEUTRAL, 0)
            self._announce(
                "protect_end", protector, city_state,
                f"{name_of(self.state, city_state)} n'est plus sous la protection de "
                f"{name_of(self.state, protector)}", "danger",
            )
