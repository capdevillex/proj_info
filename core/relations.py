"""
Relations entre royaumes : qui est en guerre avec qui, et ce que chacun sait des autres.

Ce module ne contient que les données, gardées dans GameState.diplomacy, et les questions que
posent les autres systèmes. La principale est are_hostile() : combat, déplacement, capture et
IA s'en servent tous. Les règles pour changer une relation sont dans core/systems/diplomacy.py.

Deux royaumes sans relation enregistrée sont en guerre. C'est l'état de départ des grands
royaumes et celui des parties sauvegardées avant la diplomatie ; seules les cités-états d'une
nouvelle partie commencent en paix avec tous.
"""

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Dict, FrozenSet, List, Optional, Set, Tuple


class Status(Enum):
    """Relation de deux royaumes ; la valeur est le libellé affiché."""

    WAR = "Guerre"
    PEACE = "Paix"
    ALLIANCE = "Alliance"


@dataclass
class Relation:
    """Relation, toujours réciproque, entre deux royaumes."""

    status: Status = Status.WAR
    since: int = -1  # tour du dernier changement, -1 avant le début de la partie
    truce_until: int = 0  # tour avant lequel aucun des deux ne peut durcir la relation
    trade: bool = False  # accord commercial en cours
    last_exchange: int = -1  # tour du dernier échange de matériaux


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

    def relation(self, a: int, b: int) -> Relation:
        """Relation de deux royaumes, à ne modifier que par edit()."""
        return self.relations.get(_pair(a, b)) or Relation()

    def edit(self, a: int, b: int) -> Relation:
        """Relation enregistrée, que l'appelant peut modifier."""
        return self.relations.setdefault(_pair(a, b), Relation())

    def knows(self, a: int, b: int) -> bool:
        """Le royaume a a rencontré b, qui ne le sait pas forcément."""
        return b in self.met.get(a, ())

    # ---------- Sauvegarde ----------

    def serialize(self) -> dict:
        """Forme compatible avec le JSON."""
        return {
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
        }

    @classmethod
    def deserialize(cls, data: Optional[dict]) -> "DiplomacyState":
        """Relit une sauvegarde ; sans données, tous les royaumes sont en guerre."""
        if not data:
            return cls()
        return cls(
            relations={
                (a, b): Relation(**{**r, "status": Status[r["status"]]})
                for a, b, r in data["relations"]
            },
            met={kid: set(others) for kid, others in data["met"]},
            reputation=dict(data["reputation"]),
            influence={(a, b): value for a, b, value in data["influence"]},
            gifts={(a, b): turn for a, b, turn in data["gifts"]},
            proposals=[Proposal(**proposal) for proposal in data["proposals"]],
            refusals={(a, b, topic): turn for a, b, topic, turn in data["refusals"]},
            news={kid: [tuple(entry) for entry in news] for kid, news in data["news"]},
        )


# ---------- Questions des autres systèmes ----------


def status_of(state, a: int, b: int) -> Status:
    """Relation de deux royaumes ; guerre pour un état de test sans diplomatie."""
    diplomacy = getattr(state, "diplomacy", None)
    return Status.WAR if diplomacy is None else diplomacy.relation(a, b).status


def are_hostile(state, a: int, b: int) -> bool:
    """Indique si deux royaumes sont en guerre : la seule définition d'un ennemi dans le jeu."""
    return a != b and status_of(state, a, b) is Status.WAR


def are_allied(state, a: int, b: int) -> bool:
    """Indique si deux royaumes sont alliés, ou une cité-état et son protecteur."""
    return a != b and status_of(state, a, b) is Status.ALLIANCE


def friends_of(state, kingdom_id: int) -> FrozenSet[int]:
    """Royaumes en paix ou alliés avec celui-ci, pour les calculs qui ne reçoivent que la carte."""
    diplomacy = getattr(state, "diplomacy", None)
    if diplomacy is None:
        return frozenset()
    return frozenset(
        b if a == kingdom_id else a
        for (a, b), relation in diplomacy.relations.items()
        if kingdom_id in (a, b) and relation.status is not Status.WAR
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
    if not getattr(getattr(state, "diplomacy", None), "relations", None):
        return set()
    return {
        city.center_tile_id for city in state.cities
        if city.owner != kingdom_id and not can_capture(state, kingdom_id, city.owner)
    }
