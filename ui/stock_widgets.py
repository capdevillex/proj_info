"""Éléments communs au panneau d'une ville et à celui de tous les inventaires."""

from config import GameConfig as gc
from ui.labels import names_label
from ui.palette import C_GREEN, C_RED, C_TEXT_DIM
from ui.widgets import small_button

# Couleurs des jauges de ressources
RESOURCE_COLORS = {
    "food": (148, 184, 72),
    "wood": (186, 124, 66),
    "stone": (156, 152, 156),
    "iron": (122, 158, 196),
    "gold": (238, 182, 62),
}

RESERVE_STEP = 5  # par ville du réseau
_PAYER_CHARS = 36  # longueur de l'énumération des villes qui paient


def next_reserve(network, resource: str, direction: int) -> int:
    """Minimum à garder après un clic sur − ou +, par pas de RESERVE_STEP par ville."""
    amount, step = network.reserve(resource), RESERVE_STEP * len(network.cities)
    if direction > 0:
        return min(network.capacity(resource), (amount // step + 1) * step)
    return max(0, -(-amount // step) * step - step)


def reserve_label(network, resource: str) -> str:
    """Minimum gardé, « tout » quand il suit la capacité."""
    reserve = network.reserve(resource)
    return "tout" if reserve >= network.capacity(resource) else f"{reserve}"


def draw_step(surface, network, box, direction: int, resource: str, hovered: bool) -> None:
    """Bouton − ou + d'un minimum, à plat quand il est déjà à sa borne."""
    reserve = network.reserve(resource)
    usable = reserve > 0 if direction < 0 else reserve < network.capacity(resource)
    small_button(surface, box, "plus" if direction > 0 else "minus", hovered, not usable)


def change_color(change: float) -> tuple:
    """Couleur d'une variation par tour, dont le signe est toujours écrit."""
    return C_RED if change < 0 else C_GREEN if change else C_TEXT_DIM


def warehouse_gain(city) -> tuple[int, int]:
    """Place qu'apporte le prochain niveau de l'entrepôt : (par ressource, en or)."""
    level = city.warehouse + 1
    return (gc.WAREHOUSE_STORAGE[level] - gc.WAREHOUSE_STORAGE[level - 1],
            gc.WAREHOUSE_GOLD_STORAGE[level] - gc.WAREHOUSE_GOLD_STORAGE[level - 1])


def warehouse_label(city) -> str:
    """Ce qu'apporte le prochain niveau de l'entrepôt."""
    if city.warehouse_cost is None:
        return "Entrepôt au niveau maximal"
    storage, gold = warehouse_gain(city)
    level = city.warehouse + 1
    verb = "Bâtir l'entrepôt" if level == 1 else f"Entrepôt niveau {level}"
    return f"{verb} : +{storage} par ressource, +{gold} or"


def payer_label(network, cost) -> str:
    """Qui paie un prix : le trésor pour l'or seul, sinon les villes du réseau."""
    if set(cost) <= {"gold"}:
        return "Payé par le trésor du royaume"
    return f"Payé par {names_label([city.name for city in network.cities], _PAYER_CHARS)}"
