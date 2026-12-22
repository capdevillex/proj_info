"""
Zones de contrôle ennemies, montrées pour l'unité sélectionnée (règles : core/systems/control_zone.py).

Des points pour les tuiles contrôlées par une unité, de petites croix pour celles d'un fort,
dans un contour en pointillé : rien qui ressemble aux hachures continues des colons.
"""

import numpy as np

from core.systems.control_zone import ControlZone
from core.systems.movement import Movement
from ui.labels import unit_label
from ui.palette import C_GOLD, C_RED, C_TEXT, C_TEXT_DIM
from ui.tile_pattern import TilePattern
from ui.tooltip_content import TooltipSection, kingdom_name
from ui.view_mode import is_tile_known
from ui.world_image import neighbour_differs

BY_UNIT, BY_FORT = 1, 2  # sortes de tuiles
_SHADOW, _MARK = 1, 2  # codes des pixels
_PERIOD = 10  # écart entre deux marques, en pixels de l'image du monde
_DASH = 3  # longueur d'un tiret du contour, puis d'un vide
_NAMED = 2  # unités citées dans l'infobulle


def mark_codes(kinds, origin=(0, 0), step: int = 1):
    """Code de chaque pixel : 0 vide, 1 ombre, 2 marque. Mêmes arguments que TilePattern.codes."""
    rows, columns = np.ogrid[: kinds.shape[0], : kinds.shape[1]]
    x, y = (columns + origin[0]) // step, (rows + origin[1]) // step
    row = y // _PERIOD
    dx, dy = (x + row % 2 * (_PERIOD // 2)) % _PERIOD, y % _PERIOD  # rangées en quinconce
    dot = (dx // 2 == 1) & (dy // 2 == 1)
    dot_shadow = (dx // 2 == 1) & (dy == 4)
    cross = ((dx == 3) & (dy >= 1) & (dy <= 5)) | ((dy == 3) & (dx >= 1) & (dx <= 5))
    cross_shadow = ((dx == 4) & (dy >= 2) & (dy <= 6)) | ((dy == 4) & (dx >= 2) & (dx <= 6))
    codes = np.zeros(kinds.shape, dtype=np.uint8)
    for kind, shape, shadow in ((BY_UNIT, dot, dot_shadow), (BY_FORT, cross, cross_shadow)):
        inside = kinds == kind
        codes[inside & shadow] = _SHADOW
        codes[inside & shape] = _MARK
    rim = neighbour_differs(kinds > 0) & (kinds > 0)
    dashed = (x + y) // _DASH % 2 == 0
    codes[rim & dashed] = _MARK
    return codes


class ControlMarks(TilePattern):
    """Tuiles où l'unité donnée à draw() serait arrêtée, d'après ce que sait son royaume."""

    COLORS = [(0, 0, 0, 0), (30, 18, 10, 120), (255, 186, 84, 215)]

    def find(self, state, unit) -> tuple:
        if unit.FLY:
            return set(), set()
        zone = ControlZone(state, unit.owner)
        by_fort = self._entrable(state, unit, zone.tiles_held_by_forts())
        return self._entrable(state, unit, zone.tiles_held_by_units()) - by_fort, by_fort

    @staticmethod
    def _entrable(state, unit, tile_ids) -> set:
        """Tuiles connues où cette unité peut aller, selon qu'elles sont de terre ou d'eau."""
        tiles = state.map.tiles
        return {
            t for t in tile_ids
            if is_tile_known(state, t)
            and (unit.water_affinity if tiles[t].is_water() else unit.land_affinity)
        }

    def codes(self, kinds, origin, step: int):
        return mark_codes(kinds, origin, step)


def control_sections(state, tile, unit) -> list[TooltipSection]:
    """Explique pourquoi l'unité sélectionnée s'arrêterait sur une tuile ; vide sinon."""
    if unit is None or unit.FLY or not is_tile_known(state, tile.id):
        return []
    if not (unit.water_affinity if tile.is_water() else unit.land_affinity):
        return []
    zone = ControlZone(state, unit.owner)
    if zone.occupies(tile) or not zone.stops_at(tile):
        return []
    foes = zone.units_controlling(tile)
    holders = [f"{unit_label(u.unit_type)} ({kingdom_name(state, u.owner)})" for u in foes[:_NAMED]]
    if len(foes) > _NAMED:
        holders.append(f"et {len(foes) - _NAMED} de plus")
    forts = zone.forts_controlling(tile) | ({tile.id} & zone.forts.keys())
    holders += [f"Fort ({kingdom_name(state, zone.forts[fort])})" for fort in sorted(forts)[:1]]
    lines = [(holder, C_RED) for holder in holders]
    if tile.id == unit.tile_id:
        lines.append(("On peut en repartir à chaque tour", C_TEXT))
    else:
        lines.append(("Y entrer arrête l'unité pour ce tour", C_TEXT))
        if tile.id in Movement.barred_steps(state.map, unit.tile_id, unit.unit_type, zone):
            lines.append(("Pas de passage direct le long du fort", C_RED))
            lines.append(("Sortez de sa zone, ou entrez au fort", C_TEXT_DIM))
    return [TooltipSection("Zone de contrôle", tuple(lines), C_GOLD)]
