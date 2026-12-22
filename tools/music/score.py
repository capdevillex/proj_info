"""
Écriture d'une partition : sections, thèmes, accompagnements et nuances.

Les durées sont en temps (noires). Un thème s'écrit « D4:1.5 E4:.5 | F4:4 » : une note garde la
durée précédente si elle n'en donne pas, « r » est un silence, et chaque mesure est vérifiée.
Une harmonie s'écrit « Dm | Bb C | F » : les accords d'une mesure se la partagent également.
Les nuances vont de 0 à 127 ; un couple (début, fin) décrit un crescendo ou un diminuendo.
"""

import math
import random
from typing import NamedTuple

from tools.music.instruments import INSTRUMENTS
from tools.music.theory import chord, ladder, lead_voices, nearest, pitch


_QUIET, _RANGE = 28, 0.7


class Note(NamedTuple):
    """Note d'une partie : début et durée en temps."""

    start: float
    length: float
    pitch: int
    velocity: int


class Part:
    """Partie d'un instrument : ses notes et sa courbe de nuance."""

    def __init__(self, name: str):
        self.name = name
        self.instrument = INSTRUMENTS[name.split(".")[0]]
        self.notes = []
        self.curve = []  # (temps, nuance)


class Harmony(NamedTuple):
    start: float
    length: float
    chord: object


class Score:
    """Un morceau : ses sections à la suite, ses parties et son tempo."""

    def __init__(self, name: str, title: str, tempo: float, meter: float):
        self.name, self.title, self.tempo, self.meter = name, title, tempo, meter
        self.parts = {}
        self.sections = []
        self.tempos = []  # (temps, noires par minute), reliés par des droites
        self.random = random.Random(name)
        self.end = 0.0

    def part(self, name: str) -> Part:
        return self.parts.setdefault(name, Part(name))

    def section(self, name: str, harmony: str, dyn, tempo=1.0, slowing=None) -> "Section":
        """Ouvre une section.

        Args:
            tempo: facteur du tempo du morceau
            slowing: facteur atteint à la fin de la section, pour un ralenti
        """
        section = Section(self, name, self.end, harmony, dyn)
        self.sections.append(section)
        self.end = section.end
        speed = self.tempo * tempo
        self.tempos.append((section.start, speed))
        if slowing is None:
            self.tempos.append((section.end, speed))
        else:
            hold = max(section.start, section.end - 3 * self.meter)
            self.tempos += [(hold, speed), (section.end, speed * slowing)]
        return section

    def clock(self, step=1 / 16):
        """Fonction donnant l'instant en secondes d'un temps de la partition."""
        times, now, count = [0.0], 0.0, int(math.ceil((self.end + 8) / step))
        for i in range(count):
            now += step * 60 / self._tempo_at((i + 0.5) * step)
            times.append(now)

        def at(beat: float) -> float:
            index = min(max(beat, 0) / step, count - 1)
            i = int(index)
            return times[i] + (times[i + 1] - times[i]) * (index - i)

        return at

    def _tempo_at(self, beat: float) -> float:
        points = self.tempos
        for (a, low), (b, high) in zip(points, points[1:]):
            if a <= beat < b:
                return low + (high - low) * (beat - a) / (b - a)
        return points[-1][1]

    @property
    def duration(self) -> float:
        """Durée écrite en secondes, sans la résonance finale."""
        return self.clock()(self.end)


class Section:
    """Passage d'un morceau : une harmonie, et ce que chaque partie en fait."""

    def __init__(self, score: Score, name: str, start: float, harmony: str, dyn):
        self.score, self.name, self.start = score, name, start
        low, high = dyn if isinstance(dyn, tuple) else (dyn, dyn)
        # Écart resserré : le calme d'une musique de fond doit rester audible
        self.dyn = _QUIET + _RANGE * low, _QUIET + _RANGE * high
        self.harmony = []
        meter = score.meter
        for i, bar in enumerate(harmony.split("|")):
            names = bar.split()
            size = meter / len(names)
            self.harmony += [Harmony(start + i * meter + j * size, size, chord(name))
                             for j, name in enumerate(names)]
        self.bars = i + 1
        self.end = start + self.bars * meter
        self.tune = []  # mélodie principale, que les accompagnements laissent au-dessus

    # --- Nuances ---

    def _level(self, beat: float, shift: float) -> float:
        low, high = self.dyn
        return low + (high - low) * (beat - self.start) / (self.end - self.start) + shift

    def _shape(self, part: Part, shift: float, first: float, last: float, arch: float = 0.0,
               extra=None) -> None:
        """Écrit la courbe de nuance d'une partie, avec une respiration par phrase de 4 mesures."""
        phrase, beat = 4 * self.score.meter, first
        while beat < last:
            swell = arch * math.sin(math.pi * ((beat - self.start) % phrase) / phrase)
            value = self._level(beat, shift) + swell + (extra(beat) if extra else 0)
            part.curve.append((beat, min(127, max(1, value))))
            beat += 0.25

    def _add(self, part: Part, start, length, value, shift=0.0, accent=0.0) -> None:
        velocity = self._level(start, shift) + accent + self.score.random.uniform(-3, 3)
        part.notes.append(Note(start, length, value, int(min(127, max(8, velocity)))))

    # --- Thèmes ---

    def theme(self, names: str, text: str, octave=0, shift=0.0, bar=0, legato=1.03,
              main=True) -> list:
        """Joue une mélodie écrite, à l'unisson des parties nommées (« flute violins+1 »)."""
        notes, beat = [], self.start + bar * self.score.meter
        length = 1.0
        for i, measure in enumerate(text.split("|")):
            begin = beat
            for token in measure.split():
                name, _, size = token.partition(":")
                length = float(size) if size else length
                if name != "r":
                    notes.append((beat, length, pitch(name) + 12 * octave))
                beat += length
            if abs(beat - begin - self.score.meter) > 1e-6:
                raise ValueError(f"{self.score.name}, {self.name}, mesure {i + 1} : {measure}")
        if beat > self.end + 1e-6:
            raise ValueError(f"{self.score.name}, {self.name} : thème trop long")
        if main:
            self.tune += notes
        middle = sum(p for _, _, p in notes) / len(notes)
        spans = [(start, start + size, p) for start, size, p in notes]

        def contour(at):  # les notes hautes un peu plus soutenues, les tenues s'enflent
            for start, stop, value in spans:
                if start <= at < stop:
                    swell = 5 * math.sin(math.pi * (at - start) / (stop - start))
                    return 0.7 * (value - middle) + (swell if stop - start >= 2 else 0)
            return 0

        for name in names.split():
            name, plus, up = name.partition("+")
            name, minus, down = name.partition("-") if not plus else (name, "", "")
            offset = 12 * (int(up or 0) - int(down or 0))
            part = self.score.part(name)
            for start, size, value in notes:
                strong = (start - self.start) % self.score.meter == 0
                self._add(part, start, size * legato, value + offset, shift, 5 if strong else 0)
            self._shape(part, shift, spans[0][0], spans[-1][1], 7, contour)
        return notes

    # --- Accompagnements ---

    def _ceilings(self) -> list:
        """Note la plus basse de la mélodie pendant chaque accord."""
        return [
            min((p for start, size, p in self.tune
                 if start < h.start + h.length and start + size > h.start), default=None)
            for h in self.harmony
        ]

    def pad(self, names: str, ranges, shift=-12.0, below=True, legato=1.02) -> None:
        """Accords tenus à plusieurs voix ; une note commune à deux accords est liée.

        Args:
            ranges: tessiture de chaque voix, de bas en haut, « G3-C5 »
            below: rester sous la mélodie
        """
        limits = [tuple(pitch(n) for n in r.split("-")) for r in ranges.split()]
        ceilings = [None if c is None else c - 1 for c in self._ceilings()] if below else None
        voicings = lead_voices([h.chord for h in self.harmony], limits, ceilings)
        for name in names.split():
            part = self.score.part(name)
            for voice in zip(*voicings):
                held = None
                for h, value in zip(self.harmony, voice):
                    if held and held[2] == value and held[1] < 2 * self.score.meter:
                        held[1] += h.length
                        continue
                    if held:
                        self._add(part, held[0], held[1] * legato, held[2], shift)
                    held = [h.start, h.length, value]
                self._add(part, held[0], held[1], held[2], shift)
            self._shape(part, shift, self.start, self.end, 5)

    def bass(self, names: str, around: str, rhythm="0", shift=-6.0, length=None, fifth=False):
        """Basse : la note grave de chaque accord aux temps de `rhythm` (depuis son début).

        Args:
            fifth: alterner avec la quinte de l'accord, s'il n'est pas renversé
        """
        beats = [float(b) for b in rhythm.split()]
        middle = pitch(around)
        for name in names.split():
            part = self.score.part(name)
            for h in self.harmony:
                here = [b for b in beats if b < h.length]
                low = nearest(h.chord.bass, middle)
                if name == "basses" and low - 12 >= part.instrument.low + 4:
                    low -= 12  # à l'octave sous les violoncelles
                while low < part.instrument.low:
                    low += 12
                for i, b in enumerate(here):
                    size = (here[i + 1] if i + 1 < len(here) else h.length) - b
                    value = low
                    if fifth and i % 2 and h.chord.bass == h.chord.tones[0]:
                        value = low + 7 if low - 5 < part.instrument.low else low - 5
                    self._add(part, h.start + b, min(size, length or size), value, shift,
                              4 if i == 0 else 0)
            self._shape(part, shift, self.start, self.end)

    def figure(self, names: str, low: str, pattern: str, shift=-10.0, length=None, step=0.5,
               accents="") -> None:
        """Motif répété sur les notes de l'accord, comptées depuis `low` : « 0 2 1 3 . 2 ».

        Args:
            pattern: rang de chaque note, « . » pour un silence ; plusieurs rangs : « 0,2 »
            step: durée d'un élément
            accents: rangs, dans le motif, des éléments accentués
        """
        items, strong = pattern.split(), {int(a) for a in accents.split()}
        floor = pitch(low)
        for name in names.split():
            part = self.score.part(name)
            for h in self.harmony:
                offset = round((h.start - self.start) % self.score.meter / step)
                for i in range(round(h.length / step)):
                    index = (offset + i) % len(items)
                    if items[index] == ".":
                        continue
                    for rank in map(int, items[index].split(",")):
                        self._add(part, h.start + i * step, length or step,
                                  ladder(h.chord, floor, rank + 1)[rank], shift,
                                  12 if index in strong else 0)
            self._shape(part, shift, self.start, self.end)

    def counter(self, names: str, low: str, high: str, shift=-6.0, step=2.0) -> None:
        """Contrechant tiré des accords, en mouvement contraire à la mélodie."""
        bottom, top = pitch(low), pitch(high)
        slots = []
        for h in self.harmony:
            size = min(step, h.length)
            slots += [(h.start + i * size, size, h.chord) for i in range(round(h.length / size))]

        def tune_at(beat):
            return next((p for s, n, p in self.tune if s <= beat < s + n), None)

        paths = None
        for start, _, harmony in slots:
            above = tune_at(start)
            choices = [p for p in range(bottom, top + 1) if p % 12 in harmony.tones]
            following = {}
            for value in choices:
                rest = 4.0 if above is not None and (above - value) % 12 == 0 else 0.0
                if above is not None and value > above - 3:
                    rest += 6
                if paths is None:
                    following[value] = rest, (value,), above
                    continue
                options = []
                for before, (cost, path, over) in paths.items():
                    move = value - before
                    price = 3 if move == 0 else 0.6 * abs(move) + (5 if abs(move) > 5 else 0)
                    if above is not None and over is not None:
                        lift = above - over
                        if lift * move > 0:
                            price += 2
                            if (above - value) % 12 in (0, 7) and (
                                (over - before) % 12 == (above - value) % 12
                            ):
                                price += 12
                    options.append((cost + price + rest, path + (value,)))
                cost, path = min(options)
                following[value] = cost, path, above
            paths = following
        line = min(paths.values(), key=lambda item: item[0])[1]
        for name in names.split():
            part = self.score.part(name)
            for i, ((start, size, _), value) in enumerate(zip(slots, line)):
                after = line[i + 1] if i + 1 < len(line) else value
                between = (value + after) // 2
                if size >= 2 and abs(after - value) in (3, 4) and self._fits(between):
                    self._add(part, start, size - 0.47, value, shift, 3)
                    self._add(part, start + size - 0.5, 0.52, between, shift)
                else:
                    self._add(part, start, size * 1.03, value, shift, 3)
            self._shape(part, shift, self.start, self.end, 6)

    def _fits(self, value: int) -> bool:
        """La note appartient à la gamme de la section, déduite de sa mélodie et ses accords."""
        scale = {tone for h in self.harmony for tone in h.chord.tones}
        return value % 12 in scale

    # --- Percussions ---

    def beat(self, name: str, key, pattern: str, step=0.5, shift=0.0, bars=None) -> None:
        """Rythme répété : chiffres de 1 à 9 pour la force, « . » pour un silence.

        Args:
            key: note jouée (« C3 » ou numéro), ou None pour la basse de l'accord (timbales)
            bars: mesures concernées, toutes par défaut
        """
        hits, part = pattern.replace(" ", ""), self.score.part(name)
        fixed = pitch(key) if isinstance(key, str) else key
        count = round((self.end - self.start) / step)
        for i in range(count):
            hit, start = hits[i % len(hits)], self.start + i * step
            if hit == "." or bars and int((start - self.start) / self.score.meter) not in bars:
                continue
            value = self._drum(start) if fixed is None else fixed
            self._add(part, start, step, value, shift, 7 * (int(hit) - 7))

    def _drum(self, beat: float) -> int:
        """Timbale accordée sur la basse du moment, entre mi 2 et ré 3."""
        h = next(h for h in reversed(self.harmony) if h.start <= beat + 1e-6)
        return nearest(h.chord.bass, pitch("A2"))

    def roll(self, name: str, key, bar: float, bars: float, low: float, high: float) -> None:
        """Roulement en crescendo ou decrescendo, de la nuance `low` à `high`."""
        part, step = self.score.part(name), 0.125
        start, count = self.start + bar * self.score.meter, round(bars * self.score.meter / step)
        for i in range(count):
            beat = start + i * step
            value = self._drum(beat) if key is None else pitch(key) if isinstance(key, str) else key
            level = low + (high - low) * i / count + self.score.random.uniform(-4, 4)
            part.notes.append(Note(beat, step * 1.5, value, int(min(127, max(5, level)))))

    def hit(self, name: str, key, *beats: float, level=100) -> None:
        """Coups isolés, aux temps donnés depuis le début de la section."""
        value = pitch(key) if isinstance(key, str) else key
        for beat in beats:
            start = self.start + beat
            self.score.part(name).notes.append(
                Note(start, 1.0, self._drum(start) if value is None else value, level))
