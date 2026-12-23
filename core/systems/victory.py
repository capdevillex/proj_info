"""
Conditions de victoire et de défaite.

Seuls les grands royaumes (tout sauf les cités-états) peuvent gagner ou être des rivaux :

    Domination   tous les autres grands royaumes sont éliminés. Les cités-états ne
                 comptent pas : neutres et défensives, elles peuvent survivre. Un allié
                 compte comme un rival : une alliance peut toujours être rompue.
    Technologie  l'arbre technologique est complet.
    Richesse     le trésor reste au-dessus d'un seuil plusieurs tours de suite.

Un royaume est éliminé quand il n'a plus ni ville ni colon. Des troupes sans ville ne
suffisent pas à le maintenir en vie. Un royaume qui n'a jamais eu ni l'un ni l'autre
(troupes placées en mode Admin) n'est pas un rival : le vaincre ne rapporte rien, et
il ne bloque pas la Domination.
"""

from typing import Dict, List, Optional, Set, Tuple

from config import GameConfig as gc
from core.game_state import GameState
from core.map_size import MapSize
from world.kingdom import Kingdom
from world.technology import TECH_TREE
from world.unit import UnitType

DOMINATION = "domination"
TECHNOLOGY = "technology"
WEALTH = "wealth"
# Fin de partie sans vainqueur : plus aucun humain en jeu alors que plusieurs rivaux restent
ELIMINATION = "elimination"


class Victory:
    """Système sans état propre : les compteurs et le résultat vivent dans GameState."""

    @staticmethod
    def has_foothold(state: GameState, kingdom_id: int) -> bool:
        """Le royaume possède une ville, ou un colon capable d'en fonder une."""
        return any(c.owner == kingdom_id for c in state.cities) or any(
            u.owner == kingdom_id and u.unit_type == UnitType.COLON for u in state.units
        )

    @staticmethod
    def great_kingdoms(state: GameState) -> List[Kingdom]:
        """Royaumes pouvant prétendre à la victoire, ou dont l'élimination compte."""
        return [k for k in getattr(state, "kingdoms", ()) if not k.is_city_state]

    @staticmethod
    def _was_settled(state: GameState, kingdom_id: int) -> bool:
        return kingdom_id in state.settled_kingdoms or Victory.has_foothold(state, kingdom_id)

    @staticmethod
    def is_eliminated(state: GameState, kingdom_id: int) -> bool:
        """Le royaume a perdu toutes ses villes et tous ses colons, après en avoir eu."""
        return kingdom_id in state.settled_kingdoms and not Victory.has_foothold(state, kingdom_id)

    @staticmethod
    def eliminated_humans(state: GameState) -> List[int]:
        """Joueurs humains éliminés, dans l'ordre du tour."""
        return [kid for kid in getattr(state, "human_ids", ()) if Victory.is_eliminated(state, kid)]

    @staticmethod
    def all_humans_eliminated(state: GameState) -> bool:
        """Tous les joueurs humains sont éliminés (faux s'il n'y en a aucun)."""
        eliminated = Victory.eliminated_humans(state)
        return bool(eliminated) and eliminated == state.human_ids

    @staticmethod
    def rivals(state: GameState, kingdom_id: int) -> List[int]:
        """Grands royaumes à éliminer pour la Domination, déjà éliminés compris."""
        return [
            k.kingdom_id
            for k in Victory.great_kingdoms(state)
            if k.kingdom_id != kingdom_id and Victory._was_settled(state, k.kingdom_id)
        ]

    @staticmethod
    def check(state: GameState) -> Optional[Tuple[int, str]]:
        """Cherche un vainqueur, sans modifier l'état.

        Returns:
            (kingdom_id, type de victoire), ou None. À égalité, la Domination prime sur
            la Technologie puis la Richesse, et l'ordre des royaumes départage.
        """
        contenders = [
            k for k in Victory.great_kingdoms(state) if Victory.has_foothold(state, k.kingdom_id)
        ]
        for kingdom in contenders:
            rivals = Victory.rivals(state, kingdom.kingdom_id)
            if rivals and all(Victory.is_eliminated(state, rival) for rival in rivals):
                return kingdom.kingdom_id, DOMINATION
        for kingdom in contenders:
            if kingdom.researched.issuperset(TECH_TREE):
                return kingdom.kingdom_id, TECHNOLOGY
        for kingdom in contenders:
            if state.wealth_streaks.get(kingdom.kingdom_id, 0) >= gc.VICTORY_WEALTH_TURNS:
                return kingdom.kingdom_id, WEALTH
        return None

    @staticmethod
    def conquer(state: GameState) -> bool:
        """Enregistre une Domination acquise en plein tour, sans attendre la fin du round.

        Les autres victoires et les défaites se jugent à la clôture du round (voir update).

        Returns:
            True si la partie vient de se terminer.
        """
        if not Victory.great_kingdoms(state) or state.victory_type is not None:
            return False
        result = Victory.check(state)
        if result is None or result[1] != DOMINATION:
            return False
        state.winner, state.victory_type = result
        state.victory_turn = state.turn
        return True

    @staticmethod
    def update(state: GameState) -> bool:
        """Clôt un round : met à jour les compteurs, puis enregistre une éventuelle fin.

        Une partie n'a qu'une fin : une fois celle-ci enregistrée, on peut continuer à
        jouer sans qu'elle soit réévaluée.

        Returns:
            True si la partie vient de se terminer.
        """
        kingdoms = Victory.great_kingdoms(state)
        if not kingdoms:
            return False

        for kingdom in kingdoms:
            kid = kingdom.kingdom_id
            if Victory.has_foothold(state, kid):
                state.settled_kingdoms.add(kid)
            rich = Victory._gold(state, kid) >= MapSize.of(state.map).wealth_goal
            state.wealth_streaks[kid] = state.wealth_streaks.get(kid, 0) + 1 if rich else 0

        if state.victory_type is not None:
            return False

        result = Victory.check(state)
        if result is not None:
            state.winner, state.victory_type = result
        elif Victory.all_humans_eliminated(state):
            state.victory_type = ELIMINATION
        else:
            return False
        state.victory_turn = state.turn
        return True

    @staticmethod
    def progress(state: GameState, kingdom_id: int) -> Dict[str, dict]:
        """Avancement d'un royaume vers chaque victoire, pour l'interface.

        Returns:
            Pour chaque type : "current", "target" et "ratio" (de 0 à 1). La Richesse
            ajoute "turns_held" et "turns_target".
        """
        rivals = Victory.rivals(state, kingdom_id)
        eliminated = sum(Victory.is_eliminated(state, rival) for rival in rivals)
        kingdom = state.get_kingdom(kingdom_id)
        researched: Set[str] = kingdom.researched if kingdom else set()
        wealth = Victory._entry(
            Victory._gold(state, kingdom_id), MapSize.of(state.map).wealth_goal
        )
        wealth["turns_held"] = min(
            state.wealth_streaks.get(kingdom_id, 0), gc.VICTORY_WEALTH_TURNS
        )
        wealth["turns_target"] = gc.VICTORY_WEALTH_TURNS
        return {
            DOMINATION: Victory._entry(eliminated, len(rivals)),
            TECHNOLOGY: Victory._entry(len(researched & TECH_TREE.keys()), len(TECH_TREE)),
            WEALTH: wealth,
        }

    @staticmethod
    def _gold(state: GameState, kingdom_id: int) -> float:
        return state.player_resources.get(kingdom_id, {}).get("gold", 0)

    @staticmethod
    def _entry(current, target) -> dict:
        ratio = min(1.0, current / target) if target else 0.0
        return {"current": current, "target": target, "ratio": ratio}
