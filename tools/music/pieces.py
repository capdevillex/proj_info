"""
Les six morceaux du jeu, composés pour lui.

Deux idées circulent de l'un à l'autre : la tête du thème d'« Imperium Novum » (ré mi fa la) et
le retour, dans chacun, d'une page calme entre deux pages amples.
"""

from tools.music.instruments import CRASH, SNARE, TAMBOURINE, TRIANGLE
from tools.music.score import Score

LOW3 = "G3-D4 C4-G4 E4-C5"  # tessitures d'accords à trois voix
WIDE4 = "D3-A3 A3-E4 D4-A4 G4-E5"
BRASS3 = "C3-G3 F3-C4 A3-F4"
CHOIR4 = "A2-E3 D3-B3 A3-E4 D4-B4"
# Touches où la fondamentale du taïko de la banque sonne sol et do, accordée au morceau
TAIKO_G, TAIKO_C = 42, 52


def imperium_novum() -> Score:
    """Accueil : ré mineur, solennel, du cor seul au plein orchestre avec chœur."""
    s = Score("imperium_novum", "Imperium Novum", 76, 4)

    intro = s.section("introduction", "D5 | D5 | Bb/D | Asus4 A", (38, 58))
    intro.bass("basses celli", "D2", shift=0)
    intro.theme("horns", "r:2 A3:1.5 A3:.5 | D4:3 E4:1 | F4:2 D4:2 | D4:2 C#4:2", shift=8)
    intro.pad("voices", LOW3, shift=-6)
    intro.roll("timpani", "D2", 0, 1, 22, 34)
    intro.roll("timpani", "A2", 3, 1, 25, 62)

    first = ("D4:1.5 E4:.5 F4:1 A4:1 | Bb4:1.5 A4:.5 F4:2 | A4:1.5 Bb4:.5 C5:1 A4:1 | G4:3 E4:1 |"
             "G4:1.5 A4:.5 Bb4:1 D5:1 | A4:3 F4:1 | D4:1 F4:1 G4:1 E4:1 | D4:1 E4:1 C#4:2")
    first_chords = "Dm | Bb | F | C | Gm | Dm/F | Bb C | Asus4 A"
    second = ("D4:1.5 E4:.5 F4:1 A4:1 | Bb4:1.5 A4:.5 D5:2 | C5:1.5 Bb4:.5 A4:1 F4:1 |"
              "G4:1.5 A4:.5 G4:1 E4:1 | Bb4:1.5 A4:.5 G4:1 D5:1 | F5:1.5 E5:.5 D5:1 A4:1 |"
              "Bb4:1 G4:1 A4:1 C#5:1 | D5:4")
    second_chords = "Dm | Bb | F | C | Gm | Dm/F | Gm A | Dm"

    a = s.section("thème", first_chords, (58, 68))
    a.theme("horns solo_cello", first, shift=6)
    a.pad("violas", LOW3, shift=-10)
    a.bass("celli basses", "D2", shift=-4)
    a.figure("harp", "D3", "0 . 2 . 3 . 2 .", shift=-6, length=2)
    a.hit("timpani", None, 0, 16, 28, level=52)

    b = s.section("thème repris", second_chords, (72, 92))
    b.theme("violins", second, octave=1, shift=5)
    b.theme("oboe violins2", second, shift=0, main=False)
    b.pad("horns", BRASS3, shift=-14)
    b.pad("strings", LOW3, shift=-14)
    b.pad("choir", CHOIR4, shift=-16)
    b.bass("celli basses", "D2", "0 2", shift=-2)
    b.beat("timpani", None, "5 . . . 4 . 4 4", shift=-6)

    calm = s.section(
        "page calme", "F | Dm | Bb | C | F/A | Bb | Gm | C | Dm | Bb | Gm | Asus4 A",
        (50, 56), tempo=0.94)
    calm.theme("flute", "A4:1 C5:1 F5:2 | F5:.5 E5:.5 D5:1 A4:2 | Bb4:1 D5:1 F5:2 |"
               "G5:1 E5:1 C5:2 | F5:1.5 G5:.5 A5:1 F5:1 | D5:1.5 E5:.5 F5:1 D5:1 | Bb4:1 D5:1 G5:1.5 F5:.5 |"
               "E5:3 r:1", shift=8)
    calm.theme("oboe", "F5:1.5 E5:.5 D5:1 A4:1 | D5:1.5 C5:.5 Bb4:2 | G4:1 Bb4:1 D5:1.5 C5:.5 |"
               "D5:2 C#5:2", bar=8, shift=8)
    calm.figure("harp", "F2", "0 2 3 4 5 4 3 2", shift=2, length=2.5)
    calm.pad("strings", LOW3, shift=-12)
    calm.bass("celli", "F2", shift=-8)
    calm.counter("clarinet", "E3", "A4", shift=-10)

    rise = s.section("montée", "Bb | C | Gm/Bb | A", (60, 104), slowing=0.9)
    rise.theme("trumpets horns", "D4:1.5 E4:.5 F4:2 | E4:1.5 F4:.5 G4:2 | G4:1.5 A4:.5 Bb4:2 |"
               "A4:2 C#5:2", shift=-2)
    rise.figure("spiccato bite", "A3", "0 1 2 1 0 1 2 1", shift=-6, length=0.4, accents="0 4")
    rise.pad("tremolo", LOW3, shift=0)
    rise.pad("choir", CHOIR4, shift=-8)
    rise.bass("celli basses tuba", "A1", "0 2", shift=-4)
    rise.roll("timpani", "A2", 2, 2, 35, 105)
    rise.roll("kit", SNARE, 3, 1, 20, 80)

    grand = s.section("tutti", second_chords, (104, 108))
    grand.theme("violins trumpets-1", second, octave=1, shift=4)
    grand.theme("violins2 oboe", second, shift=0, main=False)
    grand.counter("horns", "D3", "A4", shift=0)
    grand.pad("choir", WIDE4, shift=-4)
    grand.pad("trombones", BRASS3, shift=-10)
    grand.figure("violas", "D4", "0 1 2 1 3 1 2 1", shift=-14, length=0.45, accents="0 4")
    grand.bass("celli basses tuba", "D2", "0 2", shift=-2)
    grand.beat("timpani", None, "7 . . 5 6 . 5 6", shift=-6)
    grand.beat("bass_drum", "C2", "7 . . . 5 . . .", shift=-10)
    grand.hit("kit", CRASH, 0, 16, 28, level=84)

    coda = s.section("fin", "Bb | C | Dm | Bb | Gm | Bb C | D | D", (108, 112), slowing=0.62)
    coda.theme("violins trumpets", "F5:1.5 E5:.5 D5:1 F5:1 | G5:3 E5:1 | A5:1.5 G5:.5 F5:1 A5:1 |"
               "F5:1.5 E5:.5 D5:2 | G5:1.5 F5:.5 D5:1 Bb4:1 | D5:2 E5:2 | F#5:4 | F#5:4", shift=4)
    coda.counter("horns", "D3", "A4", shift=0)
    coda.pad("choir", WIDE4, shift=-2)
    coda.pad("trombones strings", BRASS3, shift=-8)
    coda.bass("celli basses tuba", "D2", shift=-2)
    coda.beat("timpani", None, "7 . . 5 6 . 5 6", shift=-6, bars=range(6))
    coda.roll("timpani", "D2", 6, 1.5, 55, 108)
    coda.hit("timpani", "D2", 30, level=112)
    coda.hit("kit", CRASH, 0, 8, 24, level=88)
    coda.hit("bells", "D5", 24, level=70)
    return s


def terra_incognita() -> Score:
    """Exploration : mi dorien à 6/8, harpe et bois, large et curieux."""
    s = Score("terra_incognita", "Terra Incognita", 100, 3)

    intro = s.section("introduction", "Em | A | Em | A | Em | G | D | Em", (34, 52))
    intro.figure("harp", "E3", "0 1 2 3 2 1", shift=10, length=2)
    intro.pad("tremolo", "E4-B4 G4-E5 B4-G5", shift=0, below=False)
    intro.theme("horns", "r:3 | r:3 | B3:1.5 E4:1.5 | C#4:3 | B3:1 E4:.5 G4:1.5 | D4:3 |"
                "F#4:1.5 A4:1.5 | G4:3", shift=4)
    intro.bass("basses", "E2", shift=-2)

    tune = ("B4:1 E5:.5 E5:1 F#5:.5 | E5:1 C#5:.5 A4:1.5 | G4:1 B4:.5 E5:1 D5:.5 |"
            "D5:1 A4:.5 A4:1.5 | B4:1 D5:.5 G5:1 F#5:.5 | E5:1 F#5:.5 E5:.5 C#5:.5 A4:.5 |"
            "D5:1 B4:.5 F#4:1 A4:.5 | B4:3 | B4:1 E5:.5 E5:1 F#5:.5 | E5:1 F#5:.5 A5:1.5 |"
            "G5:1 D5:.5 B4:1 D5:.5 | F#5:1 E5:.5 D5:1.5 | E5:1 G5:.5 E5:1 C5:.5 |"
            "D5:1 F#5:.5 B4:1.5 | A4:1 D5:.5 F#5:1 D5:.5 | E5:3")
    chords = "Em | A | Em | D | G | A | Bm | Em | Em | A | G | D | C | Bm | D | Em"

    a = s.section("thème", chords, (54, 66))
    a.theme("flute", tune, shift=8)
    a.figure("harp", "E3", "0 2 3 4 3 2", shift=-2, length=1.5)
    a.figure("pizzicato", "E2", "0 . . 2 . .", shift=0)
    a.pad("strings", LOW3, shift=-14)
    a.counter("clarinet", "E3", "G4", shift=-8, step=3)
    a.hit("kit", TRIANGLE, 0, 24, level=60)

    wide = s.section(
        "horizon", "G | D/F# | Em | C | G/B | C | Am | D | G | D/F# | Em | C | Am | Bm | C | B",
        (74, 98))
    horizon = ("D5:1.5 G5:1.5 | F#5:1 E5:.5 D5:1.5 | B4:1.5 E5:1.5 | E5:1 D5:.5 C5:1.5 |"
               "D5:1.5 B4:1.5 | C5:1 E5:.5 G5:1.5 | A5:1 G5:.5 E5:1.5 | F#5:3 | G5:1.5 B5:1.5 |"
               "A5:1 G5:.5 F#5:1.5 | G5:1 F#5:.5 E5:1.5 | E5:1 F#5:.5 G5:1.5 |"
               "A5:1 G5:.5 E5:1 C5:.5 | D5:1 E5:.5 F#5:1.5 | E5:1.5 G5:1.5 | F#5:3")
    wide.theme("violins", horizon, shift=6)
    wide.theme("horns oboe", horizon, octave=-1, shift=0, main=False)
    wide.pad("strings", LOW3, shift=-12)
    wide.pad("trombones", BRASS3, shift=-18)
    wide.figure("violas", "G3", "0 1 2 3 2 1", shift=-12, length=0.45, accents="0 3")
    wide.bass("celli basses", "G2", "0 1.5", shift=-4, fifth=True)
    wide.beat("timpani", None, "6 . . 4 . 4", shift=-10)
    wide.hit("kit", CRASH, 24, level=58)
    wide.roll("timpani", "B2", 15, 1, 40, 80)

    camp = s.section(
        "bivouac", "Em | Cmaj7 | G | D | Em | C | Am | Bsus4 B | C | G/B | Am | Em/G | C | D |"
        "Em | Em", (46, 50), tempo=0.86, slowing=0.9)
    camp.theme("solo_cello", "B3:1.5 G3:1 A3:.5 | B3:2 A3:.5 G3:.5 | D4:1.5 B3:1.5 | A3:3 |"
               "G3:1 A3:.5 B3:1 D4:.5 | E4:1.5 C4:1.5 | C4:1 B3:.5 A3:1 C4:.5 | E4:1.5 D#4:1.5 |"
               "E4:2 D4:.5 C4:.5 | D4:1.5 B3:1.5 | C4:1 B3:.5 A3:1.5 | B3:1.5 G3:1.5 |"
               "G3:1 A3:.5 C4:1 E4:.5 | F#4:1 E4:.5 D4:1 A3:.5 | B3:3 | E3:3", shift=16)
    camp.figure("lute", "E3", "0 2 3 4 3 2", shift=8, length=1.5)
    camp.pad("voices", "E4-B4 G4-E5 B4-G5", shift=-8, below=False)
    camp.bass("basses", "E2", shift=-8)
    camp.hit("celesta", "B5", 21, 45, level=50)
    camp.hit("celesta", "E5", 22, 46, level=46)

    rise = s.section("départ", "Em | Em | Am | B", (56, 100))
    rise.figure("spiccato bite", "E3", "0 1 2 3 2 1", shift=-2, length=0.4, accents="0 3")
    rise.theme("horns", "B3:1 E4:.5 E4:1.5 | B3:1 E4:.5 G4:1.5 | A4:1 G4:.5 E4:1.5 | F#4:3")
    rise.pad("tremolo", LOW3, shift=-6)
    rise.bass("celli basses", "E2", "0 1.5", shift=-2)
    rise.roll("timpani", "B2", 2, 2, 30, 96)

    full = s.section("tutti", chords, (100, 108))
    full.theme("violins", tune, octave=1, shift=2)
    full.theme("violins2 trumpets", tune, shift=0, main=False)
    full.counter("horns", "E3", "G4", shift=2, step=1.5)
    full.pad("choir", CHOIR4, shift=-6)
    full.pad("trombones", BRASS3, shift=-12)
    full.figure("violas", "E4", "0 1 2 3 2 1", shift=-16, length=0.45, accents="0 3")
    full.figure("harp", "E3", "0 2 3 4 3 2", shift=-6, length=1)
    full.bass("celli basses", "E2", "0 1.5", shift=-2, fifth=True)
    full.beat("timpani", None, "7 . . 5 . 5", shift=-8)
    full.beat("kit", TAMBOURINE, "6 . 3 5 . 3", shift=-20)
    full.hit("kit", CRASH, 0, 24, level=74)

    coda = s.section("lointain", "Em | A | Em | A | C | D | E5 | E5", (78, 36), slowing=0.7)
    coda.theme("flute", "B4:1 E5:.5 E5:1.5 | C#5:3 | B4:1 E5:.5 G5:1.5 | E5:3 | G5:1.5 E5:1.5 |"
               "F#5:1.5 D5:1.5 | E5:3 | E5:3", shift=4)
    coda.figure("harp", "E3", "0 1 2 3 2 1", shift=6, length=2)
    coda.pad("strings voices", "E3-B3 B3-G4 E4-B4", shift=-8)
    coda.bass("celli basses", "E2", shift=-8)
    coda.hit("harp", "E6", 21, level=50)
    return s


def pierre_sur_pierre() -> Score:
    """Bâtisseurs : sol mixolydien, pizzicati et marteaux, puis un soir au luth."""
    s = Score("pierre_sur_pierre", "Pierre sur pierre", 104, 4)

    intro = s.section("chantier", "G | F/G | G | F/G", (48, 66))
    intro.figure("pizzicato", "G2", "0 . 2 3 . 2 3 .", shift=6)
    intro.figure("bassoon", "G2", "0 . 0 . 1 . 0 .", shift=0, length=0.4)
    intro.beat("kit", TRIANGLE, ". . 6 . . . 6 .", shift=0)
    intro.beat("taiko", TAIKO_G, "6 . . 3 5 . . .", shift=-8)
    intro.figure("clarinet", "G4", ". . . . . 0 1 0", shift=0, length=0.35)

    one = ("G4:.5 A4:.5 B4:1 D5:1 B4:1 | C5:1.5 A4:.5 F4:2 | G4:.5 A4:.5 C5:1 E5:1 D5:.5 C5:.5 |"
           "D5:3 B4:1 | C5:.5 B4:.5 A4:1 E5:1 C5:1 | G4:1.5 A4:.5 C5:1 E5:1 |"
           "F5:1 E5:.5 D5:.5 C5:1 A4:1 | A4:3 D4:1")
    one_chords = "G | F | C | G | Am | C | F | D"
    two = ("G4:.5 A4:.5 B4:1 D5:1 B4:1 | C5:1.5 D5:.5 C5:1 A4:1 | G4:.5 A4:.5 C5:1 E5:1 G5:1 |"
           "F#5:1.5 E5:.5 D5:2 | E5:.5 F#5:.5 G5:1 E5:1 B4:1 | C5:1.5 D5:.5 E5:2 |"
           "F5:1 C5:1 E5:1 C5:1 | D5:1.5 B4:.5 G4:2")
    two_chords = "G | F | C | D | Em | C | F C | G"

    a = s.section("thème", one_chords, (60, 66))
    a.theme("oboe", one, shift=8, legato=0.95)
    a.figure("pizzicato", "G2", "0 . 2 3 . 2 3 .", shift=2)
    a.figure("bassoon", "G2", "0 . . . 2 . . .", shift=-6, length=0.8)
    a.beat("kit", TRIANGLE, ". . 5 . . . 5 .", shift=-6)
    a.beat("taiko", TAIKO_G, "5 . . 3 4 . . .", shift=-14)
    a.pad("violas", LOW3, shift=-18)

    b = s.section("les compagnons", two_chords, (74, 84))
    b.theme("violins clarinet", two, shift=6, legato=0.96)
    b.counter("horns", "G3", "D5", shift=-6)
    b.figure("pizzicato", "G2", "0 . 2 3 . 2 3 .", shift=-2)
    b.figure("spiccato bite", "D4", "0 1 0 2 0 1 0 2", shift=-18, length=0.3, accents="0 4")
    b.bass("celli basses", "G2", "0 2", shift=-6, length=1.5, fifth=True)
    b.beat("taiko", TAIKO_G, "6 . . 3 5 . 3 .", shift=-12)
    b.beat("kit", TAMBOURINE, ". . 5 . . . 5 3", shift=-20)

    hall = s.section("la nef", "Em | D | C | G/B | Am | G/B | C | D", (84, 98))
    hall.theme("horns trumpets", "E4:2 G4:1 B4:1 | A4:3 F#4:1 | G4:2 E4:1 G4:1 | B4:2 D5:2 |"
               "C5:3 A4:1 | D5:2 B4:1 G4:1 | E5:2 D5:1 C5:1 | D5:2 A4:2", shift=4)
    hall.pad("strings choir", WIDE4, shift=-10, below=False)
    hall.figure("spiccato bite", "G3", "0 1 2 1 0 1 2 1", shift=-12, length=0.35, accents="0 3 6")
    hall.pad("trombones", BRASS3, shift=-14)
    hall.bass("celli basses tuba", "G2", "0 2", shift=-4)
    hall.beat("timpani", None, "6 . . 4 5 . 4 .", shift=-8)
    hall.beat("kit", SNARE, ". . 4 . . . 4 3", shift=-24)

    c = s.section("la voûte", two_chords, (92, 84))
    c.theme("violins flute", two, octave=1, shift=0, legato=0.97)
    c.theme("violins2 trumpets", two, shift=-6, main=False, legato=0.95)
    c.counter("horns", "G3", "B4", shift=0)
    c.figure("violas", "D4", "0 1 2 1 0 1 2 1", shift=-16, length=0.4, accents="0 4")
    c.bass("celli basses", "G2", "0 1 2 3", shift=-6, length=0.8, fifth=True)
    c.beat("timpani", None, "6 . . . 5 . . 4", shift=-10)
    c.beat("taiko", TAIKO_G, "6 . . 3 5 . 3 .", shift=-12)

    rest = s.section(
        "le soir", "C | G/B | Am | F | C/E | F | Dm | G | Am | Em | F | C/E | Dm | Am/C | Bb | D",
        (48, 58), tempo=0.84)
    rest.theme("recorder", "E5:1.5 D5:.5 E5:1 G5:1 | D5:3 B4:1 | C5:1.5 B4:.5 C5:1 E5:1 |"
               "A4:3 C5:1 | G5:1.5 F5:.5 E5:1 C5:1 | A5:2 F5:1 C5:1 | D5:1 F5:1 A5:1 F5:1 |"
               "G5:2 D5:2", shift=10)
    rest.theme("solo_viola", "E5:1.5 D5:.5 C5:1 A4:1 | B4:2 G4:1 B4:1 | C5:1.5 D5:.5 C5:1 A4:1 |"
               "G4:3 C5:1 | F5:1.5 E5:.5 D5:1 A4:1 | C5:2 E5:2 | D5:2 F5:2 | F#5:2 D5:2",
               bar=8, octave=-1, shift=12)
    rest.figure("lute", "C3", "0 2 3 4 3 2 4 3", shift=10, length=2)
    rest.pad("strings", LOW3, shift=-12, below=False)
    rest.bass("celli", "C3", shift=-10)
    rest.figure("celesta", "C5", "0 . . . . . . .", shift=-6, length=2)

    dawn = s.section("retour au chantier", "D | F/D | C/D | D", (58, 96))
    dawn.figure("pizzicato", "D3", "0 . 2 1 . 2 3 .", shift=4)
    dawn.figure("spiccato bite", "D3", "0 1 2 1 0 1 2 1", shift=-6, length=0.35, accents="0 3 6")
    dawn.theme("horns", "A3:.5 B3:.5 D4:3 | A3:.5 C4:.5 F4:3 | G4:1.5 E4:.5 C4:2 | D4:2 F#4:2",
               shift=0)
    dawn.bass("basses", "D2", "0 2", shift=-4)
    dawn.beat("taiko", TAIKO_G, "6 . 3 3 5 . 4 5", shift=-8)
    dawn.roll("timpani", "D2", 2, 2, 35, 98)

    d = s.section("tutti", f"{one_chords} | {two_chords}", (98, 110))
    d.theme("violins trumpets-1", f"{one} | {two}", octave=1, shift=0, legato=0.97)
    d.theme("violins2 oboe", f"{one} | {two}", shift=-4, main=False, legato=0.97)
    d.counter("horns", "G3", "B4", shift=2)
    d.pad("choir", CHOIR4, shift=-8)
    d.pad("trombones", BRASS3, shift=-12)
    d.figure("violas", "D4", "0 1 2 1 0 1 2 1", shift=-16, length=0.4, accents="0 4")
    d.bass("celli basses tuba", "G2", "0 1 2 3", shift=-4, length=0.85, fifth=True)
    d.beat("timpani", None, "7 . . 4 6 . 4 5", shift=-8)
    d.beat("taiko", TAIKO_G, "7 . . 4 5 . 4 .", shift=-12)
    d.beat("kit", SNARE, "5 . 4 . 5 . 4 4", shift=-28)
    d.beat("kit", TRIANGLE, ". . 6 . . . 6 .", shift=-14)
    d.hit("kit", CRASH, 0, 32, level=78)

    end = s.section("clef de voûte", "F | C | G | G", (110, 114), slowing=0.72)
    end.theme("violins trumpets", "C5:1 F5:1 A5:2 | G5:1.5 F5:.5 E5:2 | D5:2 G5:2 | G5:4", shift=4)
    end.counter("horns", "G3", "B4", shift=2)
    end.pad("choir trombones", CHOIR4, shift=-4)
    end.pad("strings", WIDE4, shift=-8)
    end.bass("celli basses tuba", "G2", shift=-2)
    end.beat("timpani", None, "7 . . 4 6 . 4 5", shift=-6, bars=range(2))
    end.roll("timpani", "G2", 2, 1.5, 55, 110)
    end.hit("timpani", "G2", 14, level=110)
    end.hit("kit", CRASH, 8, level=84)
    return s


def le_fer_et_la_banniere() -> Score:
    """Guerre : do mineur, 3+3+2 obstiné, cuivres graves et tambours."""
    s = Score("le_fer_et_la_banniere", "Le Fer et la Bannière", 136, 4)
    drive = "0 0 0 1 0 0 2 0"
    march = "8 . . 6 . . 7 ."

    intro = s.section("tambours", "C5 | C5 | Cm | Cm | Db/C | Db/C | Cm | G", (50, 88))
    intro.beat("taiko", TAIKO_C, march, shift=0)
    intro.beat("bass_drum", "C2", "7 . . . . . . .", shift=0)
    intro.figure("spiccato bite", "C3", drive, shift=0, length=0.3, accents="0 3 6")
    intro.bass("basses", "C2", shift=-6)
    intro.pad("tremolo", LOW3, shift=-8)
    intro.roll("timpani", "G2", 6, 2, 30, 95)

    iron = ("C4:3 D4:.5 Eb4:.5 | G4:3 F4:1 | Eb4:2 C4:1 Eb4:1 | D4:3 Bb3:1 | C4:3 D4:.5 Eb4:.5 |"
            "G4:2 Bb4:2 | Ab4:2.5 G4:.5 F4:1 | G4:4 | Ab4:3 G4:.5 F4:.5 | G4:2 Eb4:1 G4:1 |"
            "F4:3 Eb4:.5 D4:.5 | C4:2 Eb4:2 | F4:3 Eb4:.5 Db4:.5 | C4:2 Eb4:2 |"
            "F4:1 Ab4:1 G4:1 B3:1 | C4:4")
    iron_chords = ("Cm | Cm | Ab | Bb | Cm | Eb | Fm | G | Ab | Eb/G | Fm | Cm/Eb | Db | Ab/C |"
                   "Fm G | Cm")

    a = s.section("le fer", iron_chords, (84, 94))
    a.theme("horns trombones-1", iron, shift=6)
    a.figure("spiccato bite", "C3", drive, shift=-10, length=0.3, accents="0 3 6")
    a.bass("celli basses", "C2", "0 1.5 3", shift=-6, length=1.4)
    a.pad("violas", LOW3, shift=-18)
    a.beat("taiko", TAIKO_C, march, shift=-8)
    a.beat("timpani", None, "7 . . . . . 5 .", shift=-8)
    a.beat("kit", SNARE, "4 . 3 5 . 3 5 .", shift=-26)

    banner = ("C5:2 Eb5:2 | D5:1.5 Eb5:.5 F5:2 | Eb5:3.5 D5:.5 | C5:2 G4:2 | Ab4:1 C5:1 Eb5:2 |"
              "F5:1.5 Eb5:.5 D5:2 | Eb5:2 G5:2 | D5:3 B4:1 | C5:2 F5:1 Ab5:1 | G5:3 Eb5:1 |"
              "F5:2 Db5:1 F5:1 | Eb5:3 C5:1 | Ab4:1 C5:1 F5:2 | Ab5:1.5 G5:.5 F5:2 | G5:4 |"
              "D5:2 B4:2")
    b = s.section("la bannière", "Ab | Bb | Cm | Cm | Ab | Bb | Eb | G | Fm | Cm/Eb | Db | Ab |"
                  "Fm | Db | G | G", (90, 106))
    b.theme("violins", banner, shift=6)
    b.theme("violins2 trumpets", banner, shift=-8, main=False)
    b.counter("horns", "C3", "G4", shift=2)
    b.pad("choir", CHOIR4, shift=-6)
    b.figure("spiccato bite", "C3", drive, shift=-14, length=0.3, accents="0 3 6")
    b.bass("celli basses tuba", "C2", "0 2", shift=-4)
    b.beat("taiko", TAIKO_C, march, shift=-10)
    b.beat("timpani", None, "7 . . 5 . . 5 .", shift=-8)
    b.beat("kit", SNARE, "5 . 3 5 . 3 5 3", shift=-28)
    b.hit("kit", CRASH, 0, 32, level=80)
    b.roll("timpani", "G2", 14, 2, 60, 108)

    c = s.section("l'assaut", "Cm | Cm | Ab | Bb | Cm | Eb | Fm | Gsus4 G", (108, 100))
    c.theme("trombones-1 tuba-2 horns", "C4:3 D4:.5 Eb4:.5 | G4:3 F4:1 | Eb4:2 C4:1 Eb4:1 |"
            "D4:3 Bb3:1 | C4:3 D4:.5 Eb4:.5 | G4:2 Bb4:2 | Ab4:2.5 G4:.5 F4:1 | G4:4", shift=4)
    c.figure("violins", "C5", "0 1 2 1 0 1 2 1", shift=-14, length=0.4,
             accents="0 3 6")
    c.figure("spiccato bite", "C3", drive, shift=-10, length=0.3, accents="0 3 6")
    c.pad("choir", CHOIR4, shift=-4, below=False)
    c.bass("celli basses", "C2", "0 1.5 3", shift=-4, length=1.4)
    c.beat("taiko", TAIKO_C, "9 . . 7 . . 8 5", shift=-8)
    c.beat("timpani", None, "7 . . 5 . . 6 .", shift=-6)
    c.beat("bass_drum", "C2", "7 . . . . . . .", shift=-8)
    c.hit("kit", CRASH, 0, level=88)

    field = s.section(
        "après la bataille", "Cm | Cm | Ab | Fm | Cm | Eb | Fm | Gsus4 G | Ab | Bb | Eb/G | Ab |"
        "Fm | Cm/Eb | Db | G", (46, 50), tempo=0.7)
    field.theme("english_horn", "G4:3 Ab4:.5 G4:.5 | Eb4:2 G4:2 | C5:3 Bb4:.5 Ab4:.5 | Ab4:2 F4:2 |"
                "G4:3 Ab4:.5 Bb4:.5 | Bb4:2 G4:2 | C5:1.5 Bb4:.5 Ab4:1 F4:1 | C5:2 B4:2", shift=12)
    field.theme("violins", "C5:2 Eb5:2 | D5:3 Bb4:1 | G4:2 Bb4:2 | C5:3 Ab4:1 | F4:1 Ab4:1 C5:2 |"
                "Eb5:2 C5:2 | Db5:2 Ab4:2 | G4:4", bar=8, shift=4)
    field.pad("strings", "C3-G3 G3-D4 C4-G4", shift=-8)
    field.pad("voices", LOW3, shift=-10)
    field.bass("basses", "C2", shift=-8)
    field.figure("harp", "C3", "0 . 2 . 3 . 4 .", shift=2, length=3)
    field.beat("timpani", None, "5 . 4 . . . . .", shift=-8, bars=(0, 2, 4, 6, 8, 10, 12, 14))

    rise = s.section("on relève la bannière", "Cm | Cm | Db/C | Db/C | Cm | Cm/Eb | Fm | G",
                     (56, 106))
    rise.beat("taiko", TAIKO_C, march, shift=-4)
    rise.figure("spiccato bite", "C3", drive, shift=-4, length=0.3, accents="0 3 6")
    rise.theme("horns", "r:4 | G3:1 C4:3 | r:4 | Ab3:1 Db4:3 | G3:1 C4:1 Eb4:2 | G4:4 | Ab4:4 |"
               "G4:2 B4:2", shift=0)
    rise.pad("tremolo", LOW3, shift=-6, below=False)
    rise.bass("celli basses", "C2", "0 2", shift=-6)
    rise.roll("timpani", "G2", 6, 2, 40, 110)
    rise.roll("kit", SNARE, 7, 1, 25, 85)

    d = s.section("tutti", iron_chords, (108, 112))
    d.theme("violins trumpets", iron, octave=1, shift=2)
    d.theme("horns violins2", iron, shift=2, main=False)
    d.pad("choir", CHOIR4, shift=-2)
    d.pad("trombones", BRASS3, shift=-8)
    d.figure("spiccato bite", "C3", drive, shift=-12, length=0.3, accents="0 3 6")
    d.figure("violas", "C4", "0 1 2 1 0 1 2 1", shift=-16, length=0.4, accents="0 3 6")
    d.bass("celli basses tuba", "C2", "0 1.5 3", shift=-4, length=1.4)
    d.beat("taiko", TAIKO_C, "9 . . 7 . . 8 5", shift=-10)
    d.beat("timpani", None, "7 . . 5 . . 6 .", shift=-6)
    d.beat("kit", SNARE, "5 . 3 5 . 3 5 3", shift=-28)
    d.beat("bass_drum", "C2", "7 . . . . . . .", shift=-8)
    d.hit("kit", CRASH, 0, 32, 48, level=88)

    end = s.section("victoire amère", "Ab | Bb | Cm | Cm | Db | Db | Cm | C5", (112, 118))
    end.theme("violins trumpets", "Eb5:2 C5:1 Eb5:1 | F5:3 D5:1 | G5:4 | Eb5:2 C5:2 |"
              "F5:3 Db5:1 | Ab5:4 | G5:4 | C5:1.5 r:2.5", shift=2)
    end.counter("horns", "C3", "G4", shift=2)
    end.pad("choir trombones", CHOIR4, shift=-4, legato=0.9)
    end.figure("spiccato bite", "C3", drive, shift=-12, length=0.3, accents="0 3 6")
    end.bass("celli basses tuba", "C2", "0 1.5 3", shift=-4, length=1.4)
    end.beat("taiko", TAIKO_C, "9 . . 7 . . 8 5", shift=-10, bars=range(7))
    end.beat("timpani", None, "7 . . 5 . . 6 .", shift=-6, bars=range(6))
    end.roll("timpani", "C3", 6, 1, 60, 115)
    end.hit("timpani", "C3", 28, level=118)
    end.hit("bass_drum", "C2", 28, level=115)
    end.hit("kit", CRASH, 8, 28, level=90)
    return s


def la_cour_des_roses() -> Score:
    """Cour : danse à trois temps en fa, luth, flûte à bec et clavecin, puis grand bal."""
    s = Score("la_cour_des_roses", "La Cour des roses", 98, 3)
    dance = "0 . 2 3 2 3"

    intro = s.section("prélude", "F | Bb/F | F | C", (50, 56))
    intro.figure("lute", "F2", "0 2 3 4 3 2", shift=8, length=1.5)
    intro.figure("harpsichord", "F4", "2 . 1 . 0 .", shift=0, length=0.9)

    rose = ("A4:1 C5:1.5 Bb4:.5 | G4:2 C5:1 | F5:1 E5:.5 D5:.5 A4:1 | C5:2 A4:1 | D5:1 F5:1 D5:1 |"
            "C5:1.5 Bb4:.5 A4:1 | Bb4:1 A4:.5 G4:.5 D5:1 | C5:2 G4:1 | A4:1 C5:1.5 Bb4:.5 |"
            "G4:1 C5:1 E5:1 | F5:1 E5:.5 D5:.5 F5:1 | D5:1.5 C5:.5 Bb4:1 | G4:1 Bb4:1 D5:1 |"
            "C5:1.5 Bb4:.5 A4:1 | G4:1 A4:.5 Bb4:.5 G4:1 | F4:3")
    rose_chords = ("F | C/E | Dm | Am/C | Bb | F/A | Gm | C | F | C/E | Dm | Bb | Gm | F/C | C |"
                   "F")

    a = s.section("la rose", rose_chords, (54, 60))
    a.theme("recorder", rose, octave=1, shift=6, legato=0.96)
    a.figure("lute", "F2", dance, shift=6, length=1)
    a.bass("pizzicato", "F2", shift=0, length=0.9)
    a.beat("kit", TAMBOURINE, "5 . 3 . 4 .", shift=-14)

    b = s.section("la ronde", rose_chords, (64, 74))
    b.theme("violins", rose, shift=4, legato=0.97)
    b.theme("recorder flute", rose, octave=1, shift=-8, main=False, legato=0.96)
    b.counter("solo_viola", "C4", "A4", shift=0, step=3)
    b.figure("harpsichord", "F3", "0 . 1,2 . 1,2 .", shift=0, length=0.45)
    b.figure("lute", "F2", dance, shift=0, length=1)
    b.bass("celli", "F2", shift=-8, length=2)
    b.pad("violas", LOW3, shift=-16)
    b.beat("kit", TAMBOURINE, "5 . 3 3 4 .", shift=-22)

    thorn = s.section("l'épine", "Dm | A/C# | Dm | Gm | C | F | Bb | A | Dm | C | Bb | F/A | Gm |"
                      "Dm/F | A | Dm", (50, 62), tempo=0.9)
    thorn.theme("oboe", "F4:1.5 G4:.5 A4:1 | E4:2 A4:1 | D5:1.5 C5:.5 A4:1 | Bb4:2 G4:1 |"
                "G4:1.5 A4:.5 Bb4:1 | A4:2 C5:1 | D5:1 C5:.5 Bb4:.5 F4:1 | E4:3 |"
                "F4:1.5 G4:.5 A4:1 | C5:2 G4:1 | D5:1.5 C5:.5 Bb4:1 | A4:2 F4:1 | G4:1 Bb4:1 D5:1 |"
                "F5:1.5 E5:.5 D5:1 | C#5:1.5 D5:.5 E5:1 | D5:3", octave=0, shift=10)
    thorn.counter("solo_cello", "D3", "D4", shift=0, step=3)
    thorn.figure("harp", "D3", "0 1 2 3 2 1", shift=4, length=2)
    thorn.pad("strings", "A3-E4 D4-A4 F4-C5", shift=-14)
    thorn.bass("basses", "D2", shift=-8)

    door = s.section("les portes s'ouvrent", "Bb | Bb | Cm | F", (62, 98))
    door.figure("spiccato bite", "Bb3", "0 1 2 3 2 1", shift=-4, length=0.4, accents="0 3")
    door.theme("trumpets", "r:2 F4:.5 F4:.5 | Bb4:2 F4:.5 F4:.5 | C5:2 Eb5:1 | C5:1 A4:1 F4:1",
               shift=0, legato=0.92)
    door.pad("horns", BRASS3, shift=-8)
    door.bass("celli basses", "Bb1", shift=-4)
    door.roll("timpani", "F2", 2, 2, 35, 95)

    ball = s.section("le grand bal", "Bb | F/A | Gm | Dm/F | Eb | Bb/D | Cm | F | Bb | F/A | Gm |"
                     "D/F# | Eb | Bb/F | F | Bb", (98, 108))
    waltz = ("D5:1.5 Eb5:.5 F5:1 | C5:2 F5:1 | Bb5:1.5 A5:.5 G5:1 | F5:2 D5:1 |"
             "G5:1 F5:.5 Eb5:.5 Bb4:1 | F5:2 D5:1 | C5:1 Eb5:1 G5:1 | F5:3 | D5:1.5 Eb5:.5 F5:1 |"
             "A5:2 F5:1 | Bb5:1.5 A5:.5 G5:1 | F#5:2 D5:1 | G5:1.5 F5:.5 Eb5:1 | D5:1 F5:1 Bb5:1 |"
             "A5:1 C6:1 A5:1 | Bb5:3")
    ball.theme("violins flute", waltz, shift=2)
    ball.theme("violins2 trumpets", waltz, octave=-1, shift=-4, main=False)
    ball.counter("horns", "F3", "Bb4", shift=0, step=3)
    ball.pad("choir", CHOIR4, shift=-10)
    ball.figure("violas", "F3", ". . 1,2 . 1,2 .", shift=-12, length=0.5)
    ball.figure("harpsichord", "F3", "0 . 1,2 . 1,2 .", shift=-8, length=0.45)
    ball.bass("celli basses tuba", "Bb1", shift=-4, length=2)
    ball.beat("timpani", None, "7 . . . 4 .", shift=-10)
    ball.beat("kit", TAMBOURINE, "6 . 4 4 5 .", shift=-24)
    ball.hit("kit", CRASH, 0, 24, level=66)

    link = s.section("les lampes baissent", "Bb | Gm | C | C", (84, 54), slowing=0.88)
    link.theme("clarinet", "D5:1.5 C5:.5 Bb4:1 | G4:1 Bb4:1 D5:1 | C5:1.5 Bb4:.5 G4:1 | E4:3",
               shift=0)
    link.pad("strings", LOW3, shift=-12)
    link.bass("celli", "Bb2", shift=-8)
    link.figure("harp", "Bb2", "0 2 3 4 3 2", shift=0, length=2)

    last = s.section("dernière danse", rose_chords, (54, 46), slowing=0.72)
    last.theme("flute", rose, octave=1, shift=4)
    last.counter("solo_cello", "C3", "C4", shift=2, step=3)
    last.figure("lute", "F2", "0 2 3 4 3 2", shift=6, length=2)
    last.pad("strings", LOW3, shift=-12, below=False)
    last.figure("celesta", "F5", "0 . . . . .", shift=-4, length=2)
    last.hit("harp", "F6", 46, level=52)
    last.hit("harp", "C6", 45.5, level=48)
    return s


def crepuscule() -> Score:
    """Crépuscule : la mineur, lent, voix et cordes graves, un seul grand élan au milieu."""
    s = Score("crepuscule_sur_les_remparts", "Crépuscule sur les remparts", 60, 4)

    intro = s.section("cloches", "A5 | Fmaj7 | A5 | Esus4 E", (36, 48))
    intro.pad("voices", "E3-B3 A3-E4 C4-A4", shift=0)
    intro.bass("basses", "A1", shift=0)
    intro.hit("bells", "A4", 0, 8, level=62)
    intro.hit("bells", "E4", 4, 12, level=54)
    intro.figure("harp", "A3", ". . 2 . 3 . 4 .", shift=6, length=3)

    dusk = ("E4:2 C4:1 D4:1 | C4:3 A3:1 | G4:2 E4:1 C4:1 | D4:3 E4:1 | F4:2.5 E4:.5 D4:1 |"
            "E4:2 C4:1 A3:1 | A3:1 C4:1 F4:1.5 E4:.5 | E4:2 B3:2")
    dusk_chords = "Am | Fmaj7 | C/E | G | Dm | Am/C | F | Esus4 E"
    a = s.section("le guet", dusk_chords, (50, 58))
    a.theme("solo_cello", dusk, shift=12)
    a.pad("strings", LOW3, shift=-8, below=False)
    a.figure("harp", "A2", "0 2 3 4 5 4 3 2", shift=0, length=3)
    a.bass("basses", "A1", shift=-6)

    b = s.section("les feux", "Am | F | C/E | G | Dm | Am/C | Dm E | Am", (62, 78))
    b.theme("violins", "E4:2 C4:1 D4:1 | C4:3 A3:1 | G4:2 E4:1 C4:1 | D4:3 E4:1 |"
            "F4:2.5 E4:.5 D4:1 | E4:2 C4:1 A3:1 | D4:1 F4:1 E4:1 G#3:1 | A3:4", octave=1, shift=6)
    b.counter("horns", "C3", "A4", shift=2)
    b.pad("violas voices", LOW3, shift=-10)
    b.figure("harp", "A2", "0 2 3 4 5 4 3 2", shift=-6, length=3)
    b.bass("celli basses", "A1", shift=-4)

    c = s.section("l'élan", "F | G | C/E | Am | F | C/G | Dm | E", (78, 112))
    glow = ("A4:1 C5:1 F5:2 | G5:3 D5:1 | E5:1.5 F5:.5 G5:2 | A5:3 E5:1 | A5:1.5 G5:.5 F5:2 |"
            "G5:1.5 E5:.5 C5:2 | F5:2 D5:1 F5:1 | E5:2 B4:2")
    c.theme("violins", glow, shift=4)
    c.theme("violins2 trumpets", glow, octave=0, shift=-10, main=False)
    c.counter("horns", "E3", "A4", shift=2)
    c.pad("choir", CHOIR4, shift=-2)
    c.pad("strings trombones", BRASS3, shift=-10)
    c.figure("violas", "C4", "0 1 2 1 0 1 2 1", shift=-16, length=0.5)
    c.bass("celli basses", "A1", "0 2", shift=-2)
    c.roll("timpani", None, 0, 2, 25, 60)
    c.roll("timpani", None, 5, 3, 40, 104)
    c.hit("kit", CRASH, 12, level=60)

    d = s.section("étoiles", "Am | Em | F | G", (52, 48))
    d.theme("flute", "E5:1 A5:2 G5:1 | E5:3 B4:1 | C5:1 F5:2.5 E5:.5 | D5:4", shift=8)
    d.figure("harp", "A3", "0 1 2 3 4 3 2 1", shift=4, length=3)
    d.pad("voices", LOW3, shift=-6)
    d.hit("celesta", "A5", 1, level=50)
    d.hit("celesta", "B5", 5, level=46)
    d.hit("celesta", "C6", 9, level=48)

    e = s.section("la relève", "Am | F | C/E | G | Dm | Am/C | Dm E | F | F | A", (56, 38),
                  slowing=0.75)
    e.theme("solo_cello", "E4:2 C4:1 D4:1 | C4:3 A3:1 | G4:2 E4:1 C4:1 | D4:3 E4:1 |"
            "F4:2.5 E4:.5 D4:1 | E4:2 C4:1 A3:1 | D4:1 F4:1 E4:1 G#3:1 | A3:4 | C4:2.5 B3:.5 A3:1 |"
            "A3:4", shift=10)
    e.counter("english_horn", "E4", "E5", shift=-4, step=4)
    e.pad("strings voices", LOW3, shift=-8, below=False)
    e.figure("harp", "A2", "0 2 3 4 5 4 3 2", shift=2, length=3)
    e.bass("basses", "A1", shift=-8)
    e.hit("bells", "A4", 28, 36, level=56)
    return s


PIECES = (imperium_novum, terra_incognita, pierre_sur_pierre, le_fer_et_la_banniere,
          la_cour_des_roses, crepuscule)
