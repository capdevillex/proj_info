from core.game_state import GameState


class Visibility:
    def __init__(self, state: GameState) -> None:
        """
        Author : Victor
        """
        self.state = state

    def update(self, state: GameState):
        """Met à jour les cellules visibles pour le joueur actuel en fonction de ses unités.
        Author : Victor"""
        state.update_fow()
