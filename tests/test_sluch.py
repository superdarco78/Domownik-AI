"""Słuch Ducha: uczy się przekręceń mowy."""
from unittest.mock import MagicMock, patch

import custom_components.domownik.sluch as s


def _hass():
    h = MagicMock()
    h.data = {}
    return h


def test_zrozumialem_i_przypomnienie():
    h, store = _hass(), {}
    with patch("custom_components.domownik.rece._store", return_value=store), patch(
        "custom_components.domownik.rece._save"
    ):
        out = s.wyciagnij(h, "How ascent?", "[ZROZUMIAŁEM: Jaka temperatura?] W salonie 21 stopni.")
        assert out == "W salonie 21 stopni."
        assert "Jaka temperatura" in s.przypomnij(h, "how ascent")
        assert s.przypomnij(h, "zapal światło") == ""


def test_poprawka():
    h, store = _hass(), {}
    with patch("custom_components.domownik.rece._store", return_value=store), patch(
        "custom_components.domownik.rece._save"
    ):
        s.zapisz_ostatnie(h, "co zrobisz na")
        s.poprawka(h, "Nie, chodziło mi o kolację na jutro")
        assert store["slownik_mowy"][0]["z"] == "kolację na jutro"


def test_na_mowe():
    import random

    from custom_components.domownik.conversation import _na_mowe

    random.seed(5)
    t = _na_mowe("Proszę bardzo, Darek. W salonie jest 21,2, w kuchni 21,5 stopnia.", "temperatura")
    assert "21,2" not in t and "21 i pół" in t and not t.startswith("Proszę")
