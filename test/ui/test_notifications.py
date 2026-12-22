"""Tests de la file de notifications (sans dessin)."""
import pytest

from ui.notifications import LEVELS, MAX_VISIBLE, Notifications, wrap_text


@pytest.fixture
def notifications():
    return Notifications(font=None)


def test_messages_expire(notifications):
    notifications.push("bonjour")
    notifications.update(LEVELS["info"][1] - 0.1)
    assert notifications.messages == [("bonjour", "info")]
    notifications.update(0.2)
    assert notifications.messages == []


def test_danger_stays_longer(notifications):
    notifications.push("info")
    notifications.push("alerte", "danger")
    notifications.update(LEVELS["info"][1])
    assert notifications.messages == [("alerte", "danger")]


def test_oldest_messages_are_dropped(notifications):
    for i in range(MAX_VISIBLE + 2):
        notifications.push(str(i))
    assert [text for text, _ in notifications.messages] == [
        str(i) for i in range(2, MAX_VISIBLE + 2)
    ]


def test_unknown_level_is_rejected(notifications):
    with pytest.raises(ValueError):
        notifications.push("?", "urgent")


def test_wrap_text():
    assert wrap_text("un deux trois", 7, len) == ["un deux", "trois"]
    assert wrap_text("anticonstitutionnel oui", 5, len) == ["anticonstitutionnel", "oui"]
    assert wrap_text("", 5, len) == []
