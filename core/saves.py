"""
Dossier des sauvegardes : celles du joueur, la sauvegarde rapide et les automatiques.

Une sauvegarde illisible ou d'une version inconnue reste dans la liste avec la raison ; elle n'est
jamais effacée ni remplacée sans que le joueur le demande. Une liste ne relit que les fichiers
modifiés depuis la précédente.

Utilisation :
    saves = SaveFolder("saves")
    saves.write(state, "Rome, tour 12")
    engine = saves.load(saves.list()[0])
"""

import json
import re
import unicodedata
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional

from core.ai.factory import register_controllers
from core.game_engine import GameEngine
from core.game_state import GameState
from core.map_size import MapSize
from core.persistence import SAVE_FORMAT_VERSION, load_game, save_game
from world.city import City
from world.unit import Unit

QUICK_FILE = "autosave.json"  # sauvegarde rapide (F5, F9), au nom qu'elle a toujours eu
AUTO_COUNT = 3  # sauvegardes automatiques gardées
MAX_NAME = 40  # caractères du nom d'une sauvegarde
_AUTO_FILE = re.compile(r"auto-(\d+)\.json")

DAMAGED = "fichier abîmé"
UNREACHABLE = "fichier inaccessible"
UNKNOWN_VERSION = "version inconnue du jeu"


class SaveKind(Enum):
    """Origine d'une sauvegarde, que dit le nom de son fichier."""

    MANUAL = "manual"
    QUICK = "quick"
    AUTO = "auto"


class SaveError(Exception):
    """Sauvegarde impossible à charger ; le message dit pourquoi au joueur."""


@dataclass(frozen=True)
class Save:
    """Ce que montre la liste. Avec une erreur, seuls le fichier, le nom et la date sont connus."""

    path: Path
    kind: SaveKind
    name: str
    saved_at: float  # secondes depuis 1970
    error: str = ""
    kingdom: str = ""
    turn: int = 0
    map_size: Optional[MapSize] = None
    humans: int = 0
    ais: int = 0  # royaumes IA, sans les cités-états


def file_stem(name: str) -> str:
    """Nom de fichier tiré de celui d'une sauvegarde, valable sous Windows comme sous Linux."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)[:MAX_NAME].strip("-")
    return f"partie-{text}" if text else "partie"  # jamais CON, NUL... ni le nom d'une automatique


def _kind(path: Path) -> SaveKind:
    if path.name == QUICK_FILE:
        return SaveKind.QUICK
    return SaveKind.AUTO if _AUTO_FILE.fullmatch(path.name) else SaveKind.MANUAL


def _read(path: Path, modified: float) -> Save:
    """Décrit un fichier du dossier, abîmé ou non."""
    save = Save(path, _kind(path), path.stem, modified)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        return replace(save, error=UNREACHABLE)
    except (ValueError, RecursionError):
        return replace(save, error=DAMAGED)
    return _describe(save, data)


def _describe(save: Save, data) -> Save:
    """Complète une sauvegarde avec le contenu de son fichier, ou dit pourquoi c'est impossible."""
    try:
        save = replace(save, name=str(data.get("name") or save.path.stem))
        if data["version"] != SAVE_FORMAT_VERSION:
            return replace(save, error=UNKNOWN_VERSION)
        if "saved_at" in data:  # la date du fichier change quand on le copie
            save = replace(save, saved_at=datetime.fromisoformat(data["saved_at"]).timestamp())
        kingdoms = data["kingdoms"]
        return replace(
            save,
            kingdom=next(k["name"] for k in kingdoms if k["kingdom_id"] == data["current_player"]),
            turn=int(data["turn"]),
            map_size=MapSize.of(SimpleNamespace(**data["map"])),
            humans=sum(not k["is_ai"] for k in kingdoms),
            ais=sum(k["is_ai"] and not k.get("is_city_state", False) for k in kingdoms),
        )
    except (AttributeError, KeyError, OverflowError, OSError, StopIteration, TypeError, ValueError):
        return replace(save, error=DAMAGED)


class SaveFolder:
    """Lit et écrit les sauvegardes d'un dossier, créé à la première écriture."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self._known = {}  # chemin -> (date et taille du fichier, Save)

    # ---------- Lecture ----------

    def list(self) -> List[Save]:
        """Toutes les sauvegardes, de la plus récente à la plus ancienne."""
        known = {}
        for path in self.folder.glob("*.json"):
            try:
                stat = path.stat()
            except OSError:
                continue  # effacée entre-temps
            stamp = stat.st_mtime_ns, stat.st_size
            known[path] = self._known.get(path)
            if known[path] is None or known[path][0] != stamp:
                known[path] = stamp, _read(path, stat.st_mtime)
        self._known = known
        return sorted((save for _, save in known.values()),
                      key=lambda save: (save.saved_at, save.path.name), reverse=True)

    def latest(self) -> Optional[Save]:
        """La plus récente que l'on puisse charger."""
        return next((save for save in self.list() if not save.error), None)

    def quick(self) -> Optional[Save]:
        """La sauvegarde rapide, si elle existe."""
        return next((save for save in self.list() if save.kind is SaveKind.QUICK), None)

    def named(self, name: str) -> Optional[Save]:
        """Sauvegarde du joueur qui porte déjà ce nom."""
        return next((save for save in self.list() if save.kind is SaveKind.MANUAL
                     and not save.error and save.name == clean_name(name)), None)

    def load(self, save: Save) -> GameEngine:
        """Partie prête à être reprise.

        Raises:
            SaveError: si le fichier ne se charge pas ; la liste le dira aussi désormais.
        """
        next_city, next_unit = City._next_id, Unit._unit_counter
        try:
            engine = GameEngine(load_game(str(save.path)))
            register_controllers(engine)
            return engine
        except Exception as error:  # un fichier abîmé peut échouer n'importe où
            City._next_id, Unit._unit_counter = next_city, next_unit  # la partie en cours continue
            print(f" --- Chargement impossible : {save.path} : {error!r} --- ")
            reason = UNREACHABLE if isinstance(error, OSError) else save.error or DAMAGED
            if save.path in self._known:
                stamp, known = self._known[save.path]
                self._known[save.path] = stamp, replace(known, error=reason)
            raise SaveError(reason) from error

    # ---------- Écriture ----------

    def write(self, state: GameState, name: str) -> dict:
        """Sauvegarde du joueur ; remplace celle qui porte déjà ce nom."""
        name = clean_name(name)
        same = self.named(name)
        return self._write(state, same.path if same else self._free_path(name), name)

    def write_quick(self, state: GameState) -> dict:
        """Remplace la sauvegarde rapide."""
        return self._write(state, self.folder / QUICK_FILE, "Sauvegarde rapide")

    def write_auto(self, state: GameState) -> dict:
        """Remplace la plus ancienne des automatiques, sans toucher à celles que l'on ne sait lire."""
        autos = [save for save in self.list() if save.kind is SaveKind.AUTO]
        readable = [save for save in autos if not save.error]
        if len(readable) >= AUTO_COUNT:
            path = readable[-1].path
        else:
            used = {save.path.name for save in autos}
            path = self.folder / next(name for i in range(1, len(used) + 2)
                                      if (name := f"auto-{i}.json") not in used)
        return self._write(state, path, "Sauvegarde automatique")

    def delete(self, save: Save) -> None:
        """Efface une sauvegarde."""
        save.path.unlink(missing_ok=True)

    def _free_path(self, name: str) -> Path:
        """Fichier libre pour ce nom ; deux noms différents peuvent donner le même."""
        stem, path, number = file_stem(name), None, 1
        while path is None or path.exists():
            path = self.folder / (f"{stem}.json" if number == 1 else f"{stem}-{number}.json")
            number += 1
        return path

    def _write(self, state: GameState, path: Path, name: str) -> dict:
        self.folder.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc).isoformat()
        data = save_game(state, str(path), name=name, saved_at=now)
        stat = path.stat()  # déjà connue : la prochaine liste n'aura pas à la relire
        save = Save(path, _kind(path), name, stat.st_mtime)
        self._known[path] = (stat.st_mtime_ns, stat.st_size), _describe(save, data)
        return data


def clean_name(name: str) -> str:
    """Nom sans espace superflu ni caractère de contrôle, de longueur limitée."""
    text = "".join(c if c.isprintable() else " " for c in name)
    return " ".join(text.split())[:MAX_NAME].strip()
