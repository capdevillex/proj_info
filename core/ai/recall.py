"""
Mémoire des contrôleurs IA, sauvegardée avec la partie.

Les contrôleurs ne sont pas sauvegardés, mais ce qu'ils retiennent d'un tour à l'autre (villes
repérées, ennemis aperçus, siège en cours...) l'est : snapshot() le met dans des valeurs que le
JSON sait écrire, restore() le rend à un contrôleur neuf. Une partie chargée continue ainsi
comme si elle n'avait pas été interrompue.

Ce que l'IA recalcule à chaque tour n'y figure pas. Un contrôleur d'un autre genre peut fournir
ses propres méthodes snapshot() et restore(data).
"""

from typing import Optional

from core.ai.advanced_ai import AdvancedAI
from core.ai.basic_ai import BasicAI
from core.ai.neural import NeuralAI
from core.ai.strategy import Phase
from core.ai.utility import UtilityAI
from core.ai.utility.world_view import CityMemory


def _pairs(mapping: dict) -> list:
    return [[key, value] for key, value in mapping.items()]  # l'ordre d'insertion est gardé


def _known_tiles(mask: int) -> set:
    return {tile_id for tile_id, bit in enumerate(bin(mask)[:1:-1]) if bit == "1"}


def _diplomat(diplomat) -> dict:
    return {
        "focus": diplomat.focus,
        "cities": _pairs(diplomat.cities),
        "distances": [[c, diplomat.distances[c]] for c in diplomat.cities if c in diplomat.distances],
        "sightings": [[uid, list(seen)] for uid, seen in diplomat._sightings.items()],
        "offers": [[list(key), turn] for key, turn in diplomat._offers.items()],
        "bought": [diplomat._bought_map, diplomat._bought_vision],
    }


def _restore_diplomat(diplomat, data: dict) -> None:
    diplomat.focus = data["focus"]
    diplomat.cities = dict(data["cities"])
    diplomat.distances = dict(data["distances"])
    diplomat._sightings = {uid: tuple(seen) for uid, seen in data["sightings"]}
    diplomat._offers = {tuple(key): turn for key, turn in data["offers"]}
    diplomat._bought_map, diplomat._bought_vision = data["bought"]


def snapshot(ai) -> dict:
    """Ce qu'un contrôleur retient, en valeurs JSON."""
    if hasattr(ai, "snapshot"):
        return ai.snapshot()
    data = {}
    if ai.diplomat is not None:
        data["diplomat"] = _diplomat(ai.diplomat)
    if isinstance(ai, (UtilityAI, NeuralAI)):
        view, economy, military = ai.view, ai.economy, ai.military
        data.update(
            known=view._known_mask,
            cities=[[center, *memory] for center, memory in view.foreign_cities.items()],
            colon_sites=_pairs(economy.colon_sites),
            refused=sorted(economy._refused),
            rivals_met=military.rivals_met,
            sieges=sorted(military.sieges),
            front=military.front,
        )
        if isinstance(ai, NeuralAI):
            data["colon_targets"] = _pairs(ai.colon_targets)
    elif isinstance(ai, BasicAI):
        data.update(
            known=ai._known_mask,
            cities=_pairs(ai.known_cities),
            colon_first_turn=_pairs(ai._colon_first_turn),
            refused=sorted(ai._refused_sites),
        )
        if isinstance(ai, AdvancedAI):
            data.update(
                params=_pairs(ai.params),  # adaptés au dernier tour, lus avant le bilan suivant
                phase=ai.phase.name,
                objective=ai.objective,
                approach=list(ai._approach),
                sightings=[[uid, list(seen)] for uid, seen in ai._sightings.items()],
                assaulting=ai._assaulting,
                staging=ai._staging,
                claimed=_pairs(ai._claimed_sites),
                scouted=sorted(ai._scouted),
            )
    return data


def restore(ai, data: Optional[dict]) -> None:
    """Rend à un contrôleur neuf ce que snapshot() en avait gardé ; sans rien, il part de zéro."""
    if not data:
        return
    if hasattr(ai, "restore"):
        ai.restore(data)
        return
    if "diplomat" in data:
        if ai.diplomat is None:
            ai.diplomat = ai.make_diplomat()
        _restore_diplomat(ai.diplomat, data["diplomat"])
    if isinstance(ai, (UtilityAI, NeuralAI)) and "rivals_met" in data:
        view, economy, military = ai.view, ai.economy, ai.military
        view._known_mask, view.known = data["known"], _known_tiles(data["known"])
        view.foreign_cities = {c: CityMemory(owner, held) for c, owner, held in data["cities"]}
        economy.colon_sites = dict(data["colon_sites"])
        economy._refused = set(data["refused"])
        military.rivals_met = data["rivals_met"]
        military.sieges = set(data["sieges"])
        military.front = data["front"]
        if isinstance(ai, NeuralAI):
            ai.colon_targets = dict(data.get("colon_targets", ()))
    elif isinstance(ai, BasicAI) and "colon_first_turn" in data:
        ai._known_mask, ai.known = data["known"], _known_tiles(data["known"])
        ai.known_cities = dict(data["cities"])
        ai._colon_first_turn = dict(data["colon_first_turn"])
        ai._refused_sites = set(data["refused"])
        if isinstance(ai, AdvancedAI) and "phase" in data:
            ai.params = dict(data["params"])
            ai.phase = Phase[data["phase"]]
            ai.objective = data["objective"]
            ai._approach = list(data["approach"])
            ai._sightings = {uid: tuple(seen) for uid, seen in data["sightings"]}
            ai._assaulting = data["assaulting"]
            ai._staging = data["staging"]
            ai._claimed_sites = dict(data["claimed"])
            ai._scouted = set(data["scouted"])
