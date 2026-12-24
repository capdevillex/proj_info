"""Les chapitres du tutoriel, dans l'ordre du menu. Les bases d'abord, les autres au choix."""

from core.tutorial import characters, diplomacy, realm, war
from core.tutorial.kit import Chapter
from core.tutorial.stage import create_game
from core.tutorial.steps import STEPS

BASICS = Chapter(
    "bases", "Les bases",
    "Pour débuter : fonder, bâtir, chercher, se battre et s'entendre.",
    STEPS, create_game,
)

CHAPTERS = (BASICS, war.CHAPTER, diplomacy.CHAPTER, characters.CHAPTER, realm.CHAPTER)


def get(chapter_id: str) -> Chapter:
    """Chapitre de ce nom ; les bases pour un nom inconnu."""
    return next((chapter for chapter in CHAPTERS if chapter.id == chapter_id), BASICS)
