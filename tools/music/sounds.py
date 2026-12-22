"""
Sons courts du jeu : bruits synthétisés et petites phrases d'orchestre.

Chaque fonction de SOUNDS rend un son stéréo ; ses variantes ne changent que la graine `rng`.
Le ton suit celui des animations : discret, et volontiers comique pour les malheurs des unités.
"""

import numpy as np
from scipy import signal

from tools.music.instruments import CRASH, INSTRUMENTS
from tools.music.score import Score
from tools.music.synth import RATE, hall, render, weighted

# Niveau perçu du passage le plus fort de chaque famille, en dB
UI, MOVE, FIGHT, PHRASE = -25, -26, -19, -18


# --- Briques ---


def _time(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * RATE)) / RATE


def _decay(seconds: float, length: float, attack=0.002) -> np.ndarray:
    """Enveloppe qui s'éteint : `seconds` pour perdre 60 dB."""
    time = _time(length)
    return np.minimum(1, time / attack) * np.exp(-6.9 * time / seconds) * np.clip(
        (length - time) / 0.01, 0, 1)


def _sweep(start: float, end: float, length: float, curve=1.0, wobble=0.0) -> np.ndarray:
    """Sinusoïde qui glisse d'une fréquence à l'autre."""
    time = _time(length)
    pitch = start * (end / start) ** ((time / length) ** curve)
    pitch *= 1 + wobble * np.sin(2 * np.pi * 7 * time)
    return np.sin(2 * np.pi * np.cumsum(pitch) / RATE)


def _noise(rng, low: float, high: float, length: float) -> np.ndarray:
    """Bruit limité à une bande de fréquences, d'amplitude voisine de 1."""
    sos = signal.butter(2, (low, high), "band", fs=RATE, output="sos")
    sound = signal.sosfilt(sos, rng.standard_normal(int(length * RATE) + 2000))[2000:]
    return sound / (3 * sound.std())


def _knock(rng, pitch: float, seconds: float, partials=(1, 2.76, 5.4)) -> np.ndarray:
    """Coup sur un objet : quelques modes désaccordés et un claquement."""
    length = max(0.05, seconds)
    sound = 0.3 * _noise(rng, 1500, 6000, length) * _decay(0.02, length, 0.0005)
    for i, ratio in enumerate(partials):
        ring = np.sin(2 * np.pi * pitch * ratio * _time(length))
        sound += ring * _decay(seconds / (1 + 0.6 * i), length, 0.0005) / (1 + i)
    return sound


def _mix(*layers) -> np.ndarray:
    """Additionne des sons : (instant, volume, son)."""
    size = max(int(at * RATE) + len(sound) for at, _, sound in layers)
    output = np.zeros(size)
    for at, gain, sound in layers:
        begin = int(at * RATE)
        output[begin:begin + len(sound)] += gain * sound
    return output


def _phrase(synth, seconds: float, *parts) -> np.ndarray:
    """Courte phrase d'orchestre : (instrument, volume, [(instant, durée, note, force)])."""
    size = int(seconds * RATE)
    output = np.zeros((size, 2))
    for name, gain, notes in parts:
        instrument = INSTRUMENTS[name]
        events = [(0.0, "cc", 11, 127), (0.0, "cc", 2, 95)]
        for at, length, value, force in notes:
            events += [(at, "on", value, force), (at + length, "off", value, 0)]
        sound = synth.play(instrument, events, seconds)
        output += sound * 10 ** ((gain - 24 - synth.measure(instrument)[0]) / 20)
    room = signal.oaconvolve(output, hall(1.2), axes=0)[:size]
    output = output + 0.25 * room
    fade = int(0.25 * RATE)
    output[-fade:] *= np.linspace(1, 0, fade)[:, None]
    return output


# --- Interface ---


def click(synth, rng):
    return _knock(rng, 620, 0.045) * 0.6


def refuse(synth, rng):
    thud = _sweep(170, 120, 0.09) * _decay(0.12, 0.09)
    return _mix((0, 1, thud), (0.11, 0.8, thud))


def end_turn(synth, rng):
    return _phrase(synth, 1.3, ("harp", 0, [(0, 1, 62, 80), (0.09, 1, 69, 85), (0.18, 1, 74, 80)]),
                   ("taiko", -2, [(0, 0.4, 45, 60)]))


def notify(synth, rng):
    return _phrase(synth, 1.1, ("celesta", 0, [(0, 0.8, 81, 70), (0.12, 0.8, 86, 74)]))


def danger(synth, rng):
    return _phrase(synth, 1.5, ("timpani", 0, [(0, 0.6, 45, 85), (0.2, 0.8, 45, 65)]),
                   ("horns", -2, [(0, 0.35, 53, 90), (0.38, 0.6, 52, 80)]))


def research(synth, rng):
    run = [62, 66, 69, 74, 78, 81, 86]
    return _phrase(synth, 2.0, ("harp", 0, [(0.055 * i, 1, p, 72 + 3 * i)
                                            for i, p in enumerate(run)]),
                   ("celesta", -3, [(0.4, 1.2, 90, 70), (0.4, 1.2, 93, 60)]))


def coins(synth, rng):
    ring = (1, 2.41, 4.1)
    return _mix((0, 0.7, _knock(rng, 1900, 0.22, ring)), (0.07, 0.6, _knock(rng, 2250, 0.28, ring)))


# --- Déplacements ---


def step(synth, rng):
    thud = _sweep(rng.uniform(120, 150), 70, 0.08) * _decay(0.09, 0.08)
    grass = _noise(rng, 500, 2600, 0.07) * _decay(0.06, 0.07, 0.008)
    return _mix((0, 0.9, thud), (0.005, 0.5, grass))


def gallop(synth, rng):
    """Une noix de coco, trois temps."""
    clops = [(at, gain, _knock(rng, pitch * rng.uniform(0.96, 1.04), 0.05, (1, 1.9)))
             for at, gain, pitch in ((0, 0.7, 760), (0.07, 0.6, 690), (0.14, 1, 560))]
    return _mix(*clops)


def rattle(synth, rng):
    knocks = [(i * 0.065, rng.uniform(0.5, 1), _knock(rng, rng.uniform(240, 330), 0.05))
              for i in range(4)]
    squeak = _sweep(880, 1150, 0.16, wobble=0.05) * _decay(0.4, 0.16, 0.03)
    return _mix(*knocks, (0.03, 0.12, squeak))


def tumble(synth, rng):
    hops = [(i * 0.09, 0.8 - 0.15 * i, _sweep(330, 520, 0.08) * _decay(0.12, 0.08, 0.004))
            for i in range(3)]
    return _mix(*hops)


def splash(synth, rng):
    water = _noise(rng, 500, 3500, 0.32) * _decay(0.35, 0.32, 0.03)
    drops = [(rng.uniform(0.02, 0.2), 0.35, _bubble(rng)) for _ in range(4)]
    return _mix((0, 0.7, water), *drops)


def _bubble(rng):
    low = rng.uniform(380, 700)
    return _sweep(low, low * 1.9, 0.055) * _decay(0.07, 0.055, 0.004)


def flight(synth, rng):
    length = 0.6
    swell = np.sin(np.pi * _time(length) / length) ** 1.5
    engine = np.sign(_sweep(92, 118, length)) * (0.6 + 0.4 * _sweep(22, 27, length))
    engine = signal.sosfilt(signal.butter(2, 700, fs=RATE, output="sos"), engine)
    return (0.45 * engine + 0.7 * _noise(rng, 500, 2500, length)) * swell


# --- Combat ---


def arrow(synth, rng):
    twang = _sweep(420, 210, 0.16, wobble=0.04) * _decay(0.16, 0.16, 0.001)
    wind = _noise(rng, 1800, 6000, 0.2) * np.sin(np.pi * _time(0.2) / 0.2) ** 2
    return _mix((0, 0.6, twang), (0.02, 0.5, wind))


def cannon(synth, rng):
    length = 0.7
    body = _sweep(130, 42, length, 0.5) * _decay(0.55, length)
    blast = _noise(rng, 60, 900, length) * _decay(0.45, length, 0.001)
    return _mix((0, 1, body), (0, 0.9, blast))


def bomb(synth, rng):
    return _sweep(1500, 620, 0.34, wobble=0.01) * _decay(1.5, 0.34, 0.04) * 0.6


def hit(synth, rng):
    slap = _noise(rng, 300, 2600, 0.09) * _decay(0.07, 0.09, 0.0008)
    thump = _sweep(190, 80, 0.14) * _decay(0.16, 0.14)
    clang = _knock(rng, rng.uniform(1250, 1500), 0.16, (1, 1.51, 2.63, 3.9))
    return _mix((0, 1, slap), (0, 0.9, thump), (0.004, 0.22, clang))


def thunk(synth, rng):
    return _mix((0, 0.9, _knock(rng, rng.uniform(300, 350), 0.08)),
                (0.01, 0.25, _sweep(95, 80, 0.16, wobble=0.2) * _decay(0.2, 0.16)))


def boom(synth, rng):
    length = 0.9
    body = _sweep(100, 34, length, 0.5) * _decay(0.8, length)
    blast = _noise(rng, 50, 1300, length) * _decay(0.6, length, 0.002)
    return _mix((0, 1, body), (0, 0.8, blast))


def death(synth, rng):
    """Sifflet à coulisse, puis « poc »."""
    top = rng.uniform(1050, 1250)
    fall = _sweep(top, top / 3.2, 0.42, 1.4, wobble=0.012) * _decay(2.5, 0.42, 0.02)
    pop = _sweep(260, 620, 0.05) * _decay(0.07, 0.05)
    return _mix((0, 0.45, fall), (0.44, 0.9, pop))


def crash(synth, rng):
    fall = _sweep(900, 180, 0.5, 1.3, wobble=0.05) * _decay(3, 0.5, 0.02)
    debris = [(0.52 + 0.06 * i, 0.6 - 0.1 * i, _knock(rng, rng.uniform(350, 900), 0.1))
              for i in range(5)]
    return _mix((0, 0.4, fall), (0.5, 0.9, boom(synth, rng)[: int(0.5 * RATE)]), *debris)


def sink(synth, rng):
    glugs = []
    for i in range(6):
        pitch = 420 * 0.86**i
        glugs.append((0.09 * i, 0.9 - 0.1 * i,
                      _sweep(pitch, pitch * 1.6, 0.08) * _decay(0.12, 0.08, 0.006)))
    return _mix((0, 0.4, splash(synth, rng)), *glugs)


# --- Royaume ---


def recruit(synth, rng):
    pop = _sweep(240, 640, 0.07) * _decay(0.09, 0.07)
    notes = _phrase(synth, 0.8, ("pizzicato", 0, [(0, 0.2, 62, 90), (0.1, 0.3, 69, 95)]))
    return notes + 0.05 * np.pad(pop, (0, len(notes) - len(pop)))[:, None]


def build(synth, rng):
    """Trois coups de marteau."""
    ring = (1, 2.76, 4.9, 7.1)
    return _mix(*((0.17 * i, gain, _mix((0, 0.5, _knock(rng, 980, 0.2, ring)),
                                        (0, 0.6, _knock(rng, 210, 0.07))))
                  for i, gain in enumerate((0.7, 0.6, 1))))


def found(synth, rng):
    return _phrase(
        synth, 2.8,
        ("horns", 0, [(0, 0.2, 57, 90), (0.22, 0.2, 62, 95), (0.44, 1.3, 66, 100),
                      (0.44, 1.3, 62, 90)]),
        ("trumpets", -4, [(0.44, 1.3, 74, 90), (0.44, 1.3, 69, 85)]),
        ("timpani", -2, [(0.44, 1, 50, 95)]),
        ("bells", -4, [(0.7, 1.6, 74, 80), (1.0, 1.6, 78, 70)]),
    )


def capture(synth, rng):
    return _phrase(
        synth, 2.4,
        ("trumpets", 0, [(0, 0.1, 62, 95), (0.13, 0.1, 62, 95), (0.26, 0.24, 69, 100),
                         (0.52, 1.0, 74, 105), (0.52, 1.0, 69, 95)]),
        ("trombones", -3, [(0.52, 1.0, 50, 100), (0.52, 1.0, 57, 95)]),
        ("taiko", 0, [(0, 0.2, 45, 80), (0.26, 0.2, 45, 85), (0.52, 0.6, 45, 110)]),
        ("kit", -2, [(0.52, 1.5, CRASH, 80)]),
    )


def city_lost(synth, rng):
    return _phrase(
        synth, 2.6,
        ("trombones", 0, [(0, 0.4, 57, 95), (0.42, 0.4, 53, 90), (0.84, 1.1, 50, 90),
                          (0.84, 1.1, 45, 85)]),
        ("timpani", 0, [(0, 0.4, 45, 90), (0.84, 1.2, 38, 105)]),
    )


def victory(synth, rng):
    score = Score("victory", "Victoire", 92, 4)
    end = score.section("victoire", "D | G A | D", (92, 104), slowing=0.9)
    end.theme("trumpets violins", "D4:1.5 E4:.5 F#4:1 A4:1 | B4:1 G4:1 A4:1 C#5:1 | D5:4", shift=4)
    end.pad("choir horns", "A2-E3 D3-B3 A3-E4 D4-B4", shift=-6)
    end.bass("celli basses tuba", "D2", shift=-2)
    end.beat("timpani", None, "7 . . 5 6 . 5 6", shift=-4, bars=(0, 1))
    end.roll("timpani", "D3", 2, 0.7, 60, 105)
    end.hit("kit", CRASH, 0, 8, level=90)
    end.hit("bells", "D5", 8, level=80)
    return render(synth, score)


def defeat(synth, rng):
    score = Score("defeat", "Défaite", 66, 4)
    end = score.section("défaite", "Dm | Gm A | D5", (74, 50), slowing=0.8)
    end.theme("solo_cello english_horn", "D4:1.5 E4:.5 F4:1 D4:1 | Bb3:2 C#4:2 | D4:4", shift=8)
    end.pad("strings voices", "A2-E3 D3-B3 A3-E4", shift=-6, below=False)
    end.bass("basses celli", "D2", shift=-4)
    end.hit("timpani", "D2", 0, 8, level=70)
    end.hit("bells", "A4", 8, level=50)
    return render(synth, score)


# nom : (fonction, niveau, nombre de variantes)
SOUNDS = {
    "click": (click, UI, 1), "refuse": (refuse, UI, 1), "end_turn": (end_turn, UI + 3, 1),
    "notify": (notify, UI + 1, 1), "danger": (danger, PHRASE - 2, 1),
    "research": (research, PHRASE - 2, 1), "coins": (coins, UI, 1),
    "step": (step, MOVE, 3), "gallop": (gallop, MOVE, 2), "rattle": (rattle, MOVE, 2),
    "tumble": (tumble, MOVE, 1), "splash": (splash, MOVE, 2), "flight": (flight, MOVE, 1),
    "arrow": (arrow, FIGHT - 4, 2), "cannon": (cannon, FIGHT, 2), "bomb": (bomb, FIGHT - 6, 1),
    "hit": (hit, FIGHT, 3), "thunk": (thunk, FIGHT - 2, 2), "boom": (boom, FIGHT + 1, 2),
    "death": (death, FIGHT - 4, 3), "crash": (crash, FIGHT - 2, 1), "sink": (sink, FIGHT - 4, 2),
    "recruit": (recruit, PHRASE - 4, 1), "build": (build, FIGHT - 5, 1),
    "found": (found, PHRASE, 1), "capture": (capture, PHRASE, 1),
    "city_lost": (city_lost, PHRASE, 1),
    "victory": (victory, PHRASE + 3, 1), "defeat": (defeat, PHRASE + 2, 1),
}


def finish(sound: np.ndarray, level: float) -> np.ndarray:
    """Met un son au niveau perçu voulu, sans dépasser -2 dB en crête."""
    if sound.ndim == 1:
        sound = np.repeat(sound[:, None], 2, axis=1)
    power = (weighted(sound) ** 2).sum(axis=1)
    window = np.convolve(power, np.ones(RATE // 10) / (RATE // 10), "same")
    gain = 10 ** ((level - 10 * np.log10(window.max() + 1e-12)) / 20)
    return sound * min(gain, 10 ** (-2 / 20) / np.abs(sound).max())


def make(synth, name: str) -> list:
    """Variantes d'un son, prêtes à être encodées."""
    function, level, count = SOUNDS[name]
    seed = sum(map(ord, name))
    return [finish(function(synth, np.random.default_rng((seed, i))), level) for i in range(count)]
