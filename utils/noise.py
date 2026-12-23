"""
Utilitaires de base pour le bruit de Perlin

Pris de la bibliothèques `noise` mais plus mise à jour depuis 8 ans, d'où le choix de ne prendre que les bouts utiles.

Author : Victor (whole file copied from the `nose` library on pypi)
"""

import math
import json
from pathlib import Path

import numpy as np

# Table de permutation standard de Ken Perlin (doublée à 512 pour éviter les débordements d'index)
with open(Path(__file__).with_name("perm.json"), encoding="utf-8") as f:
    _PERM = json.load(f)
PERM = _PERM * 2
_PERM_ARRAY = np.array(PERM)


def lerp(t, a, b):
    return a + t * (b - a)


def grad2(hash_val, x, y):
    """Calcule le produit scalaire entre un vecteur de gradient et le vecteur (x, y)."""
    # Utilise les 4 bits de poids faible du hash pour choisir parmi 8 directions
    h = hash_val & 7
    u = x if h < 4 else y
    v = y if h < 4 else x
    return (u if (h & 1) == 0 else -u) + (v if (h & 2) == 0 else -2.0 * v if (h & 2) else -v)


def _noise(x, y, repeatx=1024, repeaty=1024, base=0):
    # Gestion de la répétition (périodicité)
    i = int(math.floor(x % repeatx))
    j = int(math.floor(y % repeaty))
    ii = int((i + 1) % repeatx)
    jj = int((j + 1) % repeaty)

    # Application du base et masquage pour la table de permutation
    i = (i & 255) + base
    j = (j & 255) + base
    ii = (ii & 255) + base
    jj = (jj & 255) + base

    # Coordonnées relatives dans la cellule (0.0 à 1.0)
    x -= math.floor(x)
    y -= math.floor(y)

    # Courbe d'atténuation (Quintic curve: 6t^5 - 15t^4 + 10t^3)
    fx = x * x * x * (x * (x * 6 - 15) + 10)
    fy = y * y * y * (y * (y * 6 - 15) + 10)

    # Récupération des indices de hashage
    A = PERM[i]
    AA = PERM[(A + j) % 512]
    AB = PERM[(A + jj) % 512]
    B = PERM[ii]
    BA = PERM[(B + j) % 512]
    BB = PERM[(B + jj) % 512]

    # Interpolation finale
    res = lerp(
        fy,
        lerp(fx, grad2(PERM[AA], x, y), grad2(PERM[BA], x - 1, y)),
        lerp(fx, grad2(PERM[AB], x, y - 1), grad2(PERM[BB], x - 1, y - 1)),
    )
    return res


def perlin_noise(
    x, y, octaves=1, persistence=0.5, lacunarity=2.0, repeatx=1024, repeaty=1024, base=0
):
    """
    Fonction principale pour générer du bruit de Perlin fractal.
    """
    if octaves <= 0:
        raise ValueError("Expected octaves value > 0")

    if octaves == 1:
        return _noise(x, y, repeatx, repeaty, base)

    freq = 1.0
    amp = 1.0
    max_amp = 0.0
    total = 0.0

    for _ in range(octaves):
        total += (
            _noise(x * freq, y * freq, int(repeatx * freq), int(repeaty * freq), base % 254) * amp
        )
        max_amp += amp
        freq *= lacunarity
        amp *= persistence

    return total / max_amp


# --- Version vectorisée ---
# Mêmes opérations, dans le même ordre, sur des tableaux entiers : les valeurs sont égales au
# bit près à celles de perlin_noise(), et la carte d'une seed ne change donc pas.


def _grad2_grid(hash_val, x, y):
    """Équivalent de grad2() sur des tableaux."""
    h = hash_val & 7
    u = np.where(h < 4, x, y)
    v = np.where(h < 4, y, x)
    return np.where(h & 1, -u, u) + np.where(h & 2, -2.0 * v, v)


def _axis(coords, repeat, base):
    """Indices de hachage, coordonnées relatives et atténuation le long d'un axe."""
    index = np.floor(coords % repeat).astype(np.int64)
    following = (index + 1) % repeat
    t = coords - np.floor(coords)
    fade = t * t * t * (t * (t * 6 - 15) + 10)
    return (index & 255) + base, (following & 255) + base, t, fade


def _noise_grid(xs, ys, repeatx, repeaty, base):
    """Équivalent de _noise() sur la grille ys x xs."""
    i, ii, x, fx = _axis(xs, repeatx, base)
    j, jj, y, fy = _axis(ys, repeaty, base)
    j, jj, y, fy = j[:, None], jj[:, None], y[:, None], fy[:, None]

    A, B = _PERM_ARRAY[i], _PERM_ARRAY[ii]
    corners = [_PERM_ARRAY[(side + row) % 512] for row in (j, jj) for side in (A, B)]
    AA, BA, AB, BB = (_PERM_ARRAY[corner] for corner in corners)
    return lerp(
        fy,
        lerp(fx, _grad2_grid(AA, x, y), _grad2_grid(BA, x - 1, y)),
        lerp(fx, _grad2_grid(AB, x, y - 1), _grad2_grid(BB, x - 1, y - 1)),
    )


def perlin_noise_grid(
    xs, ys, octaves=1, persistence=0.5, lacunarity=2.0, repeatx=1024, repeaty=1024, base=0
):
    """
    Bruit de Perlin fractal sur toute une grille, bien plus rapide que perlin_noise() par point.

    Args:
        xs, ys: abscisses des colonnes et ordonnées des lignes

    Returns:
        np.ndarray: valeurs de forme (len(ys), len(xs)), égales à perlin_noise(x, y, ...)
    """
    if octaves <= 0:
        raise ValueError("Expected octaves value > 0")
    xs, ys = np.asarray(xs, dtype=float), np.asarray(ys, dtype=float)
    if octaves == 1:
        return _noise_grid(xs, ys, repeatx, repeaty, base)

    freq = 1.0
    amp = 1.0
    max_amp = 0.0
    total = 0.0
    for _ in range(octaves):
        octave = _noise_grid(xs * freq, ys * freq, int(repeatx * freq), int(repeaty * freq), base % 254)
        total = total + octave * amp
        max_amp += amp
        freq *= lacunarity
        amp *= persistence
    return total / max_amp
