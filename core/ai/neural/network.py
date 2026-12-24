"""
Le réseau de neurones : un perceptron à une couche cachée par famille de décisions.

    note(x) = v · tanh(W x + b) + c + s · x

Le terme direct s·x laisse une préférence simple (« attaquer vaut mieux qu'attendre ») se régler
par un seul poids. Tous les poids tiennent dans un seul vecteur, sur lequel travaillent
l'imitation et l'algorithme génétique (tools/ai_evolve.py).
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional, Tuple

import numpy as np

from core.ai.neural.features import FAMILIES, FEATURE_VERSION, input_size

WEIGHTS_PATH = Path(__file__).with_name("weights.npz")
HIDDEN = 16


def shapes() -> Dict[str, Tuple[Tuple[str, tuple], ...]]:
    """Forme de chaque tableau de poids, par famille."""
    return {
        family: (
            ("W", (input_size(family), HIDDEN)), ("b", (HIDDEN,)), ("v", (HIDDEN,)),
            ("c", (1,)), ("s", (input_size(family),)),
        )
        for family in FAMILIES
    }


def size() -> int:
    """Nombre de poids."""
    return sum(int(np.prod(shape)) for arrays in shapes().values() for _, shape in arrays)


class Network:
    """Poids d'un réseau : `theta` est le vecteur complet, `layers` des vues dessus."""

    def __init__(self, theta: np.ndarray):
        theta = np.asarray(theta, dtype=np.float32)
        if theta.shape != (size(),) or not np.isfinite(theta).all():
            raise ValueError("poids incompatibles avec ce réseau")
        self.theta = theta
        self.layers: Dict[str, Dict[str, np.ndarray]] = {}
        start = 0
        for family, arrays in shapes().items():
            layer = self.layers[family] = {}
            for name, shape in arrays:
                end = start + int(np.prod(shape))
                layer[name] = theta[start:end].reshape(shape)
                start = end

    @classmethod
    def random(cls, seed: int, scale: float = 1.0) -> "Network":
        """Réseau aux poids tirés au hasard."""
        rng = np.random.default_rng(seed)
        parts = []
        for arrays in shapes().values():
            for name, shape in arrays:
                spread = {"W": 1 / np.sqrt(shape[0]), "v": 1 / np.sqrt(HIDDEN), "s": 0.1}.get(name, 0.0)
                parts.append((rng.standard_normal(shape) * spread * scale).ravel())
        return cls(np.concatenate(parts))

    def scores(self, family: str, x: np.ndarray) -> np.ndarray:
        """Note de chaque ligne de x (une action par ligne)."""
        layer = self.layers[family]
        hidden = np.tanh(x @ layer["W"] + layer["b"])
        return hidden @ layer["v"] + layer["c"] + x @ layer["s"]

    def best(self, family: str, x: np.ndarray) -> int:
        """Indice de l'action la mieux notée ; à égalité, la première de la liste."""
        return int(np.argmax(np.round(self.scores(family, x), 5)))

    def save(self, path: Path, **about) -> None:
        """Écrit les poids (npz sans pickle), avec la version des entrées et des renseignements."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as file:
            np.savez_compressed(
                file, version=np.int64(FEATURE_VERSION), theta=self.theta,
                about=np.array(json.dumps(about, ensure_ascii=False)),
            )


def load(path: Path = WEIGHTS_PATH) -> Optional[Network]:
    """Lit un réseau ; None si le fichier manque, est abîmé ou vient d'une autre version."""
    try:
        with np.load(path, allow_pickle=False) as data:
            if int(data["version"]) != FEATURE_VERSION:
                return None
            return Network(data["theta"])
    except Exception:  # fichier absent, tronqué, ou d'un autre format
        return None


@lru_cache(maxsize=1)
def default_network() -> Optional[Network]:
    """Poids entraînés du dépôt, lus une fois."""
    return load(WEIGHTS_PATH)
