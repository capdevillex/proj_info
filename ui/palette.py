"""Couleurs communes à toute l'interface : bois sombre, laiton et parchemin."""

SHADOW = (20, 13, 14)  # contours et creux

# Bois des panneaux, et laiton de leurs filets
C_PANEL_BG = (42, 29, 28)
C_PANEL_BG2 = (56, 39, 35)
C_BORDER = (104, 74, 52)
C_BORDER_LIT = (164, 121, 71)

# Textes sur bois
C_TEXT_DIM = (196, 173, 143)
C_TEXT = (235, 219, 189)
C_TEXT_BRIGHT = (255, 247, 224)
C_GOLD = (244, 196, 92)
C_RED = (255, 142, 116)
C_GREEN = (158, 214, 116)
C_BLUE_ACC = (132, 204, 228)

# Parchemin des infobulles et des annonces
PARCHMENT = (233, 216, 179)
PARCHMENT_EDGE = (196, 168, 122)

# Encre équivalente à chaque couleur de texte, pour écrire sur le parchemin
INKS = {
    C_TEXT_DIM: (101, 78, 57),
    C_TEXT: (59, 41, 33),
    C_TEXT_BRIGHT: (34, 21, 18),
    C_GOLD: (120, 72, 8),
    C_RED: (156, 34, 26),
    C_GREEN: (42, 92, 36),
    C_BLUE_ACC: (22, 82, 116),
}


def ink(color) -> tuple:
    """Couleur de texte transposée du bois au parchemin."""
    return INKS.get(tuple(color), INKS[C_TEXT])


def mix(a, b, t: float) -> tuple:
    """Mélange de deux couleurs, de `a` (t = 0) à `b` (t = 1)."""
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def luminance(color) -> float:
    """Luminance relative, de 0 (noir) à 1 (blanc)."""
    r, g, b = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (v / 255 for v in color[:3])
    )
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b) -> float:
    """Contraste entre deux couleurs, de 1 (identiques) à 21 (noir et blanc)."""
    low, high = sorted((luminance(a), luminance(b)))
    return (high + 0.05) / (low + 0.05)


def text_on(color) -> tuple:
    """Clair ou sombre : le texte le plus lisible sur cette couleur de royaume."""
    return max((255, 255, 255), SHADOW, key=lambda text: contrast(text, color))
