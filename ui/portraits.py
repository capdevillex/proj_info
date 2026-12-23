"""
Portraits des personnages, dessinés point par point à partir de leur graine.

Un portrait assemble une carrure, une tête, des oreilles, des yeux, un nez, une bouche, une
chevelure, parfois une barbe et un accessoire, et un habit selon l'affinité. Tout vient de la
graine sauvegardée, du genre et de l'âge : le même personnage a toujours le même visage.

La grille fait 32 points de côté ; on l'agrandit d'un facteur entier pour rester net.
"""

from functools import lru_cache
from random import Random

import pygame

from core.characters.model import EXPLORER, GENERAL, GOVERNOR
from ui.palette import C_BORDER_LIT, C_GOLD, SHADOW, mix

SIZE = 32
_WHITE = (245, 240, 230)

SKINS = (
    (246, 214, 189), (234, 190, 154), (216, 164, 122), (184, 128, 88), (140, 92, 62),
    (100, 66, 48),
)
HAIR = (
    (34, 26, 28), (68, 44, 32), (112, 70, 40), (156, 92, 44), (188, 80, 40), (222, 180, 92),
)
GREY_HAIR = ((132, 126, 126), (176, 172, 170), (226, 222, 214))
EYES = ((64, 40, 30), (110, 72, 36), (72, 112, 68), (66, 108, 160), (110, 116, 126))
BACKGROUNDS = {
    GOVERNOR: ((92, 62, 96), (66, 44, 72)),
    GENERAL: ((128, 52, 44), (90, 36, 32)),
    EXPLORER: ((54, 100, 84), (38, 72, 62)),
}
CLOTHES = {
    GOVERNOR: ((232, 224, 204), (146, 44, 60), (58, 92, 150), (104, 68, 124), (60, 110, 76)),
    GENERAL: ((168, 172, 184), (190, 146, 74), (120, 126, 140), (148, 84, 60)),
    EXPLORER: ((110, 84, 52), (78, 98, 62), (86, 80, 96), (150, 110, 60)),
}
CLOAKS = ((160, 44, 44), (54, 70, 138), (60, 100, 66), (118, 60, 110), (70, 60, 62))

# Demi-largeur de chaque rangée de la tête, du sommet (rangée 6) au menton
_HEADS = {
    "ovale": (4, 6, 7, 8, 8, 8, 8, 8, 8, 8, 8, 7, 7, 6, 5, 3),
    "ronde": (5, 7, 8, 9, 9, 9, 9, 9, 9, 9, 9, 9, 8, 7, 5),
    "carree": (6, 7, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 7, 6),
    "longue": (4, 6, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 6, 5, 4),
    "pointue": (5, 7, 8, 8, 8, 8, 8, 8, 8, 7, 7, 6, 5, 4, 3, 2),
}
_HEAD_TOP = 6
_FEMININE_HAIR = ("long", "chignon", "tresse", "boucles", "carre", "queue", "court")
_MASCULINE_HAIR = ("court", "rase", "boucles", "frange", "chauve", "long", "queue")
_BEARDS = ("", "", "", "courte", "pleine", "moustache", "bouc")
_ACCESSORIES = {
    GOVERNOR: ("", "", "laurier", "bandeau", "boucles", "calotte"),
    GENERAL: ("", "", "casque", "cimier", "cicatrice", "cache-oeil"),
    EXPLORER: ("", "", "capuche", "chapeau", "bandeau", "cicatrice"),
}


class _Canvas:
    """Petite grille où l'on pose des points, à gauche et à droite du milieu à la fois."""

    def __init__(self):
        self.surface = pygame.Surface((SIZE, SIZE), pygame.SRCALPHA)

    def rect(self, color, x, y, w=1, h=1):
        if w > 0 and h > 0:
            self.surface.fill(color, (x, y, w, h))

    def row(self, color, y, half, h=1):
        self.rect(color, 16 - half, y, 2 * half, h)

    def pair(self, color, offset, y, w=1, h=1):
        """Deux blocs symétriques, à `offset` points du milieu."""
        self.rect(color, 16 - offset - w, y, w, h)
        self.rect(color, 16 + offset, y, w, h)


def traits(seed: int, gender: str, age: int, affinity: str) -> dict:
    """Ce qui compose un visage, tiré de la graine."""
    rng = Random(seed)
    feminine = gender == "f"
    grey = age >= 66 or (age >= 46 and rng.random() < (age - 40) / 30)
    hair = rng.choice(GREY_HAIR if grey else HAIR)
    style = rng.choice(_FEMININE_HAIR if feminine else _MASCULINE_HAIR)
    if not feminine and age < 30 and style == "chauve":
        style = "court"
    return {
        "skin": rng.choice(SKINS),
        "head": rng.choice(tuple(_HEADS)),
        "hair": hair,
        "style": style,
        "beard": "" if feminine or age < 22 else rng.choice(_BEARDS),
        "eyes": rng.choice(EYES),
        "eye_shape": rng.choice(("rond", "amande", "lourd", "vif")),
        "brows": rng.choice(("droits", "hauts", "froncés", "épais")),
        "nose": rng.choice(("petit", "droit", "large", "aquilin")),
        "mouth": rng.choice(("neutre", "sourire", "ferme", "pleine")),
        "accessory": rng.choice(_ACCESSORIES[affinity]),
        "cloth": rng.choice(CLOTHES[affinity]),
        "cloak": rng.choice(CLOAKS),
        "freckles": rng.random() < 0.15,
        "earring": rng.random() < (0.5 if feminine else 0.1),
    }


def _background(c: _Canvas, affinity: str) -> None:
    light, dark = BACKGROUNDS[affinity]
    c.surface.fill(dark)
    # Halo en escalier derrière la tête
    for y, half in enumerate((6, 9, 11, 12, 13, 14, 14, 14, 14, 14, 14, 13, 12, 11, 9, 6)):
        c.row(light, 5 + y, half)
    if affinity == GOVERNOR:  # colonnes
        for x in (2, 27):
            c.rect(mix(light, _WHITE, 0.25), x, 3, 3, 29)
            c.rect(mix(light, SHADOW, 0.3), x + 2, 3, 1, 29)
            c.rect(mix(light, _WHITE, 0.4), x - 1, 2, 5, 2)
    elif affinity == GENERAL:  # étendards
        for x in (2, 26):
            c.rect(SHADOW, x + 1, 2, 1, 30)
            c.rect(C_GOLD, x, 1, 3, 2)
            c.rect(mix(light, _WHITE, 0.2), x + 2, 4, 3, 7)
    else:  # montagnes
        for i in range(9):
            c.rect(mix(dark, SHADOW, 0.35), 8 - i, 18 + i, 2 * i + 1, 1)
            c.rect(mix(dark, SHADOW, 0.35), 27 - i, 21 + i, 2 * i + 1, 1)
        c.rect(_WHITE, 7, 18, 3, 1)


def _hair_back(c: _Canvas, t: dict, top: int, half: int) -> None:
    hair, shade = t["hair"], mix(t["hair"], SHADOW, 0.35)
    style = t["style"]
    if style in ("long", "boucles"):
        bottom = 27 if style == "long" else 22
        c.row(SHADOW, top - 2, half - 1, 1)
        c.row(shade, top - 1, half + 1, 2)
        c.row(shade, top + 1, half + 3, bottom - top - 1)
        if style == "boucles":
            for y in range(top + 1, bottom, 3):
                c.pair(shade, half + 3, y, 1, 2)
                c.pair(hair, half + 1, y + 1, 1, 1)
    elif style == "carre":
        c.row(shade, top + 1, half + 2, 14)
    elif style == "queue":
        c.rect(shade, 16 + half - 1, top + 3, 4, 3)
        c.rect(shade, 16 + half + 1, top + 5, 3, 13)
        c.rect(C_GOLD, 16 + half + 1, top + 6, 3, 1)
    elif style == "chignon":
        c.row(SHADOW, top - 5, 3, 1)
        c.row(hair, top - 4, 4, 4)
        c.pair(shade, 2, top - 3, 2, 2)
    elif style == "tresse":
        for i, y in enumerate(range(top + 6, 30, 3)):
            x = 16 - half - 3 + (i % 2)
            c.rect(SHADOW, x - 1, y, 5, 3)
            c.rect(hair, x, y, 3, 2)


def _clothes(c: _Canvas, t: dict, affinity: str, feminine: bool) -> None:
    cloth = t["cloth"]
    shade, light = mix(cloth, SHADOW, 0.35), mix(cloth, _WHITE, 0.35)
    narrow = 1 if feminine else 0
    rows = (7, 10, 12, 13, 14, 14, 15, 15)
    for i, half in enumerate(rows):
        half -= narrow if i < 5 else 0
        c.row(SHADOW, 24 + i, half + 1)
        c.row(cloth, 24 + i, half)
        c.pair(shade, half - 2, 24 + i, 2)
    c.row(SHADOW, 23, 6 - narrow)
    if affinity == GOVERNOR:  # toge et son pli de couleur
        fold = t["cloak"]
        for i in range(8):
            c.rect(fold, 8 + i * 2, 24 + i, 5, 1)
            c.rect(mix(fold, _WHITE, 0.3), 8 + i * 2, 24 + i, 1, 1)
        c.rect(C_GOLD, 8, 25, 3, 3)
        c.rect(SHADOW, 9, 26, 1, 1)
    elif affinity == GENERAL:  # cuirasse et épaulières
        c.pair(t["cloak"], 9, 27, 6, 5)
        c.pair(SHADOW, 8, 24, 6, 4)
        c.pair(light, 8, 24, 5, 1)
        c.pair(cloth, 8, 25, 5, 2)
        c.pair(C_GOLD, 9, 26, 2, 1)
        c.rect(C_GOLD, 14, 27, 4, 3)
        c.rect(SHADOW, 15, 28, 2, 1)
        c.row(shade, 31, 9)
    else:  # manteau et sangle
        c.pair(t["cloak"], 4, 25, 4, 7)
        c.pair(mix(t["cloak"], SHADOW, 0.35), 7, 26, 1, 6)
        for i in range(8):
            c.rect((66, 44, 30), 9 + i * 2, 31 - i, 3, 1)
        c.rect(C_GOLD, 15, 27, 2, 2)


def _face(c: _Canvas, t: dict, feminine: bool, age: int) -> tuple:
    skin = t["skin"]
    shade, deep = mix(skin, SHADOW, 0.22), mix(skin, SHADOW, 0.45)
    light = mix(skin, _WHITE, 0.25)
    # Cou
    neck = 3 if feminine else 4
    c.row(SHADOW, 19, neck + 1, 6)
    c.row(shade, 19, neck, 6)
    c.row(deep, 21, neck)
    halves = _HEADS[t["head"]]
    half = max(halves)
    # Oreilles
    c.pair(SHADOW, half - 1, 13, 3, 6)
    c.pair(skin, half - 1, 14, 2, 4)
    c.pair(shade, half - 1, 15, 1, 2)
    for i, w in enumerate(halves):
        c.row(SHADOW, _HEAD_TOP + i, w + 1)
    c.row(SHADOW, _HEAD_TOP - 1, halves[0])
    c.row(SHADOW, _HEAD_TOP + len(halves), halves[-1])
    for i, w in enumerate(halves):
        y = _HEAD_TOP + i
        c.row(skin, y, w)
        c.rect(shade, 16 + w - 2, y, 2)
    c.rect(light, 11, 11, 3)
    return half, halves, _HEAD_TOP + len(halves) - 1, shade, deep


def _features(c: _Canvas, t: dict, feminine: bool, age: int, shade, deep) -> None:
    iris, shape = t["eyes"], t["eye_shape"]
    lash = mix(SHADOW, t["hair"], 0.25)
    brow = mix(t["hair"], SHADOW, 0.4)
    # Yeux : blanc, iris vers le milieu, paupière
    c.pair(_WHITE, 2, 14, 3, 2)
    c.pair(iris, 3, 14, 2, 2)
    c.pair(SHADOW, 3, 15 if shape == "lourd" else 14, 1, 1)
    c.pair(lash, 2, 13, 3, 1)
    if shape == "amande":
        c.pair(shade, 4, 15, 1, 1)
        c.pair(lash, 5, 13, 1, 1)
    elif shape == "lourd":
        c.pair(shade, 2, 14, 3, 1)
    elif shape == "vif":
        c.rect(_WHITE, 12, 14)
        c.rect(_WHITE, 19, 14)
    if feminine:
        c.pair(lash, 5, 14, 1, 1)
    # Sourcils
    brows = t["brows"]
    if brows == "hauts":
        c.pair(brow, 2, 11, 3, 1)
    elif brows == "froncés":
        c.pair(brow, 4, 11, 2, 1)
        c.pair(brow, 2, 12, 2, 1)
    else:
        c.pair(brow, 2, 11 if brows == "droits" else 10, 4, 1 if brows == "droits" else 2)
    # Nez
    nose = t["nose"]
    c.rect(shade, 16, 15, 1, 3 if nose != "petit" else 2)
    if nose == "large":
        c.rect(shade, 14, 18, 4)
        c.rect(deep, 14, 18)
        c.rect(deep, 17, 18)
    elif nose == "aquilin":
        c.rect(shade, 15, 15)
        c.rect(deep, 15, 18, 2)
    else:
        c.rect(deep, 15, 17 if nose == "petit" else 18, 2)
    # Bouche
    lips = mix(t["skin"], (170, 40, 50), 0.6 if feminine else 0.38)
    mouth = t["mouth"]
    if mouth == "sourire":
        c.row(SHADOW, 20, 2)
        c.pair(SHADOW, 2, 19, 1, 1)
        c.row(lips, 21, 1)
    elif mouth == "ferme":
        c.row(deep, 20, 3)
    elif mouth == "pleine":
        c.row(mix(lips, SHADOW, 0.35), 19, 2)
        c.row(lips, 20, 2)
    else:
        c.row(mix(lips, SHADOW, 0.25), 20, 2)
    if t["freckles"]:
        for x, y in ((10, 17), (12, 18), (20, 18), (22, 17), (11, 16), (21, 16)):
            c.rect(shade, x, y)
    if age >= 48:  # rides
        c.pair(shade, 2, 17, 3, 1)
        c.rect(shade, 13, 8, 6)
    if age >= 62:
        c.pair(shade, 4, 19, 1, 3)
        c.rect(shade, 14, 10, 4)
        c.pair(shade, 6, 14, 1, 2)
    elif age < 30:
        c.pair(mix(t["skin"], (220, 90, 90), 0.25), 5, 17, 2, 1)


def _beard(c: _Canvas, t: dict, halves, chin: int) -> None:
    beard = t["beard"]
    if not beard:
        return
    hair, shade = t["hair"], mix(t["hair"], SHADOW, 0.3)
    if beard == "moustache":
        c.row(hair, 19, 3)
        c.pair(shade, 3, 20, 1, 1)
        return
    if beard == "bouc":
        c.row(hair, 19, 3)
        c.pair(hair, 2, 20, 1, 2)
        c.row(hair, chin - 1, 2, 3)
        return
    first = 17 if beard == "pleine" else 19
    for y in range(first, chin + 1):
        w = halves[y - _HEAD_TOP]
        if y < 21:
            c.pair(hair, max(0, w - 2), y, 2)
        else:
            c.row(hair, y, w)
    c.row(hair, 19, 4)
    c.row(shade, 20, 2)  # la bouche reste visible
    if beard == "pleine":
        c.row(hair, chin + 1, halves[-1] + 1, 2)
        c.row(shade, chin + 3, halves[-1] - 1)


def _hair_front(c: _Canvas, t: dict, half: int, halves) -> None:
    hair = t["hair"]
    shade, light = mix(hair, SHADOW, 0.35), mix(hair, _WHITE, 0.22)
    style, top = t["style"], _HEAD_TOP
    if style == "chauve":
        c.pair(shade, half - 1, 12, 1, 3)
        c.rect(mix(t["skin"], _WHITE, 0.45), 12, 7, 3, 2)
        return
    if style == "rase":
        stubble = mix(t["skin"], hair, 0.6)
        for i in range(3):
            c.row(stubble, top + i, halves[i])
        c.pair(stubble, half - 1, top + 3, 1, 5)
        return
    crown = 1 if style not in ("boucles", "long") else 2
    c.row(SHADOW, top - crown - 1, halves[0])
    c.row(hair, top - crown, halves[0] + 1, crown)
    for i in range(3):
        c.row(hair, top + i, halves[i] + (1 if style in ("boucles", "carre", "long") else 0))
    sides = {"court": 5, "frange": 6, "boucles": 8, "long": 12, "carre": 13,
             "chignon": 6, "tresse": 8, "queue": 6}[style]
    c.pair(hair, half - 1, top + 3, 2, sides)
    c.pair(shade, half, top + 3, 1, sides)
    if style == "frange":
        c.row(hair, top + 3, half - 1)
        for x in range(16 - half + 1, 16 + half - 1, 3):
            c.rect(hair, x, top + 4, 2)
    elif style == "boucles":
        for x in range(16 - half, 16 + half, 3):
            c.rect(hair, x, top - 3, 2, 2)
            c.rect(hair, x + 1, top + 3, 2, 1)
    elif style == "carre":
        c.row(hair, top + 3, half - 2)
        c.pair(hair, half - 2, top + 3, 3, sides)
    elif style in ("long", "tresse", "chignon", "queue"):
        c.rect(hair, 16 - half + 1, top + 3, half - 2, 2)
        c.rect(hair, 18, top + 3, half - 3, 1)
    else:
        c.rect(shade, 16 - half + 1, top + 3, 3)
        c.rect(shade, 16 + half - 4, top + 3, 3)
    c.rect(light, 11, top, 5)
    c.rect(light, 10, top + 1, 2)


def _accessory(c: _Canvas, t: dict, half: int, halves) -> None:
    what, top = t["accessory"], _HEAD_TOP
    if what == "laurier":
        leaf, dark = (130, 170, 70), (84, 116, 48)
        for i, y in enumerate((11, 9, 8, 6, 5)):
            offset = half - (0, 0, 1, 3, 5)[i]
            c.pair(dark, offset - 1, y + 1, 2, 2)
            c.pair(leaf, offset - 1, y, 2, 2)
    elif what == "bandeau":
        c.row(t["cloak"], top + 2, half + 1, 2)
        c.row(mix(t["cloak"], _WHITE, 0.3), top + 2, half - 3)
        c.rect(C_GOLD, 15, top + 2, 2, 2)
    elif what == "calotte":
        c.row(SHADOW, top - 3, 4)
        c.row(t["cloak"], top - 2, 6, 3)
        c.row(C_GOLD, top + 1, 7)
    elif what in ("casque", "cimier"):
        metal, lit = (156, 160, 172), (214, 218, 226)
        if what == "cimier":
            c.row(SHADOW, 0, 5, 4)
            c.row(t["cloak"], 1, 4, 3)
            c.row(mix(t["cloak"], _WHITE, 0.3), 1, 2)
        c.row(SHADOW, 3, half - 3)
        c.row(metal, 4, half - 2)
        c.row(metal, 5, half, 2)
        c.row(metal, 7, half + 1, 3)
        c.row(C_GOLD, 10, half + 1)
        c.rect(lit, 11, 5, 3, 3)
        c.pair(SHADOW, half - 1, 11, 3, 9)
        c.pair(metal, half - 1, 11, 2, 8)
    elif what == "capuche":
        hood, inner = t["cloak"], mix(t["cloak"], SHADOW, 0.4)
        c.row(SHADOW, 2, 5)
        c.row(hood, 3, 7, 2)
        c.row(hood, 5, half + 2, 2)
        c.pair(hood, half - 1, 7, 4, 17)
        c.pair(inner, half - 1, 8, 1, 15)
        c.row(inner, 7, half - 1)
    elif what == "chapeau":
        felt = (116, 82, 46)
        c.row(SHADOW, 0, 5)
        c.row(felt, 1, 6, 6)
        c.row(t["cloak"], 6, 6, 2)
        c.row(SHADOW, 10, half + 6)
        c.row(felt, 8, half + 5, 2)
        c.rect(mix(felt, _WHITE, 0.25), 11, 2, 3, 3)
    elif what == "cicatrice":
        for i in range(6):
            c.rect((168, 66, 62), 19 + i // 2, 11 + i)
    elif what == "cache-oeil":
        c.rect(SHADOW, 17, 13, 5, 4)
        for i in range(10):
            c.rect(SHADOW, 9 + i, 8 + i // 2)
        c.rect(SHADOW, 22, 15, 3)
    elif what == "boucles":
        t["earring"] = True


@lru_cache(maxsize=256)
def _base(seed: int, gender: str, age: int, affinity: str):
    t = traits(seed, gender, age, affinity)
    feminine = gender == "f"
    c = _Canvas()
    _background(c, affinity)
    covered = t["accessory"] in ("capuche", "casque", "cimier")
    half_guess = max(_HEADS[t["head"]])
    if not covered:
        _hair_back(c, t, _HEAD_TOP, half_guess)
    elif t["style"] in ("long", "tresse", "queue"):
        _hair_back(c, {**t, "style": "tresse" if t["style"] == "tresse" else "carre"},
                   _HEAD_TOP, half_guess)
    _clothes(c, t, affinity, feminine)
    half, halves, chin, shade, deep = _face(c, t, feminine, age)
    _features(c, t, feminine, age, shade, deep)
    _beard(c, t, halves, chin)
    _hair_front(c, t, half, halves)
    _accessory(c, t, half, halves)
    if t["earring"] and not covered:
        c.pair(C_GOLD, half - 1, 18, 2, 2)
    # Cadre
    for rect, color in (((0, 0, SIZE, SIZE), SHADOW), ((1, 1, SIZE - 2, SIZE - 2), C_BORDER_LIT)):
        pygame.draw.rect(c.surface, color, rect, 1)
    return c.surface


@lru_cache(maxsize=512)
def _scaled(seed: int, gender: str, age: int, affinity: str, factor: int):
    return pygame.transform.scale_by(_base(seed, gender, age, affinity), factor)


def portrait(character, factor: int = 2):
    """Portrait d'un personnage, `factor` fois la grille. Image partagée : ne pas la modifier."""
    return _scaled(character.seed, character.gender, character.age, character.affinity,
                   max(1, factor))


@lru_cache(maxsize=256)
def _face_badge(seed: int, gender: str, age: int, affinity: str, factor: int):
    badge = pygame.Surface((22, 22))
    badge.blit(_base(seed, gender, age, affinity), (0, 0), pygame.Rect(5, 2, 22, 22))
    pygame.draw.rect(badge, SHADOW, badge.get_rect(), 1)
    return pygame.transform.scale_by(badge, factor)


def face_badge(character, factor: int = 1):
    """Le visage seul, cadré serré, pour la carte et les listes étroites."""
    return _face_badge(character.seed, character.gender, character.age, character.affinity,
                       max(1, factor))
