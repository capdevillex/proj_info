"""
Journal de tour : ce que chaque joueur humain a appris, gardé après la disparition des annonces.

Chaque royaume humain a le sien, qu'il est seul à lire. Il est borné à JOURNAL_MAX_ENTRIES
entrées, les plus anciennes partant les premières. Les pertes (unités, habitants) y entrent
« à annoncer » : l'interface les lit une fois pour les regrouper dans ses messages (take_unseen).
Le reste vient des nouvelles déjà annoncées (diplomatie, villes, événements).
"""

from typing import Dict, List, NamedTuple, Optional

from config import GameConfig as gc

NEWS = "news"  # texte déjà rédigé
COMBAT, SUPPLY, FAMINE = "combat", "supply", "famine"  # pertes, décrites par `subject`


class Entry(NamedTuple):
    """Une ligne du journal."""

    turn: int
    kind: str
    level: str  # « info », « success » ou « danger »
    subject: str  # texte d'une nouvelle, type de l'unité perdue ou nom de la ville affamée
    tile_id: Optional[int] = None  # lieu, pour y centrer la carte
    seen: bool = True


class Journal:
    """Journaux des joueurs humains."""

    def __init__(self):
        self.entries: Dict[int, List[Entry]] = {}

    def __eq__(self, other) -> bool:
        return isinstance(other, Journal) and self.entries == other.entries

    def of(self, kingdom_id: int) -> List[Entry]:
        """Entrées d'un royaume, de la plus ancienne à la plus récente."""
        return self.entries.get(kingdom_id, [])

    def add(self, kingdom_id: int, entry: Entry) -> None:
        entries = self.entries.setdefault(kingdom_id, [])
        entries.append(entry)
        del entries[:-gc.JOURNAL_MAX_ENTRIES]

    def take_unseen(self, kingdom_id: int) -> List[Entry]:
        """Pertes pas encore annoncées à ce royaume ; elles ne sont données qu'une fois."""
        entries = self.entries.get(kingdom_id, [])
        unseen = [entry for entry in entries if not entry.seen]
        if unseen:
            entries[:] = [entry._replace(seen=True) for entry in entries]
        return unseen

    def serialize(self) -> dict:
        return {str(kid): [list(e) for e in entries] for kid, entries in self.entries.items()}

    @classmethod
    def deserialize(cls, data: Optional[dict]) -> "Journal":
        """Relit serialize() ; une sauvegarde plus ancienne (None) n'a pas de journal."""
        journal = cls()
        journal.entries = {
            int(kid): [Entry(*values) for values in entries]
            for kid, entries in (data or {}).items()
        }
        return journal
