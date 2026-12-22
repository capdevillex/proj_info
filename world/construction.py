"""Author : Victor (whole file)"""

from world.biome import Biome
from world.tile import Tile


class Construction:
    UPKEEP = 0  # or prélevé chaque tour au royaume dont une ville contrôle la tuile
    IS_BUILDING = True  # occupe l'unique emplacement de bâtiment de la tuile

    def __init__(self, name, cost, tile: Tile):
        self.name = name
        self.cost = cost  # dict of resource type to amount
        self.tile: Tile = tile
        self.boost = {}  # dict of resource type to boost amount

    def __repr__(self):
        return f"Construction(name={self.name}, cost={self.cost}, tile_id={self.tile.id})"


class Farm(Construction):
    COST = {"wood": 5}

    def __init__(self, tile: Tile):
        super().__init__("Ferme", Farm.COST, tile)
        self._calculate_boost()

    def _calculate_boost(self):
        """Calcule le boost de production de la ferme en fonction des ressources de la tuile."""
        resource = self.tile.resource
        if resource and resource.name.startswith("FOOD"):
            level = int(resource.name[-1])
            self.boost["food"] = level
        else:
            self.boost["food"] = 1  # boost de base si pas de ressource alimentaire spécifique


class Mine(Construction):
    COST = {"stone": 2, "wood": 3}

    def __init__(self, tile: Tile):
        super().__init__("Mine", Mine.COST, tile)
        self._calculate_boost()

    def _calculate_boost(self):
        """Calcule le boost de production de la mine en fonction des ressources de la tuile."""
        resource = self.tile.resource
        if resource and resource.name.startswith("IRON"):
            level = int(resource.name[-1])
            self.boost["iron"] = level
            self.boost["stone"] = 1
        elif resource and resource.name.startswith("GOLD"):
            level = int(resource.name[-1])
            self.boost["gold"] = level
            self.boost["stone"] = 1
        elif resource and resource.name.startswith("STONE"):
            level = int(resource.name[-1])
            self.boost["stone"] = level
        else:
            self.boost["iron"] = 1  # boost de base si pas de ressource minière spécifique
            self.boost["stone"] = 1  # boost de base si pas de ressource minière spécifique
            self.boost["gold"] = 0


class Scierie(Construction):
    COST = {"wood": 5}

    def __init__(self, tile: Tile):
        super().__init__("Scierie", Scierie.COST, tile)
        self._calculate_boost()

    def _calculate_boost(self):
        """Calcule le boost de production de la ferme en fonction des ressources de la tuile."""
        resource = self.tile.resource
        if resource and resource.name.startswith("WOOD"):
            level = int(resource.name[-1])
            self.boost["wood"] = level
        else:
            self.boost["wood"] = 1  # boost de base si sur une tuile de forêt sans WOOD


class Road(Construction):
    COST = {"stone": 1, "wood": 1}
    IS_BUILDING = False

    def __init__(self, tile: Tile):
        super().__init__("Route", Road.COST, tile)
        self.boost["movement"] = (
            1  # boost de mouvement pour les unités se déplaçant sur cette tuile
        )


class Port(Construction):
    """Relie sa ville par la mer à celles qui ont un port proche (core/systems/sea_routes.py)."""

    # Payable par une seule ville sans entrepôt ; il en faut un à chaque bout, soit autant
    # de bois que vingt tuiles de route
    COST = {"wood": 10, "stone": 5}
    UPKEEP = 1  # une liaison coûte deux pièces par tour, le double d'un marchand
    IS_BUILDING = False

    def __init__(self, tile: Tile):
        super().__init__("Port", Port.COST, tile)


class University(Construction):
    """Génère de la science, tant que le trésor du royaume peut la financer."""

    COST = {"wood": 25, "stone": 25}
    UPKEEP = 6  # deux pièces par point de science : c'est le premier emploi de l'or
    SCIENCE = 3  # science générée par tour

    def __init__(self, tile: Tile):
        super().__init__("Université", University.COST, tile)
        self.boost["science"] = University.SCIENCE


class Fort(Construction):
    """Ouvrage défensif : le bonus de défense est appliqué par le système de combat."""

    COST = {"wood": 5, "stone": 15}

    def __init__(self, tile: Tile):
        super().__init__("Fort", Fort.COST, tile)


# Table nom affiché -> classe, unique source pour le moteur et la persistance.
CONSTRUCTION_CLASSES = {
    "Route": Road,
    "Port": Port,
    "Ferme": Farm,
    "Scierie": Scierie,
    "Mine": Mine,
    "Université": University,
    "Fort": Fort,
}

# Ressources (sans leur niveau) qui justifient une mine hors montagne.
_MINE_RESOURCES = ("STONE", "IRON", "GOLD")


def is_coastal(tile: Tile, tiles: dict) -> bool:
    """Indique si une tuile terrestre borde au moins une tuile d'eau."""
    return not tile.is_water() and any(tiles[n].is_water() for n in tile.neighbors)


def available_constructions(tile: Tile, owning_city, coastal: bool = False) -> list[type]:
    """
    Liste les constructions autorisées sur une tuile, indépendamment de leur coût.

    Une tuile porte au plus une route, un port et un bâtiment. Hors du territoire d'une
    ville, seule la route est possible. Rien ne se construit sur l'eau.

    Args:
        tile: la tuile à aménager
        owning_city: la ville dont la tuile fait partie du territoire, ou None
        coastal: la tuile borde l'eau (voir is_coastal), condition d'un port

    Returns:
        list[type]: classes de Construction, dans l'ordre d'affichage
    """
    if tile.is_water():
        return []

    options = []
    if not any(isinstance(c, Road) for c in tile.constructions):
        options.append(Road)
    if owning_city is None:
        return options
    if coastal and not any(isinstance(c, Port) for c in tile.constructions):
        options.append(Port)
    if tile.building is not None:
        return options

    if tile.biome in (Biome.PLAIN, Biome.FOREST):
        options.append(Farm)
    if tile.biome == Biome.FOREST:
        options.append(Scierie)
    if tile.biome == Biome.MOUNTAIN or tile.resource.name.startswith(_MINE_RESOURCES):
        options.append(Mine)
    if tile.biome != Biome.MOUNTAIN:
        options.append(University)
    options.append(Fort)
    return options
