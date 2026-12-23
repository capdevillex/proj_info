"""
Compose les petites images de img/sprites/ à partir du pack MiniWorldSprites du dépôt.

Le jeu n'a pas besoin de ce script : il lit les images déjà produites. Le relancer sert à
changer un sprite, ou à retrouver d'où vient chacun.

    python tools/build_sprites.py

Les pixels aux couleurs de royaume sont enregistrés dans les teintes cyan du pack ; le jeu
les remplace par la couleur du royaume (voir TEAM_SHADES dans ui/sprites.py).
"""

import io
import os
import sys
import zipfile
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "img" / "buildings" / "MiniWorldSprites.zip"
OUTPUT = ROOT / "img" / "sprites"

TEAM_LIGHT, TEAM_MID, TEAM_DARK = (96, 205, 202), (78, 188, 185), (52, 154, 164)
OUTLINE = (23, 23, 23)

# Couleurs des dessins en caractères ci-dessous (« . » : transparent)
INK = {
    "k": OUTLINE,
    "T": TEAM_LIGHT, "t": TEAM_MID, "d": TEAM_DARK,
    "w": (244, 244, 244), "g": (177, 177, 177), "G": (129, 129, 129), "D": (81, 81, 81),
    "y": (250, 214, 90), "Y": (222, 166, 52), "o": (168, 112, 36),
    "b": (188, 139, 77), "B": (147, 103, 77), "n": (92, 62, 40), "c": (226, 173, 110),
    "s": (247, 205, 165), "S": (226, 166, 128), "p": (232, 120, 130),
    "i": (214, 226, 240), "I": (150, 170, 200), "J": (98, 114, 150),
}

FOOD = """
..e.e.e..
.eYeyeYe.
eyYeYeYye
eYyeYeyYe
.eYyYyYe.
..eYyYe..
..eoooe..
.eYeYeYe.
.eYeYeYe.
..e.e.e..
"""
WOOD = """
.eeeeeeee.
ebcbbcbece
eBBbBBbcnc
.eeeeeeece
.eeeeeeee.
ebcbbbcece
eBBBbBBcnc
.eeeeeeec.
"""
STONE = """
...eeee...
..egggGe..
.egwgggGe.
egwgggGGDe
eggggGGGDe
egGGGGDDDe
.eeeeeeee.
"""
IRON = """
..eeeeeee.
.eiiiiiIe.
eiwwwwIIJe
eIIIIIIJJe
eIIIIIJJJe
.eeeeeeee.
"""
GOLD = """
...eeee...
..eyyyYe..
.eywyyYYe.
eyyyyYYYoe
eyYYYYYooe
eYYYYooooe
.eeeeeeee.
"""

SUPPLY = """
....kk....
...kook...
...kyyk...
..kykkyk..
..kykkyk..
.kyykkyyk.
.kyyyyyyk.
kyyykkyyyk
kooookoook
.kkkkkkkk.
"""

SPEAR = """
..k..
.kwk.
kwggk
kgGGk
.kgk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
.kbk.
"""
PLANE = """
.......kk.......
......kwDk......
...kkkkGgkkkk...
.kkTTTtwwtTTTkk.
kTTTttddddttTTTk
kttttddwwddttttk
.kkkkkddddkkkkk.
......kttk......
......kttk......
......ktdk......
......ktdk......
....kkktdkkk....
...kTTtddtTTk...
...kkkkkkkkkk...
"""
BABY = """
.....kkkk.....
....kbkkbk....
...kssbbssk...
..ksssssssSk..
..kskkssksSk..
.kSskwssksSSk.
.kSppsssppSSk.
..kSskkkssSk..
...kSssssSk...
..kkkkkkkkkk..
.kskTTttTTksk.
.kskTttttTksk.
..kkttddttkk..
...ksskkssk...
...kkk..kkk...
"""

# Ruine à fouiller : colonnes brisées et linteau, avec l'éclat de ce qu'elle cache
RUIN = """
.............kyk..
.kkkkkkkk...kyYyk.
kwwwwwwwwk..yYwYy.
kgggggggGk..kyYyk.
.kkwgGkkk....kyk..
..kwgGk.....kwwk..
..kwgGk.....kgGk..
..kwgGk..kk.kwgk..
..kwgGk.kyYkkwgGk.
.kkwgGkkkYykkwgGkk
kwwwwwwwkkkkwwwwgk
kgGGGGGGGGGGGGGGDk
.kkkkkkkkkkkkkkkk.
"""
# La même une fois fouillée : plus rien debout, ni éclat
RUIN_EMPTY = """
..kk..............
.kgGk........kk...
.kgGk.......kgGk..
.kgGk..kkkk.kgGk..
kkgGkkkGGGDkkgGkk.
kgggGGGGGGGGGGGGDk
kGDDDDDDDDDDDDDDDk
.kkkkkkkkkkkkkkkk.
"""


class Pack:
    """Accès aux planches de l'archive, chacune chargée une seule fois."""

    def __init__(self, path: Path):
        self._archive = zipfile.ZipFile(path)
        self._sheets = {}

    def cut(self, sheet: str, x: int, y: int, width: int = 16, height: int = 16):
        """Découpe un rectangle d'une planche."""
        if sheet not in self._sheets:
            data = self._archive.read(f"MiniWorldSprites/{sheet}.png")
            self._sheets[sheet] = pygame.image.load(io.BytesIO(data), "x.png").convert_alpha()
        return self._sheets[sheet].subsurface((x, y, width, height)).copy()


def drawing(text: str, outline=OUTLINE):
    """Image d'un dessin en caractères, un pixel par caractère ; « e » est le contour donné."""
    rows = text.strip("\n").split("\n")
    surface = pygame.Surface((max(map(len, rows)), len(rows)), pygame.SRCALPHA)
    for y, row in enumerate(rows):
        for x, char in enumerate(row):
            if char != ".":
                surface.set_at((x, y), outline if char == "e" else INK[char])
    return surface


def compose(size: tuple[int, int], *parts):
    """Superpose des (image, x, y), du fond vers l'avant."""
    surface = pygame.Surface(size, pygame.SRCALPHA)
    for image, x, y in parts:
        surface.blit(image, (x, y))
    return surface


def recolor(surface, colors: dict, rows: range | None = None):
    """Remplace des couleurs exactes, éventuellement sur certaines lignes seulement."""
    for y in rows or range(surface.get_height()):
        for x in range(surface.get_width()):
            color = surface.get_at((x, y))
            if color.a and tuple(color)[:3] in colors:
                surface.set_at((x, y), colors[tuple(color)[:3]])
    return surface


def pile(icon, count: int):
    """Un à trois exemplaires d'une icône : le niveau d'une ressource."""
    width, height = icon.get_size()
    if count == 1:
        return icon
    if count == 2:
        return compose((width + 7, height + 3), (icon, 0, 0), (icon, 7, 3))
    return compose((width + 8, height + 6), (icon, 4, 0), (icon, 0, 6), (icon, 8, 6))


def wheat_field(width: int, height: int):
    """Champ de blé aux sillons verticaux, aux bords irréguliers."""
    ears, stems, furrow = (226, 184, 84), (206, 160, 66), (166, 122, 54)
    field = pygame.Surface((width, height), pygame.SRCALPHA)
    for x in range(width):
        for y in range(height):
            if (x in (0, width - 1) or y in (0, height - 1)) and (x * 7 + y * 5) % 3 == 0:
                continue
            color = furrow if x % 3 == 2 else ears if (y + x // 3) % 3 else stems
            field.set_at((x, y), color)
    return field


def units(pack: Pack) -> dict:
    """Une image par type d'unité, sous le nom de son UnitType en minuscules."""
    metal = {(177, 177, 177): TEAM_LIGHT, (129, 129, 129): TEAM_MID, (81, 81, 81): TEAM_DARK}
    shield = {(211, 160, 97): TEAM_MID, (153, 112, 59): TEAM_DARK}
    melee, ranged = "Characters/Soldiers/Melee/", "Characters/Soldiers/Ranged/"
    soldier = recolor(pack.cut(melee + "CyanMelee/SwordsmanCyan", 0, 0), shield)
    return {
        "soldier": soldier,
        "phalanx": phalanx(soldier.subsurface(soldier.get_bounding_rect())),
        "archer": recolor(
            pack.cut(ranged + "CyanRanged/BowmanCyan", 0, 32), metal, rows=range(0, 7)
        ),
        "cavalry": recolor(
            pack.cut("Characters/Soldiers/Mounted/CyanKnight", 0, 96, 32, 32),
            metal, rows=range(9, 16),
        ),
        "artillery": recolor(
            pack.cut(ranged + "Ballista", 0, 32),
            {(226, 173, 110): TEAM_LIGHT, (211, 160, 97): TEAM_MID},
        ),
        "colon": pack.cut("Characters/Workers/CyanWorker/FarmerCyan", 0, 0),
        "boat": pack.cut("Buildings/Cyan/CyanShip", 0, 0, 32, 32),
        "plane": drawing(PLANE),
        "baby": drawing(BABY),
    }


def phalanx(soldier):
    """Trois soldats serrés derrière leurs boucliers, lances dressées."""
    spear = drawing(SPEAR)
    return compose(
        (27, 24), *((spear, x, y) for x, y in ((3, 3), (11, 0), (19, 3))),
        (soldier, 6, 7), (soldier, 0, 12), (soldier, 12, 12),
    )


def buildings(pack: Pack) -> dict:
    """Une image par bâtiment et par taille de ville."""
    cyan = "Buildings/Cyan/Cyan"
    house = [pack.cut(cyan + "Houses", 16 * i, 48) for i in range(3)]
    hut = [pack.cut(cyan + "Huts", 16 * i, 0) for i in range(5)]
    chapel = pack.cut(cyan + "Chapels", 0, 16)
    tower = pack.cut(cyan + "Tower", 0, 64)
    keep = pack.cut(cyan + "Keep", 0, 0, 32, 32)
    log = drawing(WOOD, (66, 42, 28))
    port = compose(  # le ponton s'avance vers la droite
        (26, 16), (pack.cut(cyan + "Docks", 21, 16, 11), 15, 0), (pack.cut(cyan + "Docks", 0, 16), 0, 0),
    )
    return {
        "ferme": compose(
            (27, 17), (wheat_field(13, 11), 14, 5),
            (pack.cut(cyan + "Resources", 16, 16), 0, 0),
        ),
        "mine": pack.cut(cyan + "Resources", 16, 48),
        "scierie": compose((22, 18), (pack.cut(cyan + "Resources", 0, 32), 0, 0), (log, 12, 10)),
        "universite": compose(
            (28, 18), (house[0], 0, 0), (house[2], 12, 0), (pack.cut(cyan + "Chapels", 16, 16), 6, 2),
        ),
        "port_est": port,
        "port_ouest": pygame.transform.flip(port, True, False),
        "fort": compose((26, 16), (tower, 0, 0), (tower, 10, 0)),
        "ville1": compose((28, 24), (hut[1], 10, 0), (hut[3], 0, 7)),
        "ville2": compose(
            (34, 28), (house[1], 9, 0), (house[0], 0, 9), (house[2], 17, 11),
        ),
        "ville3": compose(
            (38, 34), (house[0], 2, 3), (house[2], 21, 3), (chapel, 11, 0),
            (pack.cut(cyan + "Taverns", 16, 0), 11, 17), (house[1], 0, 15), (house[2], 22, 16),
        ),
        "ville4": compose(
            (46, 40), (house[1], 0, 9), (house[2], 30, 9), (keep, 7, 0),
            (house[0], 2, 23), (house[1], 28, 23), (pack.cut(cyan + "Market", 16, 16), 15, 24),
        ),
    }


def terrain(pack: Pack) -> dict:
    """Décor posé sur les textures de terrain."""
    soft = {OUTLINE: (38, 72, 44)}  # contour moins contrasté que celui des unités
    green = {
        **soft, (203, 227, 111): (122, 176, 84), (150, 224, 109): (88, 150, 74),
        (118, 202, 109): (66, 124, 66),
    }
    pine = {
        **soft, (177, 232, 152): (100, 164, 104), (127, 225, 155): (70, 134, 90),
        (105, 202, 151): (48, 104, 76),
    }
    sand = {OUTLINE: (104, 96, 56)}
    peak = pack.cut("Ground/Cliff", 80, 36, 32, 28)
    return {
        "arbre1": recolor(pack.cut("Nature/Trees", 16, 0), green),
        "arbre2": recolor(pack.cut("Nature/Trees", 32, 0), green),
        "arbre3": recolor(pack.cut("Nature/Trees", 48, 0), green),
        "sapin": recolor(pack.cut("Nature/PineTrees", 16, 0), pine),
        "pic": peak,
        "cactus1": recolor(pack.cut("Nature/Cactus", 32, 0), sand),
        "cactus2": recolor(pack.cut("Nature/Cactus", 48, 0), sand),
        "palmier": recolor(pack.cut("Nature/CoconutTrees", 32, 0), sand),
        "buisson": recolor(pack.cut("Nature/Tumbleweed", 0, 0), sand),
    }


def resources() -> dict:
    """Une image par ressource et par niveau, sous la valeur de world.resources.Resource."""
    icons = {  # dessin, et contour plus doux que celui des unités pour ne pas les concurrencer
        "food": (FOOD, (112, 74, 28)), "wood": (WOOD, (66, 42, 28)),
        "stone": (STONE, (58, 58, 64)), "iron": (IRON, (60, 68, 94)),
        "gold": (GOLD, (118, 72, 20)),
    }
    return {
        f"{name}{level}": pile(drawing(text, outline), level)
        for name, (text, outline) in icons.items() for level in (1, 2, 3)
    }


def main() -> None:
    pygame.display.set_mode((1, 1))
    pack = Pack(PACK)
    folders = {
        "units": units(pack), "buildings": buildings(pack),
        "terrain": terrain(pack), "resources": resources(),
        "icons": {"ravitaillement": drawing(SUPPLY)},
        "ruins": {"ruine": drawing(RUIN), "fouillee": drawing(RUIN_EMPTY)},
    }
    for folder, sprites in folders.items():
        (OUTPUT / folder).mkdir(parents=True, exist_ok=True)
        for name, surface in sprites.items():
            cropped = surface.subsurface(surface.get_bounding_rect())
            pygame.image.save(cropped, OUTPUT / folder / f"{name}.png")
    print(f"{sum(map(len, folders.values()))} images écrites dans {OUTPUT}")


if __name__ == "__main__":
    sys.exit(main())
