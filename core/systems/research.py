import math
from typing import Dict, List, Optional, Tuple

from core.game_state import GameState
from world.kingdom import Kingdom
from world.technology import TECH_TREE, Technology, kingdom_effect, sum_effects

# Science de base d'un royaume possédant au moins une ville, pour amorcer l'arbre
BASE_SCIENCE = 2


class Research:
    """
    Système de recherche : fait progresser l'arbre technologique des royaumes.

    La science est un flux par tour, pas une ressource stockée : sans recherche en
    cours, celle du tour est perdue. Les points déjà investis sont en revanche
    conservés quand on change de recherche ou qu'une technologie se termine : le surplus
    sert à la suivante. Un royaume termine une technologie par tour au plus.

    La file d'un royaume est sa recherche en cours, suivie de Kingdom.research_queue. Elle
    est toujours dans un ordre réalisable : chaque technologie vient après ses prérequis.
    """

    @staticmethod
    def available(kingdom: Kingdom) -> List[Technology]:
        """Technologies non acquises dont tous les prérequis sont remplis."""
        return [t for t in TECH_TREE.values() if Research.can_research(kingdom, t.id)]

    @staticmethod
    def can_research(kingdom: Kingdom, tech_id: str) -> bool:
        """Indique si le royaume peut rechercher cette technologie."""
        tech = TECH_TREE.get(tech_id)
        return (
            tech is not None
            and tech_id not in kingdom.researched
            and kingdom.researched.issuperset(tech.prerequisites)
        )

    @staticmethod
    def start(kingdom: Kingdom, tech_id: str) -> bool:
        """Choisit la recherche en cours. Retourne False si elle est impossible.

        Sans file d'attente, elle remplace la précédente ; sinon elle passe en tête et le
        reste de la file suit, dans le même ordre.
        """
        if not Research.can_research(kingdom, tech_id):
            return False
        waiting = Research.plan(kingdom) if kingdom.research_queue else []
        Research._set_plan(kingdom, [tech_id, *(t for t in waiting if t != tech_id)])
        return True

    # ---------- File d'attente ----------

    @staticmethod
    def plan(kingdom: Kingdom) -> List[str]:
        """Recherche en cours et file d'attente, dans l'ordre."""
        current = [kingdom.current_research] if kingdom.current_research else []
        return current + kingdom.research_queue

    @staticmethod
    def _set_plan(kingdom: Kingdom, plan: List[str]) -> None:
        kingdom.current_research = plan[0] if plan else None
        kingdom.research_queue = plan[1:]

    @staticmethod
    def missing_chain(kingdom: Kingdom, tech_id: str) -> List[str]:
        """Technologies à ajouter à la file pour obtenir celle-ci, elle comprise, dans l'ordre."""
        planned = kingdom.researched | set(Research.plan(kingdom))
        chain: List[str] = []

        def visit(key: str) -> None:
            if key not in planned and key not in chain:
                for prerequisite in TECH_TREE[key].prerequisites:
                    visit(prerequisite)
                chain.append(key)

        visit(tech_id)
        return chain

    @staticmethod
    def enqueue(kingdom: Kingdom, tech_id: str) -> bool:
        """Ajoute une technologie à la fin de la file, précédée de ses prérequis manquants."""
        if tech_id not in TECH_TREE:
            return False
        chain = Research.missing_chain(kingdom, tech_id)
        Research._set_plan(kingdom, Research.plan(kingdom) + chain)
        return bool(chain)

    @staticmethod
    def dependents(kingdom: Kingdom, tech_id: str) -> List[str]:
        """Technologies de la file qui ont besoin de celle-ci, directement ou non."""
        needed = [tech_id]
        for key in Research.plan(kingdom):  # un prérequis précède toujours ce qui en dépend
            if key != tech_id and set(TECH_TREE[key].prerequisites) & set(needed):
                needed.append(key)
        return needed[1:]

    @staticmethod
    def dequeue(kingdom: Kingdom, tech_id: str) -> bool:
        """Retire une technologie de la file, avec toutes celles qui en dépendent."""
        plan = Research.plan(kingdom)
        if tech_id not in plan:
            return False
        removed = {tech_id, *Research.dependents(kingdom, tech_id)}
        Research._set_plan(kingdom, [key for key in plan if key not in removed])
        return True

    @staticmethod
    def move_error(kingdom: Kingdom, tech_id: str, step: int) -> Optional[str]:
        """Raison pour laquelle une technologie ne peut avancer (-1) ou reculer (1), ou None."""
        plan = Research.plan(kingdom)
        if tech_id not in plan:
            return "Cette technologie n'est pas dans la file"
        target = plan.index(tech_id) + step
        if target < 0:
            return "Elle est déjà la première"
        if target >= len(plan):
            return "Elle est déjà la dernière"
        first, second = (plan[target], tech_id) if step < 0 else (tech_id, plan[target])
        if first in TECH_TREE[second].prerequisites:
            return f"{TECH_TREE[second].name} requiert {TECH_TREE[first].name}"
        return None

    @staticmethod
    def move(kingdom: Kingdom, tech_id: str, step: int) -> bool:
        """Avance (-1) ou recule (1) une technologie d'un rang dans la file."""
        if step not in (-1, 1) or Research.move_error(kingdom, tech_id, step) is not None:
            return False
        plan = Research.plan(kingdom)
        i = plan.index(tech_id)
        plan[i], plan[i + step] = plan[i + step], plan[i]
        Research._set_plan(kingdom, plan)
        return True

    @staticmethod
    def schedule(state: GameState, kingdom: Kingdom) -> Dict[str, Optional[int]]:
        """Tours avant la fin de chaque technologie de la file, None sans science.

        Tient compte du surplus transmis et des bonus de science acquis en chemin ; les
        villes et les Universités sont supposées ne pas changer.
        """
        plan = Research.plan(kingdom)
        multiplier = Research.get_effect(kingdom, "science_bonus", 1.0)
        base = Research.science_per_turn(state, kingdom.kingdom_id) / multiplier
        if base <= 0:
            return dict.fromkeys(plan)
        turns, points, durations = 0, kingdom.research_progress, {}
        for key in plan:
            cost = TECH_TREE[key].cost
            waiting = max(1, math.ceil((cost - points) / (base * multiplier) - 1e-9))
            turns += waiting
            points += waiting * base * multiplier - cost
            multiplier += TECH_TREE[key].effects.get("science_bonus", 0)
            durations[key] = turns
        return durations

    # ---------- Tours ----------

    @staticmethod
    def science_per_turn(state: GameState, kingdom_id: int) -> float:
        """
        Science générée par tour : une base, plus celle des Universités.

        Les Universités sont financées par l'or : elles ferment si le trésor est vide.
        """
        cities = [c for c in state.cities if c.owner == kingdom_id]
        if not cities:
            return 0.0

        science = BASE_SCIENCE
        if state.player_resources.get(kingdom_id, {}).get("gold", 0) > 0:
            science += sum(
                construction.boost.get("science", 0)
                for city in cities
                for construction in city.get_constructions(state.map)
            )
        return science * kingdom_effect(state, kingdom_id, "science_bonus", 1.0)

    @staticmethod
    def update(state: GameState) -> List[Tuple[int, str]]:
        """
        Fait avancer d'un tour la recherche de chaque royaume.

        Returns:
            list: couples (kingdom_id, tech_id) des technologies terminées ce tour
        """
        completed = []
        for kingdom in getattr(state, "kingdoms", ()):
            tech = TECH_TREE.get(kingdom.current_research)
            if tech is None:
                continue
            kingdom.research_progress += Research.science_per_turn(state, kingdom.kingdom_id)
            if kingdom.research_progress >= tech.cost:
                kingdom.research_progress -= tech.cost
                kingdom.researched.add(tech.id)
                Research._set_plan(kingdom, kingdom.research_queue)
                completed.append((kingdom.kingdom_id, tech.id))
                print(f"Le royaume '{kingdom.name}' a découvert : {tech.name}")
        return completed

    @staticmethod
    def get_effect(kingdom: Kingdom, key: str, default: float = 0.0) -> float:
        """Bonus cumulé d'un effet (voir world/technology.py), ajouté à `default`."""
        return sum_effects(kingdom.researched, key, default)
