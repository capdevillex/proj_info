"""
Les personnages et leurs règles : affinités, capacités, coût, expérience, bonus et réglages.

Ce module ne fait que décrire des données, sauvegardées avec la partie (GameState.roster) ;
les autres systèmes y lisent les bonus. Les valeurs d'équilibrage sont dans config.py.
"""

from dataclasses import asdict, dataclass, field
from random import Random
from typing import Dict, List, NamedTuple, Optional

from config import GameConfig as gc
from core.characters.names import FEMININE, FIRST_NAMES, MASCULINE, SURNAMES

GOVERNOR, GENERAL, EXPLORER = "governor", "general", "explorer"
ROLES = (GOVERNOR, GENERAL, EXPLORER)
ROLE_NAMES = {
    GOVERNOR: {MASCULINE: "Gouverneur", FEMININE: "Gouverneure"},
    GENERAL: {MASCULINE: "Général", FEMININE: "Générale"},
    EXPLORER: {MASCULINE: "Explorateur", FEMININE: "Exploratrice"},
}

COMBAT, DEFENSE, PATROL, EXPLORE = "combat", "defense", "patrol", "explore"
MISSIONS = (COMBAT, DEFENSE, PATROL, EXPLORE)
MISSION_NAMES = {COMBAT: "Combat", DEFENSE: "Défense", PATROL: "Patrouille",
                 EXPLORE: "Exploration"}


class Trait(NamedTuple):
    """Bonus fixe d'un personnage, qui ne sert que dans son domaine."""

    name: str
    role: str
    effect: str  # texte montré au joueur
    bonus: dict


TRAITS = {
    "agronome": Trait("Agronome", GOVERNOR, "+1 nourriture par tour à sa ville", {"food": 1}),
    "batisseur": Trait("Bâtisseur", GOVERNOR, "+1 bois et +1 pierre par tour à sa ville",
                       {"wood": 1, "stone": 1}),
    "tresorier": Trait("Trésorier", GOVERNOR, "+1 or par tour à sa ville", {"gold": 1}),
    "forgeron": Trait("Forgeron", GOVERNOR, "+1 fer par tour à sa ville", {"iron": 1}),
    "meneur": Trait("Meneur", GENERAL, "+5 % d'attaque à ses unités", {"attack": 0.05}),
    "rempart": Trait("Rempart", GENERAL, "+5 % de défense à ses unités", {"defense": 0.05}),
    "intendant": Trait("Intendant", GENERAL, "1 tour de vivres en plus loin des villes",
                       {"grace": 1}),
    "medecin": Trait("Médecin", GENERAL, "Ses unités soignées récupèrent 5 % de PV en plus",
                     {"healing": 0.05}),
    "eclaireur": Trait("Éclaireur", EXPLORER, "Ses unités voient une tuile plus loin",
                       {"vision": 1}),
    "survivant": Trait("Survivant", EXPLORER, "2 tours de vivres en plus loin des villes",
                       {"grace": 2}),
}

# Ce que rapporte un niveau d'expérience dans chaque domaine, texte et chiffres
LEVEL_EFFECTS = {
    GOVERNOR: ("+1 or par tour et par niveau à sa ville", {"gold": 1}),
    GENERAL: ("+3 % d'attaque et de défense par niveau", {"attack": 0.03, "defense": 0.03}),
    EXPLORER: ("1 tour de vivres en plus par niveau", {"grace": 1}),
}

# ---------- Réglages ----------

ACT, PROPOSE, PAUSE = "act", "propose", "pause"
NEEDS, LIMITS, FORBIDDEN = "needs", "limits", "none"
FLEE, DEFEND, ATTACK = "flee", "defend", "attack"
RESERVED = ("gold", "food", "wood", "stone", "iron")
BUILDINGS = ("Ferme", "Mine", "Scierie", "Université", "Fort", "Port")
TROOPS = ("SOLDIER", "ARCHER", "CAVALRY", "ARTILLERY")

DEFAULTS = {
    "preset": "balanced",
    "activity": ACT,
    "budget_gold": 30,
    "budget_materials": 30,
    "reserve_gold": 20,
    "reserve_food": 0,
    "reserve_wood": 5,
    "reserve_stone": 0,
    "reserve_iron": 0,
    "recruit": NEEDS,
    "limit_size": 3,
    "limit_price": 30,
    "limit_upkeep": 4,
    "troops": ["SOLDIER", "ARCHER"],
    # Gouverneur
    "focus": "balance",
    "roads": "cities",
    "land": "balance",
    "land_total": 60,
    "buildings": {name: True for name in BUILDINGS},
    "building_order": list(BUILDINGS),
    "warehouses": True,
    "garrison": 1,
    "radius": 3,
    # Général et explorateur
    "posture": ATTACK,
    "threshold": 1.3,
    "retreat_hp": 0.4,
    "supply_turns": 1,
    "disband": "recruits",  # "never", "recruits" ou "all"
}

PRESETS = {
    "cautious": ("Prudent", {
        "budget_gold": 20, "budget_materials": 20, "reserve_gold": 50, "reserve_wood": 10,
        "reserve_stone": 5, "posture": DEFEND, "threshold": 2.0, "retreat_hp": 0.6,
        "supply_turns": 0, "land_total": 30, "garrison": 1,
    }),
    "balanced": ("Équilibré", {}),
    "bold": ("Offensif", {
        "budget_gold": 60, "budget_materials": 60, "reserve_gold": 0, "reserve_wood": 0,
        "posture": ATTACK, "threshold": 1.0, "retreat_hp": 0.3, "supply_turns": 2,
        "land_total": 120, "garrison": 2, "limit_size": 5, "limit_price": 60, "limit_upkeep": 8,
    }),
}


def default_settings(preset: str = "balanced") -> dict:
    values = {**DEFAULTS, **PRESETS[preset][1], "preset": preset}
    # Les listes et dictionnaires ne se partagent pas d'un personnage à l'autre
    return {key: value.copy() if isinstance(value, (list, dict)) else value
            for key, value in values.items()}


# ---------- Personnages ----------


@dataclass
class Character:
    """Un personnage, recruté ou candidat (id négatif)."""

    id: int
    owner: int
    name: str
    gender: str
    age: int
    seed: int  # graine du portrait
    affinity: str
    capacity: int  # 1 à 3 : actions d'un gouverneur, taille d'un groupe
    reactivity: int  # 1 à 3 : distance à laquelle il voit venir le danger
    trait: str
    xp: Dict[str, int] = field(default_factory=dict)  # domaine -> expérience
    # Poste : une ville, ou un groupe d'unités (liste vide et pas de ville : sans poste)
    city: Optional[int] = None
    units: List[int] = field(default_factory=list)
    recruits: List[int] = field(default_factory=list)  # parmi elles, celles qu'il a recrutées
    mission: str = DEFENSE
    target: Optional[int] = None  # tuile : ville visée, position à tenir, centre à explorer
    patrol: List[int] = field(default_factory=list)
    patrol_index: int = 0
    settings: dict = field(default_factory=default_settings)
    reports: List[list] = field(default_factory=list)  # [tour, genre, texte, tuile]
    proposals: List[dict] = field(default_factory=list)
    spent: dict = field(default_factory=dict)  # dépenses du tour "turn"
    land_spent: int = 0
    peace_turns: int = 0  # tours de suite sans guerre ni menace
    disbanded_turn: int = -100  # dernier renvoi d'unités
    paid_turn: int = -1

    @property
    def post(self) -> Optional[str]:
        """Rôle qu'il exerce, None sans poste."""
        if self.city is not None:
            return GOVERNOR
        if self.units:
            return EXPLORER if self.mission == EXPLORE else GENERAL
        return None

    @property
    def title(self) -> str:
        return ROLE_NAMES[self.post or self.affinity][self.gender]

    def agree(self, masculine: str, feminine: str) -> str:
        """Choisit la forme d'un mot selon le genre du personnage."""
        return feminine if self.gender == FEMININE else masculine

    @property
    def price(self) -> int:
        """Prix de son recrutement, plus élevé quand il est capable et réactif."""
        stars = self.capacity + self.reactivity - 2
        return gc.CHARACTER_BASE_PRICE + gc.CHARACTER_STAR_PRICE * stars

    @property
    def salary(self) -> int:
        """Solde par tour, due seulement quand il occupe un poste."""
        return (self.capacity + self.reactivity) // 2

    def level(self, role: str) -> int:
        return sum(self.xp.get(role, 0) >= threshold for threshold in gc.CHARACTER_LEVELS)

    def gain(self, amount: int) -> bool:
        """Ajoute l'expérience du poste, réduite hors de son affinité. True s'il monte de niveau."""
        role = self.post
        if role is None:
            return False
        if role != self.affinity:
            amount = int(amount * gc.CHARACTER_OFF_AFFINITY_XP)
        before = self.level(role)
        self.xp[role] = self.xp.get(role, 0) + amount
        return self.level(role) > before

    def bonus(self, key: str) -> float:
        """Bonus qu'il donne à son poste : son trait, s'il est dans son domaine, et ses niveaux."""
        role = self.post
        if role is None:
            return 0
        trait = TRAITS[self.trait]
        value = trait.bonus.get(key, 0) if trait.role == role else 0
        return value + LEVEL_EFFECTS[role][1].get(key, 0) * self.level(role)

    @property
    def group_size(self) -> int:
        """Unités qu'il peut mener."""
        return gc.CHARACTER_GROUP_BASE + gc.CHARACTER_GROUP_STEP * self.capacity

    @property
    def actions(self) -> int:
        """Actions qu'un gouverneur mène par tour."""
        return self.capacity

    @property
    def alert_radius(self) -> int:
        """Distance, en tuiles, à laquelle il voit venir un ennemi."""
        return gc.CHARACTER_ALERT_BASE + gc.CHARACTER_ALERT_STEP * self.reactivity

    def report(self, turn: int, kind: str, text: str, tile: Optional[int] = None) -> None:
        """Ajoute une ligne à son compte rendu, sans répéter la même dans un tour."""
        line = [turn, kind, text, tile]
        # Un même blocage ne se répète pas d'un tour sur l'autre
        if kind in ("blocked", "info") and any(
                other[1:3] == [kind, text] and turn - other[0] < 5 for other in self.reports):
            return
        if line not in self.reports:
            self.reports.append(line)
            del self.reports[:-gc.CHARACTER_REPORTS]

    def report_of(self, turn: int) -> List[list]:
        return [line for line in self.reports if line[0] == turn]


def candidates(seed: int, owner: int, batch: int, taken_names=()) -> List[Character]:
    """Candidats proposés à un royaume pendant une période, toujours les mêmes.

    Ils ne dépendent que de la graine de la partie, du royaume et de la période : ouvrir l'écran
    ne change rien au hasard de la partie, et recharger redonne les mêmes visages.
    """
    rng = Random(f"personnages/{seed}/{owner}/{batch}")
    used, found = set(taken_names), []
    for index in range(gc.CHARACTER_CANDIDATES):
        affinity = ROLES[index % len(ROLES)]
        gender = rng.choice((FEMININE, MASCULINE))
        name = None
        while name is None or name in used:
            name = f"{rng.choice(FIRST_NAMES[gender])} {rng.choice(SURNAMES)}"
        used.add(name)
        found.append(Character(
            id=-1 - index, owner=owner, name=name, gender=gender,
            age=rng.randint(19, 72), seed=rng.getrandbits(32), affinity=affinity,
            capacity=rng.choices((1, 2, 3), (4, 4, 2))[0],
            reactivity=rng.choices((1, 2, 3), (4, 4, 2))[0],
            trait=rng.choice([key for key, t in TRAITS.items() if t.role == affinity]),
        ))
    return found


class Roster:
    """Les personnages d'une partie."""

    def __init__(self):
        self.characters: Dict[int, Character] = {}
        self.next_id = 1
        self.hired: Dict[int, List[list]] = {}  # royaume -> [période, numéro] déjà recrutés
        self.orders: Dict[int, List[str]] = {}  # royaume -> consignes d'urgence en vigueur

    def __bool__(self) -> bool:
        return bool(self.characters)

    def of(self, owner: int) -> List[Character]:
        return [c for c in self.characters.values() if c.owner == owner]

    def of_unit(self, unit_id: int) -> Optional[Character]:
        return next((c for c in self.characters.values() if unit_id in c.units), None)

    def of_city(self, city_id: int) -> Optional[Character]:
        return next((c for c in self.characters.values() if c.city == city_id), None)

    def ordered(self, owner: int, order: str) -> bool:
        return order in self.orders.get(owner, ())

    def salaries(self, owner: int) -> int:
        """Soldes que le royaume doit par tour."""
        return sum(c.salary for c in self.of(owner)
                   if c.post is not None and c.settings["activity"] != PAUSE)

    def unit_bonus(self, unit, key: str) -> float:
        if not self.characters:
            return 0
        leader = self.of_unit(unit.id)
        return leader.bonus(key) if leader is not None and leader.owner == unit.owner else 0

    def city_bonus(self, city) -> Dict[str, float]:
        """Production qu'ajoute le gouverneur d'une ville."""
        if not self.characters:
            return {}
        governor = self.of_city(city.id)
        if governor is None or governor.owner != city.owner:
            return {}
        bonus = {key: governor.bonus(key) for key in ("food", "wood", "stone", "iron", "gold")}
        return {key: value for key, value in bonus.items() if value}

    def serialize(self) -> dict:
        return {
            "next_id": self.next_id,
            "characters": [asdict(c) for c in self.characters.values()],
            "hired": {str(owner): picks for owner, picks in self.hired.items()},
            "orders": {str(owner): orders for owner, orders in self.orders.items()},
        }

    @classmethod
    def deserialize(cls, data: Optional[dict]) -> "Roster":
        """Une partie d'avant les personnages n'en a aucun."""
        roster = cls()
        if not data:
            return roster
        roster.next_id = data["next_id"]
        for values in data["characters"]:
            values = dict(values)
            values["settings"] = {**default_settings(), **values["settings"]}
            character = Character(**values)
            roster.characters[character.id] = character
        roster.hired = {int(owner): picks for owner, picks in data.get("hired", {}).items()}
        roster.orders = {int(owner): orders for owner, orders in data.get("orders", {}).items()}
        return roster
