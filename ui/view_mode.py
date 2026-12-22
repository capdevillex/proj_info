"""
Point de vue Joueur / Admin : qui peut contrôler et voir quoi.

Fonctions pures, sans pygame, partagées par la boucle principale, l'interface et le rendu.
"""

from enum import Enum

from world.kingdom import Kingdom

# Royaume créé à la volée si l'on place un ennemi alors qu'aucun autre royaume n'existe
DEFAULT_ENEMY_NAME = "Barbares"
DEFAULT_ENEMY_COLOR = (190, 70, 60)


class ViewMode(Enum):
    """Point de vue de la personne devant l'écran."""

    PLAYER = "Joueur"  # joue son royaume, sous brouillard et terra incognita
    ADMIN = "Admin"  # voit tout et contrôle tous les royaumes

    def toggled(self) -> "ViewMode":
        """Retourne l'autre mode."""
        return ViewMode.ADMIN if self is ViewMode.PLAYER else ViewMode.PLAYER


def can_control(mode: ViewMode, owner: int, current_player: int) -> bool:
    """Indique si le mode autorise à jouer une unité du royaume `owner`."""
    return mode is ViewMode.ADMIN or owner == current_player


# --- Visibilité ---


def is_tile_known(state, tile_id: int) -> bool:
    """La tuile a déjà été découverte (toujours vrai sans terra incognita)."""
    return not state.use_ti or bool(state.discovered & (1 << tile_id))


def is_tile_visible(state, tile_id: int) -> bool:
    """La tuile est découverte et actuellement hors du brouillard."""
    if not is_tile_known(state, tile_id):
        return False
    return not state.use_fow or bool(state.visibility & (1 << tile_id))


def visible_units(state, tile) -> list:
    """Unités de la tuile que l'on peut montrer : les siennes, et les autres si visibles."""
    if is_tile_visible(state, tile.id):
        return list(tile.units)
    return [unit for unit in tile.units if unit.owner == state.current_player]


def visible_tile_ids(state, tile_ids) -> set:
    """Sous-ensemble des tuiles actuellement visibles."""
    return {tile_id for tile_id in tile_ids if is_tile_visible(state, tile_id)}


def is_kingdom_known(state, kingdom_id: int) -> bool:
    """Le joueur courant peut lire le nom de ce royaume : il l'a rencontré, ou voit toute la carte."""
    if kingdom_id == state.current_player or not getattr(state, "use_fow", False):
        return True
    diplomacy = getattr(state, "diplomacy", None)
    return diplomacy is None or diplomacy.knows(state.current_player, kingdom_id)


# --- Royaume propriétaire des unités ennemies placées ---


def enemy_kingdom_ids(state) -> list[int]:
    """Identifiants des royaumes autres que celui du joueur, dans l'ordre d'ajout."""
    return [k.kingdom_id for k in state.kingdoms if k.kingdom_id != state.current_player]


def next_enemy_id(state, current: int | None) -> int | None:
    """Royaume ennemi suivant (cyclique), le premier si `current` n'existe pas, sinon None."""
    ids = enemy_kingdom_ids(state)
    if not ids:
        return None
    if current not in ids:
        return ids[0]
    return ids[(ids.index(current) + 1) % len(ids)]


def ensure_enemy_kingdom(state, wanted: int | None = None) -> int:
    """Retourne un royaume ennemi existant, `wanted` de préférence, en en créant un au besoin."""
    ids = enemy_kingdom_ids(state)
    if wanted in ids:
        return wanted
    if ids:
        return ids[0]
    used = {k.kingdom_id for k in state.kingdoms}
    new_id = next(i for i in range(1, len(used) + 2) if i not in used)
    state.add_kingdom(
        Kingdom(new_id, DEFAULT_ENEMY_NAME, DEFAULT_ENEMY_COLOR, is_ai=True)
    )
    return new_id
