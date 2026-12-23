"""Tailles de carte proposées pour une nouvelle partie, et ce qui en dépend."""

from enum import Enum

from config import GameConfig as gc


class MapSize(Enum):
    """Taille de la carte. La sauvegarde ne garde que les dimensions, voir MapSize.of()."""

    MEDIUM = "medium"
    LARGE = "large"

    @property
    def dimensions(self) -> tuple[int, int]:
        """Largeur et hauteur de la carte, en cellules."""
        if self is MapSize.MEDIUM:
            return gc.MEDIUM_WIDTH, gc.MEDIUM_HEIGHT
        return gc.WIDTH, gc.HEIGHT

    @property
    def max_city_states(self) -> int:
        """Nombre maximal de cités-états."""
        identities = len(gc.CITY_STATE_IDENTITIES)
        return min(gc.MEDIUM_MAX_CITY_STATES, identities) if self is MapSize.MEDIUM else identities

    @property
    def start_min_landmass(self) -> int:
        """Taille minimale, en tuiles, de la masse terrestre où démarre un royaume."""
        return gc.MEDIUM_START_MIN_LANDMASS if self is MapSize.MEDIUM else gc.START_MIN_LANDMASS

    @property
    def ruin_count(self) -> int:
        """Nombre de ruines à explorer."""
        return gc.MEDIUM_RUIN_COUNT if self is MapSize.MEDIUM else gc.RUIN_COUNT

    @property
    def wealth_goal(self) -> int:
        """Or à amasser pour la victoire par la richesse."""
        medium = self is MapSize.MEDIUM
        return gc.MEDIUM_VICTORY_WEALTH_GOLD if medium else gc.VICTORY_WEALTH_GOLD

    @classmethod
    def of(cls, map_) -> "MapSize":
        """Taille d'une carte existante ; des dimensions inconnues comptent comme Grande."""
        dimensions = (map_.width, map_.height)
        return next((size for size in cls if size.dimensions == dimensions), cls.LARGE)
