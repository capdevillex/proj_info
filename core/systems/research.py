from typing import List, Tuple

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
    conservés quand on change de recherche ou qu'une technologie se termine.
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
        """Choisit la recherche en cours. Retourne False si elle est impossible."""
        if not Research.can_research(kingdom, tech_id):
            return False
        kingdom.current_research = tech_id
        return True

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
                kingdom.current_research = None
                completed.append((kingdom.kingdom_id, tech.id))
                print(f"Le royaume '{kingdom.name}' a découvert : {tech.name}")
        return completed

    @staticmethod
    def get_effect(kingdom: Kingdom, key: str, default: float = 0.0) -> float:
        """Bonus cumulé d'un effet (voir world/technology.py), ajouté à `default`."""
        return sum_effects(kingdom.researched, key, default)
