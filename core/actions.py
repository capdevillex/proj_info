"""
Actions du moteur annoncées à qui veut les montrer (voir GameEngine.on_action).

Une action est décrite dès que l'état du jeu a changé, mais avant que les morts en soient
retirés : on sait encore où ils étaient et qui les voyait. Rien n'est conservé ni sauvegardé,
et sans abonné aucune description n'est créée.
"""

from typing import List, NamedTuple, Tuple

from world.unit import Unit


class UnitSpawned(NamedTuple):
    """Une unité vient d'arriver en jeu."""

    unit: Unit


class UnitMoved(NamedTuple):
    """Une unité a quitté la tuile `origin` pour celle où elle se trouve."""

    unit: Unit
    origin: int
    path: Tuple[int, ...] = ()  # tuiles parcourues, de l'origine à l'arrivée


class CityCaptured(NamedTuple):
    """La ville qu'occupait l'unité, sur sa tuile, vient de passer à son royaume."""

    unit: Unit


class UnitAttacked(NamedTuple):
    """Une attaque a eu lieu ; les points de vie des unités sont déjà ceux d'après."""

    attacker: Unit
    defender: Unit
    damage: float
    counter_damage: float  # 0 sans riposte
    splash: List[Tuple[Unit, float, bool]]  # dégâts de zone : (unité, dégâts, tuée)


class CityFounded(NamedTuple):
    """Un colon va disparaître en fondant une ville sur sa tuile."""

    unit: Unit


class UnitDisbanded(NamedTuple):
    """Une unité va disparaître, renvoyée par son royaume."""

    unit: Unit


class SoldiersGathered(NamedTuple):
    """Des soldats vont disparaître pour former une phalange, sur la tuile du premier."""

    soldiers: Tuple[Unit, ...]


class RuinExplored(NamedTuple):
    """Un royaume vient de fouiller une ruine."""

    owner: int
    kind: str  # sorte de récompense, voir core/systems/ruins.py


class UnitsHealed(NamedTuple):
    """Des unités ont récupéré des points de vie en fin de tour."""

    healed: List[Tuple[Unit, float]]  # (unité, PV rendus)


class UnitRemoved(NamedTuple):
    """Une unité va être retirée du jeu, quelle qu'en soit la cause."""

    unit: Unit
