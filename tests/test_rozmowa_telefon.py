"""Rozmowa na telefonie: słowo budzenia w trakcie rozmowy i czysty tekst bez znaczników."""

import pytest

from custom_components.domownik.conversation import _na_mowe, _tylko_slowo_budzenia


@pytest.mark.parametrize("t", ["Okej, na bo.", "Okay Nabu", "Ok na bu", "Okej Duchu", "hej duszku"])
def test_slowo_budzenia(t):
    assert _tylko_slowo_budzenia(t)


@pytest.mark.parametrize("t", ["Która godzina?", "Okej, zgaś światło", "Pogadaj ze mną"])
def test_nie_slowo_budzenia(t):
    assert not _tylko_slowo_budzenia(t)


def test_bez_znacznika_i_sklejen():
    w = _na_mowe("[ZROZUMIAŁEM: Jaka jest pogoda?] Sprawdzę prognozę.Teraz pochmurno.")
    assert "ZROZUMIA" not in w and "prognozę. Teraz" in w
