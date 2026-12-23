"""
Cartes et vision à vendre : ce qu'un royaume sait ou voit, et ce que cela vaut pour un autre.

Acheter une carte fait découvrir les tuiles que le vendeur connaît (le terrain, pas la vue en
direct). Acheter une vision ouvre pour quelques tours tout ce qu'il voit. Ces fonctions ne
modifient rien : les règles d'une offre sont dans core/systems/diplomacy.py, et la vision achetée
s'ajoute à celle de l'acheteur dans GameState.
"""

import math
from typing import Optional

from config import GameConfig as gc
from core.relations import are_allied


def known_mask(state, kingdom_id: int) -> int:
    """Tuiles qu'un royaume a découvertes."""
    if kingdom_id == state.current_player:
        return state.discovered
    return state.kingdom_discovered.get(kingdom_id, 0)


def new_tiles(state, buyer: int, seller: int) -> int:
    """Tuiles que la carte du vendeur apprendrait à l'acheteur."""
    return known_mask(state, seller) & ~known_mask(state, buyer)


def vision_until(state, buyer: int, seller: int) -> int:
    """Tour où s'arrête la vision achetée, 0 si l'acheteur ne voit pas par les yeux du vendeur."""
    until = state.diplomacy.vision.get((buyer, seller), 0)
    return until if until > state.turn else 0


def _price(state, buyer: int, seller: int, base: float) -> int:
    """Prix après la relation : ami ou parjure ne paient pas la même chose."""
    if are_allied(state, buyer, seller):
        base *= gc.INTEL_ALLY_PRICE
    elif state.diplomacy.reputation.get(buyer, 0) <= gc.DIPLOMACY_DISTRUST:
        base *= gc.INTEL_DISTRUST_PRICE
    return max(gc.INTEL_MIN_PRICE, math.ceil(base - 1e-9))


def map_price(state, buyer: int, seller: int) -> int:
    """Or que coûte la carte du vendeur, selon les tuiles nouvelles pour l'acheteur."""
    return _price(state, buyer, seller, new_tiles(state, buyer, seller).bit_count() * gc.MAP_TILE_PRICE)


def vision_price(state, buyer: int, seller: int) -> int:
    """Or que coûte la vision du vendeur, selon l'étendue de ce qu'il voit."""
    seen = state.own_visibility(seller).bit_count()
    return _price(state, buyer, seller, gc.VISION_BASE_PRICE + seen * gc.VISION_TILE_PRICE)


def map_error(state, buyer: int, seller: int) -> Optional[str]:
    """Raison pour laquelle la carte ne peut pas être achetée, ou None."""
    if not state.use_ti and buyer in state.human_ids:
        return "Vous connaissez déjà toute la carte"
    if not new_tiles(state, buyer, seller):
        return "Sa carte ne vous apprendrait rien"
    return None


def vision_error(state, buyer: int, seller: int) -> Optional[str]:
    """Raison pour laquelle la vision ne peut pas être achetée, ou None."""
    if not state.use_fow and buyer in state.human_ids:
        return "Vous voyez déjà toute la carte"
    if until := vision_until(state, buyer, seller):
        return f"Vous l'avez déjà jusqu'au tour {until}"
    return None
