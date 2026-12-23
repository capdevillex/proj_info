"""Repli des blessés, commun aux IA de royaume : quand partir se soigner, et quand repartir."""

REST_HP = 0.4  # part de PV en dessous de laquelle une unité rentre se soigner
FIT_HP = 0.75  # part de PV au-delà de laquelle une unité à l'abri reprend le combat


def needs_rest(unit, sheltered: bool) -> bool:
    """Indique si une unité vaut mieux au repos qu'en campagne.

    Args:
        sheltered: elle se trouve déjà là où elle est soignée.
    """
    return unit.hp < (FIT_HP if sheltered else REST_HP) * unit.BASE_HP
