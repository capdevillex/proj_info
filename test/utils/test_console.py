"""Tests de la sortie console sur un encodage pauvre."""
import io
import sys

import pytest

from utils.console import tolerate_unencodable_output


def test_unknown_characters_are_replaced(monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252", newline="\n"))
    with pytest.raises(UnicodeEncodeError):
        print("✅ Unité créée")
    tolerate_unencodable_output()
    print("✅ Unité créée", flush=True)
    assert raw.getvalue().decode("cp1252") == "? Unité créée\n"


@pytest.mark.parametrize("stdout", [None, io.StringIO()])
def test_other_outputs_are_left_alone(monkeypatch, stdout):
    monkeypatch.setattr(sys, "stdout", stdout)
    tolerate_unencodable_output()
    assert sys.stdout is stdout
