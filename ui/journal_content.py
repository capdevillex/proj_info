"""Textes du journal de tour et des annonces de pertes : fonctions pures, sans pygame."""

from collections import Counter

from core.journal import COMBAT, FAMINE, NEWS, SUPPLY
from ui.labels import unit_label
from world.unit import UnitType

_CAUSES = {COMBAT: "au combat", SUPPLY: "faute de ravitaillement"}


def entry_text(entry) -> str:
    """Texte d'une ligne du journal."""
    if entry.kind == NEWS:
        return entry.subject
    if entry.kind == FAMINE:
        return f"Famine à {entry.subject} : un habitant perdu"
    return f"Perte {_CAUSES[entry.kind]} : {unit_label(UnitType[entry.subject])}"


def loss_summaries(entries) -> list:
    """Annonces regroupées de ces pertes, une au plus par cause : [(texte, niveau)]."""
    summaries = []
    for kind in (COMBAT, SUPPLY, FAMINE):
        group = [entry for entry in entries if entry.kind == kind]
        if len(group) == 1:
            summaries.append((entry_text(group[0]), group[0].level))
        elif group and kind == FAMINE:
            names = ", ".join(dict.fromkeys(entry.subject for entry in group))
            summaries.append((f"Famine : {len(group)} habitants perdus ({names})", group[0].level))
        elif group:
            counts = Counter(unit_label(UnitType[entry.subject]) for entry in group)
            detail = ", ".join(f"{name} × {n}" for name, n in counts.items())
            summaries.append(
                (f"{len(group)} pertes {_CAUSES[kind]} : {detail}", group[0].level)
            )
    return summaries
