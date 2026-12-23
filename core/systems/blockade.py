"""
Blocus : ce que les joueurs apprennent quand une liaison maritime est coupée puis rétablie.

La règle elle-même est dans sea_routes.py : un navire de guerre ennemi ferme la tuile d'eau où il
se trouve. Ici, on compare les liaisons coupées à celles de la fois d'avant (GameState.blockades,
sauvegardé) pour prévenir le royaume bloqué et celui qui bloque. Personne d'autre n'est prévenu.
"""

from typing import Callable, Dict

from core.systems.diplomacy import name_of
from core.systems.networks import network_of
from core.systems.sea_routes import SeaRoute, all_sea_routes


def update_blockades(state, tell: Callable[[int, str, str], None]) -> None:
    """Annonce les blocus commencés ou finis depuis le dernier appel.

    Args:
        tell: prévient un royaume : (royaume, texte, niveau).
    """
    routes: Dict[tuple, SeaRoute] = {route.ports: route for route in all_sea_routes(state)}
    before, now = state.blockades, {}
    for ports, route in routes.items():
        if route.blockers:
            now[ports] = before[ports] if ports in before else _announce_start(state, route, tell)
    for ports in before.keys() - now.keys():
        route = routes.get(ports)  # None si un port a été pris ou si une ville a changé de mains
        if route is not None:
            _announce_end(state, route, before[ports], tell)
    state.blockades = now


def _announce_start(state, route: SeaRoute, tell) -> list:
    """Prévient les deux royaumes. Retourne ceux qui connaissent ce blocus."""
    owner, (a, b) = route.cities[0].owner, route.cities
    visible = _seen_by(state, owner)
    culprit = next((u.owner for u in route.blockers if visible >> u.tile_id & 1), None)
    by = "un navire que vous ne voyez pas" if culprit is None else f"un navire de {name_of(state, culprit)}"
    linked = " (reliées autrement)" if b in network_of(state, a).cities else ""
    tell(owner, f"Blocus : liaison {a.name} – {b.name} coupée par {by}{linked}", "danger")
    informed = [owner]
    for kingdom_id in sorted({unit.owner for unit in route.blockers}):
        if all(_known_by(state, kingdom_id) >> t & 1 for t in route.tile_ids):
            tell(kingdom_id, f"Votre blocus coupe la liaison {a.name} – {b.name} ({name_of(state, owner)})", "success")
            informed.append(kingdom_id)
    return informed


def _announce_end(state, route: SeaRoute, informed: list, tell) -> None:
    owner, (a, b) = route.cities[0].owner, route.cities
    for kingdom_id in informed:
        if kingdom_id == owner:
            tell(owner, f"Blocus levé : liaison {a.name} – {b.name} rétablie", "success")
        else:
            tell(kingdom_id, f"Votre blocus de {a.name} – {b.name} est levé", "info")


def _seen_by(state, kingdom_id: int) -> int:
    """Masque des tuiles qu'un royaume voit en ce moment."""
    return state.get_kingdom_visibility(kingdom_id) if state.use_fow else -1


def _known_by(state, kingdom_id: int) -> int:
    """Masque des tuiles qu'un royaume a découvertes."""
    if not state.use_ti:
        return -1
    if kingdom_id == state.current_player:
        return state.discovered
    return state.kingdom_discovered.get(kingdom_id, 0)
