"""
Progression du tutoriel : l'étape en cours, ses objectifs, et ce que le joueur a déjà fait.

L'interface transmet les actions du moteur (observe) et ses propres faits (note), puis appelle
refresh() quand quelque chose a pu changer. Une étape n'est réussie que lorsque l'état du jeu ou
une action le prouve ; elle peut l'être d'avance.
"""

from typing import List, Tuple

from core.actions import UnitAttacked, UnitDisbanded, UnitMoved, UnitsHealed
from core.tutorial.chapters import BASICS
from core.tutorial.goals import is_reached
from core.tutorial.kit import Chapter
from core.tutorial.stage import PLAYER, Pointer, Stage, point_at
from core.tutorial.steps import Step


class Tutorial:
    """Avance dans les étapes d'un chapitre, sur une partie créée par sa fonction `create`."""

    def __init__(self, engine, chapter: Chapter = BASICS, start: int = 0):
        """
        Args:
            start: étape à laquelle reprendre un chapitre interrompu.
        """
        self.engine = engine
        self.chapter = chapter
        self.steps = chapter.steps
        self.stage = Stage(engine, chapter.needs)
        self.facts = set()
        self.index = -1
        self._reached = set()  # objectifs de l'étape en cours déjà remplis : ils le restent
        self.done_before = False  # l'étape était remplie avant même d'être montrée
        self._enter(max(0, min(start, len(self.steps) - 1)))

    @property
    def step(self) -> Step:
        return self.steps[self.index]

    @property
    def is_last(self) -> bool:
        return self.index == len(self.steps) - 1

    @property
    def goals(self) -> List[Tuple[str, bool]]:
        """Objectifs de l'étape : (libellé, rempli)."""
        return [(label, goal in self._reached) for goal, label in self.step.goals]

    @property
    def is_done(self) -> bool:
        """Tous les objectifs sont remplis. Faux pour une étape à lire, qui n'en a pas."""
        return bool(self.step.goals) and all(done for _, done in self.goals)

    # ---------- Ce que fait le joueur ----------

    def observe(self, action) -> None:
        """Retient une action du joueur annoncée par le moteur."""
        if isinstance(action, UnitMoved) and action.unit.owner == PLAYER:
            self.facts.add("moved")
        elif isinstance(action, UnitAttacked) and action.attacker.owner == PLAYER:
            self.facts.add("attacked")
        elif isinstance(action, UnitDisbanded) and action.unit.owner == PLAYER:
            self.facts.add("disbanded")
        elif isinstance(action, UnitsHealed) and any(u.owner == PLAYER for u, _ in action.healed):
            self.facts.add("healed")

    def note(self, fact: str) -> None:
        """Retient un fait que seule l'interface connaît, voir goals.FACTS."""
        self.facts.add(fact)

    def refresh(self) -> None:
        """Relit la partie : coche les objectifs, et rend l'étape faisable si elle ne l'est plus."""
        self._check()
        if not self.is_done and not self.stage.prepare(self.step.need):
            self._enter(self.index + 1)

    def _check(self) -> None:
        for goal, _ in self.step.goals:
            if goal not in self._reached and is_reached(
                goal, self.engine.state, self.facts, self.chapter.goals, self.stage
            ):
                self._reached.add(goal)

    # ---------- Changer d'étape ----------

    def advance(self) -> None:
        """Passe à l'étape suivante, que celle-ci soit réussie ou non. Sans effet sur la dernière."""
        if not self.is_last:
            self._enter(self.index + 1)

    def _enter(self, index: int) -> None:
        """Ouvre une étape, ou la première qui la suit et qui ait un sens."""
        for self.index in range(index, len(self.steps)):
            self._reached = set()
            self._check()
            self.done_before = self.is_done
            if self.is_last or (self.is_done and not self.step.brief):
                return
            if not self.is_done and self.stage.prepare(self.step.need):
                self._check()  # la mise en place a pu suffire
                self.done_before = self.is_done
                if not (self.is_done and self.step.brief):
                    return

    # ---------- Ce qu'il faut montrer ----------

    def pointer(self, selected=None) -> Pointer:
        """Ce que désigne l'étape, rien quand elle est réussie."""
        if self.is_done:
            return Pointer()
        pointer = self.chapter.pointers.get(self.step.target)
        if pointer is not None:
            return pointer(self.stage, selected)
        return point_at(self.engine, self.step.target, selected)
