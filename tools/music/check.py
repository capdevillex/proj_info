"""Contrôle des partitions : tessitures, dissonances involontaires, longueur."""

from collections import Counter

from tools.music.theory import pitch_name


def _harmony_at(score, beat):
    for section in score.sections:
        for h in section.harmony:
            if h.start <= beat + 1e-6 < h.start + h.length:
                return section, h
    return None, None


def range_errors(score) -> list:
    """Notes hors de la tessiture de leur instrument."""
    return [
        f"{part.name} : {pitch_name(note.pitch)} au temps {note.start:g}"
        for part in score.parts.values() for note in part.notes
        if not part.instrument.low <= note.pitch <= part.instrument.high
    ]


def unresolved(score) -> list:
    """Notes étrangères à l'accord qui ne se résolvent pas par degré conjoint."""
    found = []
    for part in score.parts.values():
        if part.instrument.drum:
            continue
        notes = sorted(part.notes)
        for i, note in enumerate(notes):
            section, h = _harmony_at(score, note.start)
            if h is None or note.pitch % 12 in h.chord.tones + (h.chord.bass,):
                continue
            after = [n for n in notes[i + 1:i + 12] if n.start >= note.start + 0.9 * note.length]
            reach = 3 if note.length < 0.6 else 2  # broderies pentatoniques (sol la do) admises
            if not after or min(abs(n.pitch - note.pitch) for n in after[:4]) > reach:
                found.append(f"{section.name} t{note.start - section.start:g} {part.name} "
                             f"{pitch_name(note.pitch)} sur {h.chord.name}")
    return found


def clashes(score, shortest=0.75) -> list:
    """Demi-tons frottant au moins `shortest` temps entre deux parties, hors accords voulus."""
    notes = sorted(
        (note.start, note.start + note.length * 0.97, note.pitch, part.name)
        for part in score.parts.values() if not part.instrument.drum
        and not part.instrument.decays for note in part.notes
    )
    found = Counter()
    for i, (start, stop, value, name) in enumerate(notes):
        for begin, end, other, partner in notes[i + 1:]:
            if begin >= stop:
                break
            shared = min(stop, end) - begin
            if shared < shortest or (other - value) % 12 not in (1, 11):
                continue
            section, h = _harmony_at(score, begin)
            if h and {value % 12, other % 12} <= {*h.chord.tones, h.chord.bass}:
                continue
            where = f"{section.name} t{begin - section.start:g}" if section else f"t{begin:g}"
            found[f"{where} {name} {pitch_name(value)} / {partner} {pitch_name(other)} "
                  f"({shared:.2g} t) sur {h.chord.name if h else '?'}"] += 1
    return list(found)


def problems(score) -> list:
    """Tous les défauts relevés dans une partition."""
    return [*range_errors(score), *unresolved(score), *clashes(score)]
