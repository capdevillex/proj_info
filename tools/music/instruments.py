"""Orchestre : programme de la banque de sons, tessiture et place de chaque instrument."""

from typing import NamedTuple


class Instrument(NamedTuple):
    """Réglage d'un instrument.

    Les volumes sont d'abord égalisés par le rendu (une note moyenne de chaque instrument y sonne
    aussi fort) : `gain` est donc un choix de mixage, en décibels.
    """

    bank: int
    program: int
    low: int  # tessiture, en numéros MIDI
    high: int
    pan: float = 0.0  # de -1 (gauche) à 1 (droite)
    gain: float = 0.0
    depth: float = 0.3  # part envoyée à la réverbération : plus grande, plus lointain
    section: bool = False  # pupitre : doublé, légèrement désaccordé et élargi
    drum: bool = False  # percussion sans hauteur : exclue des contrôles d'harmonie
    attack: float = 0  # correction de l'attaque et de l'extinction, en 1200e d'octave de temps
    release: float = 0
    decays: bool = False  # corde pincée, clavier, percussion : pas de nuance sur la tenue


# Banque 17 : préréglages « expressifs », dont la nuance se règle pendant la note
INSTRUMENTS = {
    # Cordes
    "violins": Instrument(17, 48, 55, 96, -0.45, 2.5, 0.32, section=True),
    "violins2": Instrument(17, 49, 55, 88, -0.2, -1.5, 0.36, section=True),
    "violas": Instrument(17, 49, 48, 79, 0.2, -2, 0.34, section=True, attack=-2400),
    "celli": Instrument(17, 48, 36, 74, 0.4, -0.5, 0.3, section=True),
    "basses": Instrument(17, 43, 24, 60, 0.3, -1.5, 0.28),
    "strings": Instrument(17, 49, 36, 88, 0.0, -3.5, 0.4, section=True),
    "tremolo": Instrument(17, 44, 40, 92, 0.0, -6, 0.42, section=True),
    "spiccato": Instrument(0, 48, 36, 88, 0.1, 1, 0.26, section=True, release=-1800),
    "bite": Instrument(0, 45, 36, 88, 0.1, -10, 0.26, decays=True),  # mordant sous le spiccato
    "pizzicato": Instrument(0, 45, 36, 88, 0.15, -1, 0.3, decays=True),
    "solo_cello": Instrument(17, 42, 36, 76, 0.2, 0.5, 0.34),
    "solo_viola": Instrument(17, 41, 48, 84, 0.1, 1, 0.34),
    # Bois
    "flute": Instrument(17, 73, 60, 96, -0.15, -1, 0.36),
    "recorder": Instrument(17, 74, 60, 96, -0.2, -1.5, 0.34),
    "oboe": Instrument(17, 68, 58, 88, 0.12, -1.5, 0.35),
    "english_horn": Instrument(17, 69, 52, 81, 0.15, -0.5, 0.36),
    "clarinet": Instrument(17, 71, 50, 89, -0.1, -1.5, 0.35),
    "bassoon": Instrument(17, 70, 34, 72, 0.22, -2, 0.33),
    # Cuivres
    "horns": Instrument(17, 60, 38, 77, -0.35, -0.5, 0.46, section=True),
    "trumpets": Instrument(17, 56, 54, 84, 0.3, -1, 0.42, section=True),
    "trombones": Instrument(17, 57, 34, 72, 0.42, -5.5, 0.4, section=True),
    "tuba": Instrument(17, 58, 26, 58, 0.35, -3, 0.36),
    # Voix
    "choir": Instrument(17, 52, 43, 81, 0.0, -5, 0.55, section=True),
    "voices": Instrument(17, 53, 43, 81, 0.0, -2.5, 0.55, section=True),
    # Cordes pincées et claviers
    "harp": Instrument(0, 46, 28, 98, -0.4, -2, 0.36, decays=True),
    "lute": Instrument(0, 24, 40, 84, 0.25, -1.5, 0.26, decays=True),
    "harpsichord": Instrument(0, 6, 36, 88, 0.3, -7, 0.28, decays=True),
    "celesta": Instrument(0, 8, 60, 100, -0.3, -2, 0.42, decays=True),
    "bells": Instrument(0, 14, 55, 84, -0.25, -3, 0.5, decays=True),
    # Percussions
    "timpani": Instrument(0, 47, 38, 53, 0.1, -2.5, 0.42, decays=True),
    "taiko": Instrument(0, 116, 36, 72, -0.1, 0, 0.36, drum=True, decays=True),
    "bass_drum": Instrument(8, 116, 36, 60, 0.0, 0, 0.4, drum=True, decays=True),
    "kit": Instrument(128, 48, 27, 87, 0.15, -3, 0.4, drum=True, decays=True),
}

# Notes de la batterie d'orchestre
SNARE, CRASH, TRIANGLE, TAMBOURINE, SIDE_STICK = 38, 49, 81, 54, 37
