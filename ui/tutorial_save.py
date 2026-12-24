"""
Avancement dans le tutoriel, gardé avec les réglages : les chapitres finis et, pour les autres,
l'étape où reprendre. Rien à voir avec les sauvegardes des parties.
"""

import json

from ui.scale import preference_path


def read() -> dict:
    """{"done": [chapitres finis], "at": {chapitre: numéro de l'étape}}."""
    try:
        data = json.loads(preference_path("tutorial").read_text(encoding="utf-8"))
        return {"done": list(data["done"]), "at": dict(data["at"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"done": [], "at": {}}


def record(chapter_id: str, index: int, last: bool) -> None:
    """Retient l'étape atteinte ; la dernière marque le chapitre comme fini."""
    data = read()
    data["at"].pop(chapter_id, None)
    if last:
        data["done"] = sorted({*data["done"], chapter_id})
    elif index:
        data["at"][chapter_id] = index
    path = preference_path("tutorial")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError as error:
        print(f"Avancement du tutoriel non mémorisé : {error}")
