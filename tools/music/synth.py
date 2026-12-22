"""
Rendu d'une partition par FluidSynth, puis réverbération et mastering.

FluidSynth n'a pas besoin d'être installé : la roue de pygame-ce en contient la bibliothèque.
"""

import ctypes
import ctypes.util
import os
import random
from pathlib import Path

import numpy as np
from scipy import signal

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

RATE = 44100
_TAIL = 5.0  # secondes gardées après la dernière note
_ATTACK, _RELEASE = 34, 38  # réglages de l'enveloppe dans la norme SoundFont
_REFERENCE = -24.0  # niveau auquel chaque instrument est égalisé avant le mixage


def _library() -> str:
    """Chemin de FluidSynth : celui de pygame-ce, sinon celui du système."""
    import pygame
    import pygame.mixer  # charge les bibliothèques dont FluidSynth dépend

    package = Path(pygame.__file__).parent
    for folder in (package.parent / "pygame_ce.libs", package):
        for path in sorted(folder.glob("libfluidsynth*")):
            return str(path)
    found = ctypes.util.find_library("fluidsynth")
    if found is None:
        raise RuntimeError("FluidSynth introuvable, ni dans pygame-ce ni dans le système")
    return found


class Synth:
    """Un synthétiseur chargé avec une banque de sons, sans réverbération ni chorus."""

    def __init__(self, soundfont: str):
        lib = self._lib = ctypes.CDLL(_library())
        pointer = ctypes.c_void_p
        lib.new_fluid_settings.restype = lib.new_fluid_synth.restype = pointer
        lib.fluid_settings_setnum.argtypes = [pointer, ctypes.c_char_p, ctypes.c_double]
        lib.fluid_settings_setint.argtypes = [pointer, ctypes.c_char_p, ctypes.c_int]
        lib.new_fluid_synth.argtypes = lib.fluid_synth_system_reset.argtypes = [pointer]
        lib.fluid_synth_sfload.argtypes = [pointer, ctypes.c_char_p, ctypes.c_int]
        for name, count in (("program_select", 4), ("cc", 3), ("pitch_bend", 2),
                            ("noteon", 3), ("noteoff", 2), ("set_interp_method", 2)):
            getattr(lib, f"fluid_synth_{name}").argtypes = [pointer] + [ctypes.c_int] * count
        lib.fluid_synth_set_gen.argtypes = [pointer, ctypes.c_int, ctypes.c_int, ctypes.c_float]
        lib.fluid_synth_write_float.argtypes = [
            pointer, ctypes.c_int, pointer, ctypes.c_int, ctypes.c_int,
            pointer, ctypes.c_int, ctypes.c_int,
        ]
        settings = lib.new_fluid_settings()
        lib.fluid_settings_setnum(settings, b"synth.sample-rate", float(RATE))
        lib.fluid_settings_setnum(settings, b"synth.gain", 0.4)
        for name in (b"synth.reverb.active", b"synth.chorus.active"):
            lib.fluid_settings_setint(settings, name, 0)
        lib.fluid_settings_setint(settings, b"synth.dynamic-sample-loading", 1)
        # Banque portée par le canal 9 aussi : les percussions se choisissent par leur banque
        self._synth = lib.new_fluid_synth(settings)
        self._font = lib.fluid_synth_sfload(self._synth, str(soundfont).encode(), 1)
        if self._font < 0:
            raise RuntimeError(f"Banque de sons illisible : {soundfont}")
        self._levels = {}

    def play(self, instrument, events, seconds: float, cents=0.0) -> np.ndarray:
        """Joue des événements (instant, genre, a, b) et rend un tableau stéréo."""
        lib, synth, channel = self._lib, self._synth, 0
        lib.fluid_synth_system_reset(synth)
        program = instrument.bank, instrument.program
        if lib.fluid_synth_program_select(synth, channel, self._font, *program) != 0:
            raise ValueError(f"Programme absent de la banque de sons : {program}")
        lib.fluid_synth_set_gen(synth, channel, _ATTACK, instrument.attack)
        lib.fluid_synth_set_gen(synth, channel, _RELEASE, instrument.release)
        lib.fluid_synth_set_interp_method(synth, -1, 7)
        lib.fluid_synth_pitch_bend(synth, channel, 8192 + round(cents / 200 * 8192))
        total = int(seconds * RATE)
        output = np.zeros((total, 2), np.float32)
        done = 0
        for when, kind, a, b in sorted(events) + [(seconds, "end", 0, 0)]:
            target = min(total, int(when * RATE))
            if target > done:
                block = output[done:target]
                address = block.ctypes.data
                lib.fluid_synth_write_float(synth, len(block), address, 0, 2, address, 1, 2)
                done = target
            if kind == "on":
                lib.fluid_synth_noteon(synth, channel, a, b)
            elif kind == "off":
                lib.fluid_synth_noteoff(synth, channel, a)
            elif kind == "cc":
                lib.fluid_synth_cc(synth, channel, a, b)
        return output

    def measure(self, instrument) -> tuple:
        """Volume perçu (dB) d'une note moyenne à la nuance 90, et retard de son attaque (s)."""
        if instrument not in self._levels:
            middle = 38 if instrument.bank == 128 else (instrument.low + instrument.high) // 2
            events = [(0, "cc", 2, 90), (0, "cc", 11, 127)]
            for i, shift in enumerate((-7, 0, 5)):
                value = middle + (0 if instrument.drum else shift)
                events += [(i, "on", value, 90), (i + 0.9, "off", value, 0)]
            power = (weighted(self.play(instrument, events, 3.2)) ** 2).sum(axis=1)
            window = np.convolve(power, np.ones(RATE // 5) / (RATE // 5), "same")
            loud = window[window > window.max() / 20]
            short = np.convolve(power, np.ones(RATE // 50) / (RATE // 50), "same")
            starts = [short[i * RATE:i * RATE + RATE * 9 // 10] for i in range(3)]
            delay = np.mean([np.argmax(part > part.max() / 4) for part in starts]) / RATE
            self._levels[instrument] = 10 * np.log10(loud.mean() + 1e-12), delay
        return self._levels[instrument]


# --- Traitement du signal ---


def weighted(sound: np.ndarray) -> np.ndarray:
    """Pondération K : graves atténués et aigus renforcés, comme l'oreille."""
    shelf = signal.lfilter([1.53512, -2.69170, 1.19839], [1, -1.69066, 0.73248], sound, axis=0)
    return signal.lfilter([1, -2, 1], [1, -1.99005, 0.99007], shelf, axis=0)


def hall(seconds=2.6, seed=7) -> np.ndarray:
    """Réponse d'une grande salle : premiers échos, puis traîne dont les aigus meurent plus vite."""
    rng = np.random.default_rng(seed)
    count = int(seconds * RATE)
    time = np.arange(count) / RATE
    tail = np.zeros((count, 2))
    bands = ((60, 250, 2.3), (250, 1000, 2.2), (1000, 3500, 1.7), (3500, 9000, 0.9))
    for low, high, decay in bands:
        sos = signal.butter(2, (low, high), "band", fs=RATE, output="sos")
        noise = rng.standard_normal((count, 2)) + 0.7 * rng.standard_normal((count, 1))
        noise = signal.sosfilt(sos, noise, axis=0)
        noise /= np.sqrt((noise**2).mean())
        weight = 1.0 if low < 1000 else 0.55 if low < 3500 else 0.25
        tail += weight * noise * np.exp(-6.9 * time / decay)[:, None]
    tail *= np.clip(time / 0.03, 0, 1)[:, None]
    response = np.zeros((count + int(0.02 * RATE), 2))
    response[-count:] = tail / np.sqrt((tail**2).sum(axis=0))
    for delay in rng.uniform(0.008, 0.07, 14):
        response[int(delay * RATE), rng.integers(2)] += rng.choice((-1, 1)) * 0.12 * (1 - 9 * delay)
    return response


def _limit(sound: np.ndarray, ceiling: float) -> np.ndarray:
    """Limiteur à anticipation : baisse le gain avant les crêtes, sans écrêter."""
    peak = np.abs(signal.resample_poly(sound, 4, 1, axis=0)).max(axis=1)
    peak = peak[: len(sound) * 4].reshape(-1, 4).max(axis=1)
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    width = int(0.006 * RATE)
    from scipy.ndimage import minimum_filter1d, uniform_filter1d

    gain = uniform_filter1d(minimum_filter1d(need, 2 * width + 1), width)
    return sound * gain[:, None]


def _compress(sound: np.ndarray, threshold=-21.0, ratio=2.0) -> np.ndarray:
    """Compression lente et douce : resserre les tutti sans pomper."""
    power = signal.lfilter([1 / (0.25 * RATE)], [1, 1 / (0.25 * RATE) - 1],
                           (weighted(sound) ** 2).sum(axis=1))
    level = 10 * np.log10(np.maximum(power, 1e-9))
    over = np.maximum(0, level - threshold)
    return sound * (10 ** (-over * (1 - 1 / ratio) / 20))[:, None]


def loudness(sound: np.ndarray) -> float:
    """Volume intégré approché (LUFS), avec les deux seuils de la norme BS.1770."""
    block = int(0.4 * RATE)
    power = (weighted(sound) ** 2).sum(axis=1)
    count = len(power) // (block // 4) - 3
    sums = np.concatenate([[0], np.cumsum(power)])
    starts = np.arange(count) * (block // 4)
    means = (sums[starts + block] - sums[starts]) / block
    levels = -0.691 + 10 * np.log10(means + 1e-12)
    means = means[levels > -70]
    relative = -0.691 + 10 * np.log10(means.mean()) - 10
    return -0.691 + 10 * np.log10(means[-0.691 + 10 * np.log10(means) > relative].mean())


def master(sound: np.ndarray, target: float) -> np.ndarray:
    """Coupe l'infra-grave, resserre un peu, puis règle le volume et les crêtes."""
    sos = signal.butter(2, 32, "high", fs=RATE, output="sos")
    sound = signal.sosfilt(sos, sound, axis=0)
    side = (sound[:, 0] - sound[:, 1]) / 2  # les graves restent au centre
    low = signal.sosfiltfilt(signal.butter(1, 140, fs=RATE, output="sos"), side)
    sound = sound - np.stack([low, -low], axis=1)
    sound = sound * 10 ** ((-20 - loudness(sound)) / 20)
    sound = _compress(sound)
    for _ in range(2):
        sound = _limit(sound * 10 ** ((target - loudness(sound)) / 20), 10 ** (-1.5 / 20))
    return sound


# --- Partition ---


def _events(part, clock, rng, spread: float, lead: float) -> list:
    """Événements d'une partie : notes un peu irrégulières, et courbe de nuance.

    Args:
        lead: avance donnée aux notes, pour qu'une attaque lente s'entende en mesure
    """
    events = [(0.0, "cc", 11, 127), (0.0, "cc", 2, 60)]
    ends = {}
    for note in sorted(part.notes):
        start = max(0.0, clock(note.start) - lead + rng.gauss(0, spread))
        stop = max(start + 0.06, clock(note.start + note.length) - lead / 2)
        previous = ends.get(note.pitch)
        if previous is not None and events[previous][0] >= start - 0.012:
            events[previous] = (start - 0.012, *events[previous][1:])  # libérer avant de rejouer
        events.append((start, "on", note.pitch, note.velocity))
        ends[note.pitch] = len(events)
        events.append((stop, "off", note.pitch, 0))
    last = None
    for beat, value in sorted(part.curve):
        value = round(value)
        if value != last:
            events.append((clock(beat) - 0.015, "cc", 2, value))
            last = value
    return [(max(0.0, when), *rest) for when, *rest in events]


def _place(sound: np.ndarray, pan: float, gain: float) -> np.ndarray:
    """Place un son dans l'espace, à puissance constante."""
    angle = (pan + 1) * np.pi / 4
    sides = np.array([np.cos(angle), np.sin(angle)]) * np.sqrt(2) * 10 ** (gain / 20)
    return sound * sides.astype(np.float32)


def render(synth: Synth, score, target=-18.0, observe=None) -> np.ndarray:
    """Rend un morceau entier, prêt à être encodé.

    Args:
        observe: appelée avec le nom et le son de chaque partie, pour contrôler le mixage
    """
    clock = score.clock()
    seconds = clock(score.end) + _TAIL
    size = int(seconds * RATE)
    dry, wet = np.zeros((size, 2), np.float32), np.zeros((size, 2), np.float32)
    for name in sorted(score.parts):
        part = score.parts[name]
        instrument = part.instrument
        level, delay = synth.measure(instrument)
        gain = instrument.gain + _REFERENCE - level
        # Un pupitre : deux prises un peu décalées et désaccordées, de part et d'autre
        takes = ((-0.2, -4, 0.01), (0.2, 4, 0.01)) if instrument.section else ((0, 0, 0.006),)
        heard = 0
        for i, (side, cents, spread) in enumerate(takes):
            rng = random.Random(f"{score.name}/{name}/{i}")
            events = _events(part, clock, rng, spread, min(0.12, 0.7 * delay))
            sound = synth.play(instrument, events, seconds, cents)
            pan = max(-1.0, min(1.0, instrument.pan + side))
            sound = _place(sound, pan, gain - (3 if len(takes) > 1 else 0))
            dry += sound * (1 - 0.5 * instrument.depth)
            wet += sound * instrument.depth
            heard = heard + sound
        if observe:
            observe(name, heard)
    room = signal.oaconvolve(wet, hall(), axes=0)[:size]
    mix = dry + 0.9 * room
    fade = int(1.5 * RATE)
    mix[-fade:] *= np.linspace(1, 0, fade)[:, None] ** 2
    return master(mix, target)
