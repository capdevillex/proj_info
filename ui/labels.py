"""Libellés français des énumérations du jeu, avec repli pour les valeurs inconnues."""

BIOME_LABELS = {
    "BLANK": "Vide",
    "WATER": "Eau",
    "PLAIN": "Plaine",
    "FOREST": "Forêt",
    "MOUNTAIN": "Montagne",
    "DESERT": "Désert",
}

RESOURCE_LABELS = {
    "food": "Nourriture",
    "wood": "Bois",
    "stone": "Pierre",
    "iron": "Fer",
    "gold": "Or",
    "science": "Science",
}

UNIT_LABELS = {
    "SOLDIER": "Soldat",
    "CAVALRY": "Cavalerie",
    "ARCHER": "Archer",
    "COLON": "Colon",
    "BABY": "Bébé",
    "PLANE": "Avion",
    "BOAT": "Bateau",
    "ARTILLERY": "Artillerie",
    "MERCHANT": "Marchand",
    "MARCHAND": "Marchand",
}


def _fallback(name: str) -> str:
    return name.replace("_", " ").capitalize()


def biome_label(biome) -> str:
    """Nom affiché d'un Biome."""
    return BIOME_LABELS.get(biome.name, _fallback(biome.name))


def resource_label(key: str) -> str:
    """Nom affiché d'une ressource de royaume (« food » -> « Nourriture »)."""
    return RESOURCE_LABELS.get(key, _fallback(key))


def tile_resource_label(resource) -> str | None:
    """Nom affiché de la ressource d'une tuile avec son niveau, None s'il n'y en a pas."""
    if resource is None or resource.name == "NONE":
        return None
    kind = resource.value.rstrip("0123456789")
    level = resource.value[len(kind):]
    return f"{resource_label(kind)} {level}".strip()


def unit_label(unit_type) -> str:
    """Nom affiché d'un UnitType."""
    return UNIT_LABELS.get(unit_type.name, _fallback(unit_type.name))
