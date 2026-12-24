"""
Diplomatie des IA : un conseiller qui répond aux offres et prend des initiatives.

Il ne raisonne que sur ce que son royaume a vu : les armées aperçues ces derniers tours et les
villes connues. Toutes les IA partagent les mêmes réponses ; leur niveau décide des initiatives
qu'elles prennent, et leur bellicisme (de 0 à 1) du goût qu'elles ont pour la guerre.

Tous commencent neutres : la guerre se déclare, contre une proie que le rapport de force et le
voisinage désignent, ou contre un rival près de gagner.

Un royaume qui veut conquérir se fixe une proie et cherche la paix avec les autres : mieux vaut
gagner une guerre que d'en mener trois. Il n'attaque ensuite de nouveau qu'après la trêve, et
seulement avec l'avantage, ce qui évite d'alterner guerre et paix sans raison.
"""

import math
from typing import Dict, List, Optional, Tuple

from config import GameConfig as gc
from core.ai.formation import headcount
from core.ai.tactics import power
from core.history import CAPTURE
from core.relations import Proposal, Status, are_allied, are_hostile
from core.systems import diplomacy as rules
from core.systems import intel, market
from core.systems.diplomacy import ALLIANCE, EXCHANGE, MAP, PEACE, TRADE, VISION
from core.treasury import MATERIALS
from world.unit import Soldier

UNIT_POWER = Soldier.BASE_ATTACK + Soldier.BASE_DEFENSE
SIGHTING_TURNS = 15  # durée pendant laquelle une unité perdue de vue compte encore
CITY_POWER = 1.5 * UNIT_POWER  # troupes supposées derrière chaque ville connue
MAX_LOG_RATIO = 1.5  # au-delà, un rapport de force ne pèse pas davantage

# Conquête
FOCUS_BELLIGERENCE = 0.4  # en dessous, un royaume ne cherche une proie que s'il écrase tout
CRUSHING_RATIO = 2.5
FOCUS_LOYALTY = 0.7  # évite de changer de proie pour un léger avantage
MIN_WAR_ARMY = 5
WAR_WILL = -0.3  # envie de paix en dessous de laquelle on déclare la guerre
URGENCY = 0.3  # un rival près de gagner passe devant des proies plus faciles
DESPERATE_RATIO = 0.7  # rapport de force qui suffit pour l'arrêter
CITY_STATE_DISTANCE = 14  # trajet au-delà duquel une cité-état n'est pas une proie
CITY_STATE_RATIO = 1.5
CITY_STATE_WAR_TURNS = 15  # siège sans succès après lequel on accepte la paix
STALEMATE_WEARINESS = 0.6  # envie de paix que donne une guerre enlisée

# Dépenses
GOLD_RESERVE = 60  # or gardé quand on fait un don ou qu'on ouvre un accord
SCARCE_STOCK = 5
SURPLUS_FILL = 0.95  # réserves presque pleines : le reste serait perdu
HUMAN_PATIENCE = 20  # tours entre deux offres de même nature à un joueur humain

# Cartes et vision
INTEL_RESERVE = 100  # or qu'on garde après un achat
INTEL_INTERVAL = 15  # tours entre deux achats de même nature
THREATENING_RATIO = 0.6  # face à une armée bien plus forte, on ne montre pas ce qu'on voit
MAP_ENOUGH = 0.4  # part du monde connue au-delà de laquelle on n'achète plus de carte
MAP_WORTH = 150  # tuiles nouvelles qu'elle doit apporter
MAP_CEILING = 40
VISION_CEILING = 40
VISION_REACH = 60  # cellules entre la ville du tiers et le front

# Initiatives de chaque niveau d'IA
BASIC = frozenset({PEACE, "raid"})
ADVANCED = BASIC | {"war", TRADE, "intel"}
FULL = ADVANCED | {ALLIANCE, EXCHANGE, "city_states"}


class Diplomat:
    """Conseiller diplomatique d'un royaume."""

    def __init__(self, kingdom_id: int, belligerence: float, initiatives=FULL):
        self.kingdom_id = kingdom_id
        self.belligerence = belligerence
        self.initiatives = initiatives
        self.focus: Optional[int] = None  # grand royaume à conquérir
        self.cities: Dict[int, int] = {}  # villes étrangères connues : centre -> propriétaire
        self.distances: Dict[int, float] = {}  # trajet jusqu'aux tuiles connues
        self._sightings: Dict[int, Tuple[int, int, float]] = {}  # unité -> tour, royaume, puissance
        self._offers: Dict[Tuple[int, str], int] = {}  # dernière offre à un humain, par sujet
        self._bought_map = self._bought_vision = -INTEL_INTERVAL  # dernier achat

    # ---------- Ce que le royaume sait ----------

    def observe(self, state, engine, foreigners, cities: Dict[int, int], distances) -> None:
        """À appeler au début du tour, avec les unités étrangères visibles et les villes connues."""
        self.state, self.engine, self.cities, self.distances = state, engine, cities, distances
        self._sightings = {
            uid: seen for uid, seen in self._sightings.items() if state.turn - seen[0] <= SIGHTING_TURNS
        }
        for unit in foreigners:
            if unit.BASE_ATTACK > 0:
                self._sightings[unit.id] = (state.turn, unit.owner, power(unit))

    def ratio(self, state, other: int) -> float:
        """Rapport entre l'armée du royaume et celle qu'il prête à un autre ; 1 sans information."""
        seen = sum(strength for _, owner, strength in self._sightings.values() if owner == other)
        supposed = CITY_POWER * sum(owner == other for owner in self.cities.values())
        if not seen and not supposed:
            return 1.0
        mine = sum(power(u) for u in state.units if u.owner == self.kingdom_id and u.BASE_ATTACK > 0)
        return (mine + UNIT_POWER) / (max(seen, supposed) + UNIT_POWER)

    def distance(self, other: int) -> float:
        """Trajet jusqu'à la plus proche ville connue d'un royaume, infini si l'on n'y va pas."""
        return min(
            (self.distances.get(center, math.inf) for center, owner in self.cities.items() if owner == other),
            default=math.inf,
        )

    def _rivals(self, state) -> List[int]:
        """Grands royaumes rencontrés et encore en jeu."""
        return [k for k in rules.known_kingdoms(state, self.kingdom_id) if not rules.is_city_state(state, k)]

    def _wars(self, state) -> List[int]:
        return [k for k in self._rivals(state) if are_hostile(state, self.kingdom_id, k)]

    # ---------- Réponses ----------

    def answer(self, state, proposal: Proposal) -> Optional[str]:
        """Raison du refus d'une offre, None pour l'accepter."""
        sender = proposal.sender
        if proposal.kind == PEACE:
            will, reason = self.peace_will(state, sender, proposal.gold)
            return None if will > 0 else reason
        if proposal.kind == EXCHANGE:
            return exchange_refusal(state, self.kingdom_id, proposal)
        if rules.is_distrusted(state, sender):
            return "Vous avez trahi trop de monde pour qu'on vous croie"
        if proposal.kind in (MAP, VISION):
            return self._intel_refusal(state, sender, proposal.kind)
        if sender == self.focus:
            return "Nos intérêts s'opposent : nous convoitons vos terres"
        return self._alliance_refusal(state, sender) if proposal.kind == ALLIANCE else None

    def peace_will(self, state, other: int, gold: int = 0) -> Tuple[float, str]:
        """Envie de faire la paix (positive : accepte) et principale raison de refuser."""
        ratio = self.ratio(state, other)
        if rules.near_victory(state, other):
            return -1.0, "Nous ne vous laisserons pas l'emporter"
        if rules.is_city_state(state, other):
            lasted = state.turn - state.diplomacy.relation(self.kingdom_id, other).since
            tired = lasted >= CITY_STATE_WAR_TURNS or ratio < 1
            return (1.0 if tired else -1.0), "Votre ville sera bientôt à nous"
        fronts = sum(k != other and not self._stalled(state, k) for k in self._wars(state))
        strength = max(-MAX_LOG_RATIO, min(MAX_LOG_RATIO, math.log2(ratio)))
        reasons = [
            (0.5 - self.belligerence, "Notre peuple vit pour la guerre : offrez de l'or"),
            (-0.5 * strength, "Notre armée surpasse la vôtre : offrez de l'or ou renforcez-vous"),
            (-0.5 if other == self.focus else 0.0, "Nous convoitons vos villes"),
            (0.3 if math.isinf(self.distance(other)) else 0.0, ""),
            (0.35 * fronts, ""),
            (STALEMATE_WEARINESS if self._stalled(state, other) else 0.0, ""),
            (gold / 100, ""),
        ]
        return sum(value for value, _ in reasons), min(reasons)[1]

    def _stalled(self, state, other: int) -> bool:
        """La guerre contre ce royaume n'a plus pris ni perdu de ville depuis longtemps."""
        relation = state.diplomacy.relation(self.kingdom_id, other)
        if (not gc.AI_STALEMATE_TURNS or "war" not in self.initiatives
                or relation.status is not Status.WAR or rules.is_city_state(state, other)):
            return False
        sides = {self.kingdom_id, other}
        last = max(
            (m.turn for m in state.history.moments
             if m.kind == CAPTURE and {m.actor, m.other} == sides),
            default=relation.since,
        )
        return state.turn - max(last, relation.since) >= gc.AI_STALEMATE_TURNS

    def _intel_refusal(self, state, other: int, kind: str) -> Optional[str]:
        if rules.near_victory(state, other):
            return "Nous ne vous aiderons pas à l'emporter"
        if other == self.focus:
            return "Nos cartes ne sont pas pour ceux dont nous voulons les terres"
        if kind == VISION and not are_allied(state, self.kingdom_id, other):
            if self.ratio(state, other) < THREATENING_RATIO:
                return "Vous êtes trop menaçant pour qu'on vous ouvre les yeux"
        return None

    def _alliance_refusal(self, state, other: int) -> Optional[str]:
        me = self.kingdom_id
        if any(k != other for k in rules.defenders_of(state, me)):
            return "Nous avons déjà un allié"
        if not any(are_hostile(state, other, k) for k in self._wars(state)):
            return "Nous n'avons aucun ennemi commun"
        if self.ratio(state, other) > CRUSHING_RATIO:
            return "Vous êtes trop faible pour nous aider"
        return None

    # ---------- Initiatives ----------

    def plan(self) -> None:
        """Actions diplomatiques du tour."""
        self._choose_focus()
        for other in self._wars(self.state):
            self._seek_peace(other)
        if "war" in self.initiatives:
            self._attack_focus()
        for city_state in rules.known_kingdoms(self.state, self.kingdom_id):
            if rules.is_city_state(self.state, city_state):
                self._treat_city_state(city_state)
        for other in self._rivals(self.state):
            self._cooperate(other)
        if "intel" in self.initiatives:
            self._buy_map()
            self._buy_vision()
        if EXCHANGE in self.initiatives:
            self._buy_materials()
            self._sell_surplus()

    def _choose_focus(self) -> None:
        """Retient la proie la plus proche et la plus faible, s'il en faut une."""
        options = []
        for other in self._rivals(self.state):
            distance, ratio = self.distance(other), self.ratio(self.state, other)
            if math.isinf(distance) or self._stalled(self.state, other):
                continue
            winning = rules.near_victory(self.state, other) is not None
            if not winning and self.belligerence < FOCUS_BELLIGERENCE and ratio < CRUSHING_RATIO:
                continue
            score = distance / 10 + 1 / ratio
            score *= URGENCY if winning else 1
            options.append((score * (FOCUS_LOYALTY if other == self.focus else 1), other))
        self.focus = min(options)[1] if options else None

    def _offer(self, kind: str, other: int, **details) -> bool:
        """Envoie une offre si elle est possible, sans harceler les joueurs humains."""
        state, proposal = self.state, Proposal(kind, self.kingdom_id, other, **details)
        if rules.proposal_error(state, proposal) is not None:
            return False
        if other in state.human_ids:
            key = other, _subject(kind)
            if state.turn < self._offers.get(key, -HUMAN_PATIENCE) + HUMAN_PATIENCE:
                return False
            self._offers[key] = state.turn
        return bool(self.engine.diplomacy.propose(proposal).accepted)

    def _seek_peace(self, other: int) -> None:
        if self.peace_will(self.state, other)[0] <= 0:
            return
        losing = self.ratio(self.state, other) < 0.6
        rich = self._gold() >= gc.PEACE_GOLD + GOLD_RESERVE
        self._offer(PEACE, other, gold=gc.PEACE_GOLD if losing and rich else 0)

    def _attack_focus(self) -> None:
        """Ouvre une guerre de conquête : une à la fois, sauf proie très facile."""
        state, prey = self.state, self.focus
        if self._army() < MIN_WAR_ARMY:
            return
        wars = self._wars(state)
        # Une guerre enlisée ne retient plus l'armée
        if any(not self._stalled(state, k) for k in wars):
            if (prey := self._easy_prey(wars)) is not None:
                self._declare(prey)
            return
        if prey is None or prey in wars:
            return
        if rules.near_victory(state, prey):
            # Mieux vaut une guerre incertaine que de le laisser gagner
            if self.ratio(state, prey) >= DESPERATE_RATIO:
                self._declare(prey)
        elif self.ratio(state, prey) > 1 and self.peace_will(state, prey)[0] <= WAR_WILL:
            self._declare(prey)

    def _easy_prey(self, wars: List[int]) -> Optional[int]:
        """Voisin si faible qu'un second front vaut la peine, pour un royaume qui aime la guerre."""
        state = self.state
        if (not gc.AI_OPPORTUNITY_RATIO or len(wars) > 1 or state.turn < gc.AI_OPPORTUNITY_TURN
                or self.belligerence < FOCUS_BELLIGERENCE):
            return None
        preys = [
            (self.distance(k), k) for k in self._rivals(state)
            if k not in wars and self.distance(k) <= gc.AI_OPPORTUNITY_REACH
            and self.ratio(state, k) >= gc.AI_OPPORTUNITY_RATIO
            and rules.war_error(state, self.kingdom_id, k) is None
        ]
        return min(preys)[1] if preys else None

    def _declare(self, prey: int) -> None:
        state, me = self.state, self.kingdom_id
        # Un dernier rival allié empêcherait toute Domination
        if state.diplomacy.relation(me, prey).status is Status.ALLIANCE:
            if self._rivals(state) == [prey]:
                self.engine.diplomacy.break_alliance(me, prey)
            return
        self.engine.diplomacy.declare_war(me, prey)

    def _treat_city_state(self, other: int) -> None:
        """Prend une cité-état, s'en fait une amie, ou la laisse tranquille."""
        state = self.state
        if are_hostile(state, self.kingdom_id, other):
            if self.peace_will(state, other)[0] > 0:
                self._offer(PEACE, other)
        elif self._covets(other):
            self.engine.diplomacy.declare_war(self.kingdom_id, other)
        elif "city_states" in self.initiatives:
            self._court(other)

    def _covets(self, city_state: int) -> bool:
        """La cité-état est une proie facile, et la seule du moment."""
        state, me = self.state, self.kingdom_id
        return (
            "raid" in self.initiatives
            and self.belligerence >= FOCUS_BELLIGERENCE
            and self._army() >= MIN_WAR_ARMY
            and self.distance(city_state) <= CITY_STATE_DISTANCE
            and self.ratio(state, city_state) >= CITY_STATE_RATIO
            and rules.protector_of(state, city_state) is None
            and not rules.is_distrusted(state, me)
            and not any(
                rules.is_city_state(state, k) and are_hostile(state, me, k)
                for k in rules.known_kingdoms(state, me)
            )
        )

    def _court(self, city_state: int) -> None:
        """Gagne l'influence qui ouvre le commerce, puis la protection."""
        state, me = self.state, self.kingdom_id
        if rules.is_distrusted(state, me):
            return
        self._offer(ALLIANCE, city_state)
        if self._gold() < gc.GIFT_GOLD + GOLD_RESERVE:
            return
        self._offer(TRADE, city_state)
        protector = rules.protector_of(state, city_state)
        if protector == me or (
            protector is not None
            and rules.influence(state, protector, city_state) + gc.INFLUENCE_TAKEOVER > gc.INFLUENCE_MAX
        ):
            return
        if rules.gift_error(state, me, city_state) is None:
            self.engine.diplomacy.give(me, city_state)
            self._offer(TRADE, city_state)

    def _cooperate(self, other: int) -> None:
        """Commerce et alliance avec un grand royaume en paix."""
        if other == self.focus or rules.is_distrusted(self.state, other):
            return
        if TRADE in self.initiatives and self._gold() >= gc.TRADE_OPENING_GOLD + GOLD_RESERVE:
            self._offer(TRADE, other)
        if ALLIANCE in self.initiatives and self._alliance_refusal(self.state, other) is None:
            self._offer(ALLIANCE, other)

    def _affordable(self, kind: str, other: int, ceiling: int) -> Optional[int]:
        """Prix d'une carte ou d'une vision qu'on peut se permettre d'acheter, sinon None."""
        state = self.state
        proposal = Proposal(kind, self.kingdom_id, other)
        if rules.proposal_error(state, proposal) is not None:
            return None
        price = rules.intel_price(state, proposal)
        return price if price <= ceiling and self._gold() >= price + INTEL_RESERVE else None

    def _buy_map(self) -> None:
        """Tant qu'il connaît mal le monde, achète de temps en temps la carte la plus instructive."""
        state, me = self.state, self.kingdom_id
        if state.turn - self._bought_map < INTEL_INTERVAL or rules.near_victory(state, me):
            return
        if intel.known_mask(state, me).bit_count() > MAP_ENOUGH * len(state.map.tiles):
            return
        offers = []
        for other in rules.known_kingdoms(state, me):
            price = self._affordable(MAP, other, MAP_CEILING)
            news = intel.new_tiles(state, me, other).bit_count()
            if price is not None and news >= MAP_WORTH:
                offers.append((price / news, other))
        for _, other in sorted(offers):
            if self._offer(MAP, other):
                self._bought_map = state.turn
                return

    def _buy_vision(self) -> None:
        """En guerre, achète à un tiers voisin de l'ennemi la vue de ce qui s'y passe."""
        state, me = self.state, self.kingdom_id
        wars = self._wars(state)
        if not wars or state.turn - self._bought_vision < INTEL_INTERVAL or rules.near_victory(state, me):
            return
        front = [c for c, owner in self.cities.items() if owner in wars]
        near = sorted(
            (min(_gap(state, center, other) for other in front), owner)
            for center, owner in self.cities.items() if owner not in wars and owner != me
        ) if front else []
        for gap, other in near:
            if gap > VISION_REACH:
                return
            if self._affordable(VISION, other, VISION_CEILING) is not None and self._offer(VISION, other):
                self._bought_vision = state.turn
                return

    def _buy_materials(self) -> None:
        """Achète au moins cher ce qui lui manque : un royaume affamé paie bien plus qu'un autre."""
        state, me = self.state, self.kingdom_id
        stock = state.player_resources[me]
        for resource in MATERIALS:
            hungry = resource == "food" and market.starving(state, me)
            if not hungry and (resource == "food" or stock[resource] >= SCARCE_STOCK):
                continue
            limit = market.quote(state, me, resource, sells=True)
            sellers = sorted(
                (rules.exchange_price(state, Proposal(EXCHANGE, me, k, resource=resource)), k)
                for k in rules.known_kingdoms(state, me)
            )
            for price, other in sellers:
                if price > limit or self._gold() < price + (0 if hungry else GOLD_RESERVE):
                    break
                if self._offer(EXCHANGE, other, resource=resource):
                    break

    def _sell_surplus(self) -> None:
        """Vend à un grand royaume ou à une cité-état ce qui déborderait de ses réserves."""
        state, me = self.state, self.kingdom_id
        stock = state.player_resources[me]
        for resource in MATERIALS:
            if stock[resource] < SURPLUS_FILL * stock.capacity(resource):
                continue
            buyers = sorted(
                (-rules.exchange_price(
                    state, Proposal(EXCHANGE, me, k, resource=resource, selling=True)), k)
                for k in rules.known_kingdoms(state, me)
            )
            for price, other in buyers:
                if -price < market.quote(state, me, resource, sells=False):
                    break
                if self._offer(EXCHANGE, other, resource=resource, selling=True):
                    break

    def _gold(self) -> float:
        return self.state.player_resources[self.kingdom_id]["gold"]

    def _army(self) -> int:
        return headcount(
            u for u in self.state.units if u.owner == self.kingdom_id and u.BASE_ATTACK > 0
        )


class CityStateDiplomat(Diplomat):
    """Conseiller d'une cité-état : ne veut que la paix, et des amis qui la paient."""

    def __init__(self, kingdom_id: int):
        super().__init__(kingdom_id, 0.0, frozenset({PEACE}))

    def answer(self, state, proposal: Proposal) -> Optional[str]:
        # L'influence exigée fait partie des règles : une offre permise est acceptée
        if proposal.kind == EXCHANGE:
            return exchange_refusal(state, self.kingdom_id, proposal)
        if proposal.kind in (MAP, VISION) and (
            rules.is_distrusted(state, proposal.sender)
            or rules.influence(state, proposal.sender, self.kingdom_id) < 0
        ):
            return "Nous ne montrons rien à qui nous a fait du tort"
        return None

    def plan(self) -> None:
        for other in rules.known_kingdoms(self.state, self.kingdom_id):
            self._offer(PEACE, other)


def _subject(kind: str) -> str:
    """Famille d'offres qui partagent la même patience envers un joueur humain."""
    return "intel" if kind in (MAP, VISION) else kind


def _gap(state, a: int, b: int) -> float:
    """Distance à vol d'oiseau, en cellules, entre deux tuiles."""
    (ax, ay), (bx, by) = state.map.tiles[a].cells[0], state.map.tiles[b].cells[0]
    return math.hypot(ax - bx, ay - by)


def exchange_refusal(state, kingdom_id: int, proposal: Proposal) -> Optional[str]:
    """Une IA ne vend pas ce qui lui manque, ni n'achète ce dont elle regorge."""
    seller = proposal.sender if proposal.selling else proposal.receiver
    price = rules.exchange_price(state, proposal)
    return market.refusal(state, kingdom_id, proposal.resource, seller == kingdom_id, price)
