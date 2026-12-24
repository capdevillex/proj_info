"""Libellés français des énumérations du jeu, avec repli pour les valeurs inconnues."""

from functools import lru_cache

from core.map_size import MapSize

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
    "PHALANX": "Phalange",
}

MAP_SIZE_LABELS = {MapSize.MEDIUM: "Moyenne", MapSize.LARGE: "Grande"}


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


def names_label(names: list, max_chars: int) -> str:
    """Énumère des villes (« Nova, Eden et 2 autres »), en se limitant à une longueur."""
    for shown in range(len(names), 0, -1):
        rest = len(names) - shown
        if rest:
            text = f"{', '.join(names[:shown])} et {rest} autre{'s' if rest > 1 else ''}"
        else:
            text = " et ".join(filter(None, (", ".join(names[:-1]), names[-1])))
        if len(text) <= max_chars:
            return text
    return f"{len(names)} autre{'s' if len(names) > 1 else ''} ville{'s' if len(names) > 1 else ''}"


@lru_cache(maxsize=1)
def _ai_profiles():
    from core.ai.utility.weights import load_profiles
    return load_profiles()


def kingdom_kind_label(kingdom) -> str:
    """Identité et contrôle d'un royaume, avec le profil effectivement utilisé."""
    if kingdom is None:
        return "Royaume inconnu"
    if kingdom.is_city_state:
        return f"Cité-État · {kingdom.name}"
    if not kingdom.is_ai:
        return f"Humain · {kingdom.name}"
    params = kingdom.ai_params
    strategy = params.get("strategy", "utility")
    detail = ""
    if strategy == "neural":
        detail = " · Neurones"
    elif strategy not in ("basic", "advanced", "city_state"):
        from core.ai.utility.weights import DEFAULT_PROFILE
        profile = params.get("profile", DEFAULT_PROFILE)
        if profile not in _ai_profiles():
            profile = DEFAULT_PROFILE
        profile_names = {"agressif": "Agressif", "batisseur": "Bâtisseur", "equilibre": "Équilibré"}
        detail = f" · {profile_names.get(profile, _fallback(profile))}"
    return f"IA · {kingdom.name}{detail}"


def kingdom_map_label(kingdom) -> str:
    """Forme courte pour limiter l'encombrement de la carte."""
    if kingdom is None:
        return "?"
    if kingdom.is_city_state:
        return "Cité-État"
    if kingdom.is_ai:
        return f"IA {kingdom.name}"
    return kingdom.name.replace("Joueur ", "J", 1)
