"""
Relations entre royaumes : qui est en guerre avec qui, et ce que chacun sait des autres.

Ce module ne contient que les données, gardées dans GameState.diplomacy, et les questions que
posent les autres systèmes. La principale est are_hostile() : combat, déplacement, capture et
IA s'en servent tous. Les règles pour changer une relation sont dans core/systems/diplomacy.py.

Une paire de royaumes est dans un des cinq états de Status. Voici les seuls passages permis
(en ligne l'état de départ, en colonne l'état d'arrivée) :

    de \\ vers   Neutre              Guerre           Trêve              Alliance        Protecteur
    Neutre      -                   déclaration      -                  offre acceptée  protection
    Guerre      -                   -                paix conclue       -               -
    Trêve       son échéance        -                -                  offre acceptée  protection
    Alliance    -                   -                rupture            -               -
    Protecteur  influence perdue,   -                départ du          -               -
                autre protecteur                     protecteur

Une alliance, une protection ou une trêve ne passe donc jamais directement à la guerre : il faut
la rompre puis attendre la fin de la trêve. L'état Protecteur ne concerne qu'un grand royaume
et une cité-état : le premier est le protecteur, la seconde sa protégée.

Toutes les paires d'une nouvelle partie commencent neutres. Une partie sauvegardée avant l'état
neutre garde la guerre pour les paires sans relation enregistrée (DiplomacyState.default).
"""

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, List, Optional, Set, Tuple


class Status(Enum):
    """Relation de deux royaumes ; la valeur est le libellé affiché."""

    NEUTRAL = "Neutre"
    WAR = "Guerre"
    TRUCE = "Trêve"
    ALLIANCE = "Alliance"
    PROTECTOR = "Protecteur"


ALLIED = (Status.ALLIANCE, Status.PROTECTOR)  # qui se défendent et se ravitaillent


@dataclass
class Relation:
    """Relation, toujours réciproque, entre deux royaumes."""

    status: Status = Status.NEUTRAL
    since: int = -1  # tour du dernier changement, -1 avant le début de la partie
    truce_until: int = 0  # fin de la trêve, ou de l'engagement d'une alliance
    trade: bool = False  # accord commercial en cours
    last_exchange: int = -1  # tour du dernier échange de matériaux

    def at(self, turn: int) -> Status:
        """État à un tour donné : une trêve échue laisse les deux royaumes neutres."""
        if self.status is Status.TRUCE and turn >= self.truce_until:
            return Status.NEUTRAL
        return self.status


@dataclass
class Proposal:
    """Offre d'un royaume à un autre, sans effet tant qu'elle n'est pas acceptée."""

    kind: str  # voir core/systems/diplomacy.py
    sender: int
    receiver: int
    turn: int = 0
    gold: int = 0  # or que donne l'expéditeur
    resource: str = ""  # échange : matériau concerné
    selling: bool = False  # échange : l'expéditeur donne le matériau et reçoit l'or
    price: int = 0  # échange, carte, vision : or demandé, fixé à l'envoi


def _pair(a: int, b: int) -> Tuple[int, int]:
    return (a, b) if a < b else (b, a)


@dataclass
class DiplomacyState:
    """Toute la diplomatie d'une partie."""

    relations: Dict[Tuple[int, int], Relation] = field(default_factory=dict)
    met: Dict[int, Set[int]] = field(default_factory=dict)  # royaume -> ceux qu'il connaît
    reputation: Dict[int, int] = field(default_factory=dict)  # 0 : parole respectée, négatif sinon
    influence: Dict[Tuple[int, int], int] = field(default_factory=dict)  # (royaume, cité-état)
    gifts: Dict[Tuple[int, int], int] = field(default_factory=dict)  # tour du dernier don
    proposals: List[Proposal] = field(default_factory=list)  # en attente de la réponse d'un humain
    # (expéditeur, destinataire, sujet) -> tour du dernier refus
    refusals: Dict[Tuple[int, int, str], int] = field(default_factory=dict)
    # Nouvelles qui attendent le tour de chaque joueur humain : (texte, niveau)
    news: Dict[int, List[Tuple[str, str]]] = field(default_factory=dict)
    default: Status = Status.NEUTRAL  # état des paires sans relation enregistrée
    # (royaume, matériau) -> tour du dernier achat ou de la dernière vente
    bought: Dict[Tuple[int, str], int] = field(default_factory=dict)
    sold: Dict[Tuple[int, str], int] = field(default_factory=dict)
    # (acheteur, vendeur) -> tour où s'arrête la vision achetée
    vision: Dict[Tuple[int, int], int] = field(default_factory=dict)

    def relation(self, a: int, b: int) -> Relation:
        """Relation de deux royaumes, à ne modifier que par edit()."""
        return self.relations.get(_pair(a, b)) or Relation(self.default)

    def edit(self, a: int, b: int) -> Relation:
        """Relation enregistrée, que l'appelant peut modifier."""
        return self.relations.setdefault(_pair(a, b), Relation(self.default))

    def sellers(self, buyer: int, turn: int) -> List[int]:
        """Royaumes dont l'acheteur voit en ce moment tout ce qu'ils voient."""
        return [b for (a, b), until in self.vision.items() if a == buyer and until > turn]

    def knows(self, a: int, b: int) -> bool:
        """Le royaume a a rencontré b, qui ne le sait pas forcément."""
        return b in self.met.get(a, ())

    # ---------- Sauvegarde ----------

    def serialize(self) -> dict:
        """Forme compatible avec le JSON."""
        return {
            "default": self.default.name,
            "relations": [
                [*pair, {**asdict(r), "status": r.status.name}] for pair, r in self.relations.items()
            ],
            "met": [[kid, sorted(others)] for kid, others in self.met.items()],
            "reputation": [list(item) for item in self.reputation.items()],
            "influence": [[*key, value] for key, value in self.influence.items()],
            "gifts": [[*key, turn] for key, turn in self.gifts.items()],
            "proposals": [asdict(proposal) for proposal in self.proposals],
            "refusals": [[*key, turn] for key, turn in self.refusals.items()],
            "news": [[kid, [list(entry) for entry in news]] for kid, news in self.news.items()],
            "bought": [[*key, turn] for key, turn in self.bought.items()],
            "sold": [[*key, turn] for key, turn in self.sold.items()],
            "vision": [[*key, turn] for key, turn in self.vision.items()],
        }

    @classmethod
    def deserialize(cls, data: Optional[dict]) -> "DiplomacyState":
        """Relit une sauvegarde. Sans données, ou d'avant l'état neutre, les paires sans
        relation enregistrée restent en guerre ; l'ancienne paix devient une trêve."""
        if not data:
            return cls(default=Status.WAR)
        old_names = {"PEACE": "TRUCE"}
        return cls(
            default=Status[data.get("default", "WAR")],
            relations={
                (a, b): Relation(**{**r, "status": Status[old_names.get(r["status"], r["status"])]})
                for a, b, r in data["relations"]
            },
            met={kid: set(others) for kid, others in data["met"]},
            reputation=dict(data["reputation"]),
            influence={(a, b): value for a, b, value in data["influence"]},
            gifts={(a, b): turn for a, b, turn in data["gifts"]},
            proposals=[Proposal(**proposal) for proposal in data["proposals"]],
            refusals={(a, b, topic): turn for a, b, topic, turn in data["refusals"]},
            news={kid: [tuple(entry) for entry in news] for kid, news in data["news"]},
            bought={(kid, res): turn for kid, res, turn in data.get("bought", ())},
            sold={(kid, res): turn for kid, res, turn in data.get("sold", ())},
            vision={(a, b): turn for a, b, turn in data.get("vision", ())},
        )


    def upgrade(self, turn: int, city_states: Set[int]) -> None:
        """Met au goût du jour les relations d'une ancienne partie : une paix dont la trêve est
        finie devient neutre, et l'alliance avec une cité-état une protection."""
        for pair, relation in self.relations.items():
            relation.status = relation.at(turn)
            if relation.status is Status.ALLIANCE and city_states.intersection(pair):
                relation.status = Status.PROTECTOR


# ---------- Questions des autres systèmes ----------


def status_of(state, a: int, b: int) -> Status:
    """État de deux royaumes ce tour-ci ; guerre pour un état de test sans diplomatie."""
    diplomacy = getattr(state, "diplomacy", None)
    return Status.WAR if diplomacy is None else diplomacy.relation(a, b).at(state.turn)


def are_hostile(state, a: int, b: int) -> bool:
    """Indique si deux royaumes sont en guerre : la seule définition d'un ennemi dans le jeu."""
    return a != b and status_of(state, a, b) is Status.WAR


def are_allied(state, a: int, b: int) -> bool:
    """Indique si deux royaumes sont alliés, ou une cité-état et son protecteur."""
    return a != b and status_of(state, a, b) in ALLIED


def partners_of(state, kingdom_id: int) -> FrozenSet[int]:
    """Alliés d'un royaume, cités-états qu'il protège et partenaires commerciaux."""
    diplomacy = getattr(state, "diplomacy", None)
    if diplomacy is None:
        return frozenset()
    return frozenset(
        k.kingdom_id for k in state.kingdoms
        if are_allied(state, kingdom_id, k.kingdom_id)
        or k.kingdom_id != kingdom_id and diplomacy.relation(kingdom_id, k.kingdom_id).trade
    )


def friends_of(state, kingdom_id: int) -> FrozenSet[int]:
    """Royaumes qui ne sont pas en guerre avec celui-ci, pour les calculs qui ne reçoivent que
    la carte."""
    if getattr(state, "diplomacy", None) is None:
        return frozenset()
    return frozenset(
        k.kingdom_id for k in state.kingdoms
        if k.kingdom_id != kingdom_id and not are_hostile(state, kingdom_id, k.kingdom_id)
    )


def can_capture(state, kingdom_id: int, owner: int) -> bool:
    """Indique si un royaume peut entrer dans les villes d'un autre et les prendre.

    Il faut être en guerre, et que la guerre n'ait pas été déclarée ce tour-ci : la victime
    d'une attaque surprise a toujours un tour pour garnir ses villes.
    """
    if not are_hostile(state, kingdom_id, owner):
        return False
    diplomacy = getattr(state, "diplomacy", None)
    return diplomacy is None or diplomacy.relation(kingdom_id, owner).since < state.turn


def closed_centers(state, kingdom_id: int) -> Set[int]:
    """Centres des villes étrangères où les unités d'un royaume n'ont pas le droit de s'arrêter."""
    diplomacy = getattr(state, "diplomacy", None)
    if diplomacy is None or (diplomacy.default is Status.WAR and not diplomacy.relations):
        return set()
    return {
        city.center_tile_id for city in state.cities
        if city.owner != kingdom_id and not can_capture(state, kingdom_id, city.owner)
    }
