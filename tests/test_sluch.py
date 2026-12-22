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
