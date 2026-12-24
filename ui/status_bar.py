"""Contenu de la barre de statut : fonctions pures, séparées du dessin."""

from core.memory import known_state
from ui.diplomacy_content import owner_color
from ui.labels import biome_label, tile_resource_label, unit_label
from ui.palette import C_BLUE_ACC, C_GOLD, C_TEXT, C_TEXT_DIM
from ui.view_mode import ViewMode, is_tile_known, is_tile_visible, visible_units


def tile_segments(state, tile) -> list[tuple[str, tuple]]:
    """Textes colorés décrivant la tuile, sans rien révéler de ce qui est caché."""
    if not is_tile_known(state, tile.id):
        return [("Terra incognita", C_TEXT_DIM)]

    tile = known_state(state).map.tiles[tile.id]
    segments = [(f"Tuile {tile.id}", C_TEXT), (biome_label(tile.biome), C_BLUE_ACC)]
    resource = tile_resource_label(tile.resource)
    if resource:
        segments.append((resource, C_GOLD))
    if tile.constructions:
        segments.append((f"[{', '.join(c.name for c in tile.constructions)}]", C_GOLD))
    for unit in visible_units(state, tile):
        color = owner_color(state, unit.owner)
        segments.append((f"{unit_label(unit.unit_type)} (j{unit.owner + 1})", color))
    if not is_tile_visible(state, tile.id):
        segments.append(("hors de vue", C_TEXT_DIM))
    return segments


def status_hints(mode: ViewMode, unit_name: str) -> list[str]:
    """Raccourcis utiles dans le mode courant, du plus au moins important."""
    if mode is ViewMode.ADMIN:
        return [
            f"1-7 : type placé ({unit_name})",
            "F1 : mode Joueur",
            "T : recherche",
            "I : inventaires",
            "P/V : diplomatie, victoires",
            "Échap : annuler, menu",
            "R : nouvelle carte",
            "F5/F9 : sauver/charger",
            "F2/M : son, muet",
            "H : aide",
            "F6 : animations",
            "F7/F8 : échelle",
        ]
    return [
        "Clic droit : actions",
        "Espace : fin du tour",
        "H/J : aide, journal",
        "T : recherche",
        "I : inventaires",
        "P/V : diplomatie, victoires",
        "O : personnages",
        "F1 : mode Admin",
        "Échap : annuler, menu",
        "R : nouvelle carte",
        "F5/F9 : sauver/charger",
        "F2/M : son, muet",
        "F6 : animations",
        "F7/F8 : échelle",
    ]


def fit_hints(hints: list[str], max_width: int, measure) -> list[str]:
    """Garde autant de raccourcis que possible, dans l'ordre, sans dépasser `max_width`.

    `measure` donne la largeur en pixels d'un raccourci, espace qui le suit compris.
    """
    fitting = []
    for hint in hints:
        max_width -= measure(hint)
        if max_width < 0:
            break
        fitting.append(hint)
    return fitting
