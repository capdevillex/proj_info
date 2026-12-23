"""
Ce que la partie en cours a de sauvegardé : sauvegarde automatique, et ce que l'on perdrait.

La boucle de jeu appelle start() quand une partie s'ouvre, puis follow() à chaque image.
"""

import json
from typing import Optional

from core.persistence import serialize
from core.saves import SaveFolder

# Tours entre deux sauvegardes automatiques ; 0 : jamais
INTERVALS = {0: "Jamais", 1: "Chaque tour", 5: "Tous les 5 tours"}
_DEFAULT_INTERVAL = 1
# Ce qui change en regardant la partie, sans y jouer
_VIEW = {"use_ti", "use_fow", "discovered", "visibility", "kingdom_discovered", "end_acknowledged",
         "name", "saved_at"}


def read_interval(path) -> int:
    """Rythme mémorisé des sauvegardes automatiques."""
    try:
        interval = int(path.read_text(encoding="utf-8"))
    except (AttributeError, OSError, ValueError):
        return _DEFAULT_INTERVAL
    return interval if interval in INTERVALS else _DEFAULT_INTERVAL


def _played(data: dict) -> str:
    """Ce qui a été joué dans un état sérialisé, à comparer avec un autre."""
    played = {key: value for key, value in data.items() if key not in _VIEW}
    # Les horaires de marche se préparent d'eux-mêmes pendant le tour : seul l'ordre compte
    played["orders"] = {unit: (order["goal"], order["halt"]) for unit, order in data["orders"].items()}
    return json.dumps(played)


class SaveSession:
    """Suit la partie affichée et écrit ses sauvegardes."""

    def __init__(self, folder: SaveFolder, path=None):
        self.folder = folder
        self._path = path  # fichier du réglage
        self.interval = read_interval(path)
        self.state = None
        self._saved, self._saved_turn = "", 0  # dernière sauvegarde, ou début de la partie
        self._moment = None  # (tour, joueur) à la dernière image
        self._auto_turn = 0

    def set_interval(self, interval: int) -> None:
        """Change le rythme des sauvegardes automatiques, et le mémorise."""
        self.interval = interval
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(str(interval), encoding="utf-8")
        except OSError as error:
            print(f"Sauvegarde automatique réglée sans mémoriser le choix : {error}")

    def start(self, state) -> None:
        """Suit une partie neuve ou chargée, dont rien n'est encore à perdre."""
        self.state = state
        self._mark(serialize(state))
        self._moment = state.turn, state.current_player
        self._auto_turn = state.turn

    def _mark(self, data: dict) -> None:
        self._saved, self._saved_turn = _played(data), data["turn"]

    def lost_turns(self) -> Optional[int]:
        """Tours finis depuis la dernière sauvegarde, None si rien n'a été joué depuis."""
        if _played(serialize(self.state)) == self._saved:
            return None
        return self.state.turn - self._saved_turn

    # ---------- Écriture (OSError si le disque refuse) ----------

    def save(self, name: str) -> None:
        self._mark(self.folder.write(self.state, name))

    def save_quick(self) -> None:
        self._mark(self.folder.write_quick(self.state))

    def follow(self, savable: bool) -> None:
        """Sauvegarde si un tour vient de finir et que c'est le moment.

        Args:
            savable: faux pendant le tutoriel, qui ne se sauvegarde pas
        """
        state = self.state
        moment = state.turn, state.current_player
        if moment == self._moment:
            return
        self._moment = moment
        if savable and self.interval and (
            self.interval == 1 or state.turn - self._auto_turn >= self.interval
        ):
            self._auto_turn = state.turn
            self._mark(self.folder.write_auto(state))

    def save_on_exit(self, savable: bool) -> None:
        """La fenêtre se ferme sans rien demander : garder ce qui serait perdu."""
        if savable and self.interval and self.lost_turns() is not None:
            self.folder.write_auto(self.state)
