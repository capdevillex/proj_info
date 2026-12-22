"""Sortie console sûre, quel que soit son encodage."""

import io
import sys


def tolerate_unencodable_output() -> None:
    """Remplace par « ? » les caractères que la sortie standard ne sait pas écrire.

    Redirigée sous Windows, elle est en cp1252, où les pictogrammes des messages du moteur
    n'existent pas : sans cela, un simple print() interromprait la partie.
    """
    if isinstance(sys.stdout, io.TextIOWrapper):  # None avec pythonw
        sys.stdout.reconfigure(errors="replace")
