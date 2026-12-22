"""
Refait la musique et les sons de audio/ à partir des partitions de tools/music/.

Le jeu n'a pas besoin de ce script : il lit les fichiers déjà produits. Il faut numpy, scipy,
pygame-ce (qui contient FluidSynth sous Linux), ffmpeg, et la banque de sons décrite dans
audio/README.md, qui n'est pas dans le dépôt.

    python tools/build_audio.py --soundfont MuseScore_General.sf2 [nom ...]
    python tools/build_audio.py --check   # contrôle les partitions, sans rien rendre
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.music import check
from tools.music.pieces import PIECES

MUSIC, SOUNDS = ROOT / "audio" / "music", ROOT / "audio" / "sounds"


def encode(sound, path: Path, quality: float, title=None) -> None:
    """Écrit un son stéréo (tableau entre -1 et 1) en OGG Vorbis."""
    from tools.music.synth import RATE

    path.parent.mkdir(parents=True, exist_ok=True)
    command = ["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(RATE), "-ac", "2",
               "-i", "-", "-fflags", "+bitexact", "-flags:a", "+bitexact", "-c:a", "libvorbis",
               "-q:a", str(quality)]
    if title:
        command += ["-metadata", f"title={title}", "-metadata", "album=Imperium Novum"]
    subprocess.run([*command, str(path)], input=sound.astype("<f4").tobytes(), check=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("names", nargs="*", help="morceaux ou sons à refaire (tous par défaut)")
    parser.add_argument("--soundfont", help="chemin de MuseScore_General.sf2")
    parser.add_argument("--check", action="store_true", help="contrôler les partitions seulement")
    args = parser.parse_args()

    scores = {score.name: score for score in (compose() for compose in PIECES)}
    if args.check:
        for score in scores.values():
            print(f"{score.title} : {score.duration:.0f} s")
            for problem in check.problems(score):
                print("   ", problem)
        return
    if args.soundfont is None:
        parser.error("--soundfont est nécessaire pour refaire les fichiers")

    from tools.music.sounds import SOUNDS as sounds, make
    from tools.music.synth import Synth, render

    unknown = set(args.names) - set(scores) - set(sounds)
    if unknown:
        parser.error(f"inconnu : {', '.join(sorted(unknown))}")
    synth = Synth(args.soundfont)
    for name in args.names or [*sounds, *scores]:
        if name in scores:
            encode(render(synth, scores[name]), MUSIC / f"{name}.ogg", 4, scores[name].title)
        else:
            takes = make(synth, name)
            for i, sound in enumerate(takes, 1):
                suffix = f"_{i}" if len(takes) > 1 else ""
                encode(sound, SOUNDS / f"{name}{suffix}.ogg", 3)
        print(name, flush=True)


if __name__ == "__main__":
    main()
