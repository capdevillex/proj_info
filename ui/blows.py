"""Dégâts échangés, affichés au-dessus des unités au moment où chaque coup porte à l'écran."""

from ui.view_mode import visible_tile_ids

_GAP = 0.25  # secondes entre deux nombres sur une même tuile, pour les lire l'un après l'autre


class BlowReport:
    """Résultats d'une ou de plusieurs attaques à la suite. À créer avant la première.

    Les morts sont retirés du jeu et la vision change avec eux : ce que voit le joueur est donc
    relevé d'avance.
    """

    def __init__(self, ui_manager):
        self._ui, state = ui_manager, ui_manager.game_engine.state
        self._visible = visible_tile_ids(state, state.map.tiles)
        self._damages = []  # (tuile, dégâts, instant du coup)

    def add(self, attacker, origin: int, tile_id: int, result: dict) -> None:
        """Retient une attaque, juste après qu'elle a eu lieu.

        Args:
            origin: tuile de l'attaquant
            tile_id: tuile visée
            result: ce qu'a rendu GameEngine.attack_unit
        """
        animator = self._ui.renderer.animator
        damages = [
            (result["defender"], tile_id, result["damage"]),
            (attacker, origin, result["counter_damage"]),
        ]
        damages += [
            (unit, unit.tile_id, damage)
            for unit, damage, _ in result["splash"]
            if unit.tile_id in self._visible  # ne pas trahir une victime cachée par le brouillard
        ]
        self._damages += [
            (where, damage, animator.hit_at(unit)) for unit, where, damage in damages if damage > 0
        ]

    def show(self, tile_size: int) -> None:
        """Affiche tout, une fois connue l'allure à laquelle les coups s'enchaîneront."""
        ui, map_, last = self._ui, self._ui.game_engine.state.map, {}
        for tile_id, damage, instant in self._damages:
            delay = max(ui.renderer.animator.seconds_until(instant), last.get(tile_id, -_GAP) + _GAP)
            last[tile_id] = delay
            ui.renderer.add_damage_number(tile_id, damage, map_, tile_size, ui.camera.zoom, delay=delay)
