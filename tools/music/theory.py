"""Hauteurs, accords et conduite des voix. Les hauteurs sont des numéros MIDI (do central : 60)."""

import itertools
import re
from typing import NamedTuple, Optional

_STEPS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_ACCIDENTALS = {"": 0, "#": 1, "b": -1}
_NAMES = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
_QUALITIES = {
    "": (0, 4, 7), "m": (0, 3, 7), "5": (0, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10),
    "maj7": (0, 4, 7, 11), "sus4": (0, 5, 7), "sus2": (0, 2, 7), "add9": (0, 4, 7, 2),
    "madd9": (0, 3, 7, 2),
}


class Chord(NamedTuple):
    """Accord : classes de hauteurs (fondamentale en premier) et basse."""

    name: str
    tones: tuple
    bass: int


def pitch(name: str) -> int:
    """Hauteur d'une note écrite « F#4 »."""
    letter, accidental, octave = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name).groups()
    return 12 * (int(octave) + 1) + _STEPS[letter] + _ACCIDENTALS[accidental]


def pitch_name(value: int) -> str:
    return f"{_NAMES[value % 12]}{value // 12 - 1}"


def chord(name: str) -> Chord:
    """Accord écrit « Bbmaj7 » ou « Dm/F »."""
    root, accidental, quality, low, low_accidental = re.fullmatch(
        r"([A-G])([#b]?)([a-z0-9]*)(?:/([A-G])([#b]?))?", name
    ).groups()
    base = (_STEPS[root] + _ACCIDENTALS[accidental]) % 12
    bass = base if low is None else (_STEPS[low] + _ACCIDENTALS[low_accidental]) % 12
    return Chord(name, tuple((base + step) % 12 for step in _QUALITIES[quality]), bass)


def nearest(pitch_class: int, around: int) -> int:
    """Hauteur de cette classe la plus proche de `around`."""
    return around + (pitch_class - around + 6) % 12 - 6


def ladder(harmony: Chord, low: int, count: int) -> list:
    """Les `count` premières notes de l'accord à partir de `low`, en montant."""
    tones = [p for p in range(low, low + 12 * count + 12) if p % 12 in harmony.tones]
    return tones[:count]


def _voicings(harmony: Chord, ranges) -> list:
    """Dispositions possibles de l'accord, une note par voix, de bas en haut."""
    choices = [[p for p in range(low, high + 1) if p % 12 in harmony.tones]
               for low, high in ranges]
    needed = set(harmony.tones[:2])  # fondamentale et tierce (ou quinte à vide)
    if len(ranges) > 3:
        needed = set(harmony.tones)
    found = []
    for voicing in itertools.product(*choices):
        if all(0 < b - a <= 12 for a, b in zip(voicing, voicing[1:])):
            if needed <= {p % 12 for p in voicing}:
                found.append(voicing)
    return found


def _step_cost(before, after) -> float:
    """Coût d'un enchaînement : mouvements amples, quintes et octaves parallèles."""
    cost = sum(abs(b - a) + (4 if abs(b - a) > 4 else 0) for a, b in zip(before, after))
    for i, j in itertools.combinations(range(len(before)), 2):
        gap = (before[j] - before[i]) % 12
        if gap in (0, 7) and gap == (after[j] - after[i]) % 12 and before[i] != after[i]:
            cost += 14
    return cost


def _rest_cost(harmony: Chord, voicing, ceiling: Optional[int]) -> float:
    third = harmony.tones[1]
    cost = 3.0 * (sum(p % 12 == third for p in voicing) > 1)
    cost += sum(2 for a, b in zip(voicing, voicing[1:]) if b - a < 3 or a < 48 and b - a < 5)
    if ceiling is not None:  # laisser la mélodie au-dessus
        cost += 3 * max(0, voicing[-1] - ceiling)
    return cost


def lead_voices(harmonies, ranges, ceilings=None) -> list:
    """Dispositions successives qui bougent le moins, sans parallèles si possible."""
    ceilings = ceilings or [None] * len(harmonies)
    paths = None
    for harmony, ceiling in zip(harmonies, ceilings):
        options = _voicings(harmony, ranges)
        if not options:
            raise ValueError(f"Aucune disposition de {harmony.name} dans ces tessitures")
        if paths is None:
            paths = {v: (_rest_cost(harmony, v, ceiling), (v,)) for v in options}
            continue
        following = {}
        for voicing in options:
            cost, path = min(
                (cost + _step_cost(before, voicing), path)
                for before, (cost, path) in paths.items()
            )
            following[voicing] = cost + _rest_cost(harmony, voicing, ceiling), path + (voicing,)
        # Garder les meilleures suffit et borne le calcul
        paths = dict(sorted(following.items(), key=lambda item: item[1])[:60])
    return list(min(paths.values())[1])
