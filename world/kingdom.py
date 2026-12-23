"""Author : Victor (whole file), fixed by Xavier"""

from typing import List, Optional, Set
from dataclasses import dataclass, field


@dataclass
class Kingdom:
    """Représente un royaume (joueur humain ou IA indépendante).

    Chaque royaume possède une identité visuelle et, s'il est contrôlé par une IA,
    un dictionnaire de paramètres utilisé par l'arbre de décision pondéré.
    """

    kingdom_id: int

    name: str
    color: tuple  # RGB utilisé pour l'affichage UI

    is_ai: bool = False
    cities: List[int] = field(default_factory=list)
    # Paramètres de décision pour l'IA (arbre de décision pondéré).
    # Clés typiques : "aggression", "expansion", "defense", "exploration". (j'en sais rien, j'écris juste ce qui me vient à l'esprit)
    # Valeurs : float dans [0, 1] ; une valeur élevée augmente le poids de ce comportement.
    ai_params: dict = field(default_factory=dict)
    # Cité-état : royaume IA à une seule ville, défensif et sans expansion.
    is_city_state: bool = False

    # Arbre technologique (IDs de world/technology.py)
    researched: Set[str] = field(default_factory=set)
    current_research: Optional[str] = None
    research_progress: float = 0.0  # science accumulée vers la prochaine technologie
    research_queue: List[str] = field(default_factory=list)  # suite de la recherche en cours, dans l'ordre

    def __repr__(self) -> str:
        kind = "IA" if self.is_ai else "Humain"
        return f"Kingdom({self.kingdom_id}, '{self.name}', {kind})"
