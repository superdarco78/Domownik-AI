"""Duch sprawdza po sobie, czy polecenie zadziałało."""
from types import SimpleNamespace
from unittest.mock import MagicMock

from custom_components.domownik import weryfikacja as w


def test_co_sprawdzac():
    assert w.do_sprawdzenia("light", "turn_on", "light.kuchnia") == [("light.kuchnia", {"on"})]
    assert w.do_sprawdzenia("light", "toggle", "light.kuchnia") == []
    assert w.do_sprawdzenia("lock", "unlock", "lock.drzwi") == []
    assert w.do_sprawdzenia("cover", "close_cover", ["cover.salon", "light.x"]) == [("cover.salon", {"closed", "closing"})]


def test_zle():
    stany = {"light.a": "on", "light.b": "off", "light.c": "unavailable"}
    h = MagicMock()
    h.states.get.side_effect = lambda e: SimpleNamespace(state=stany[e], attributes={}) if e in stany else None
    lista = [("light.a", {"on"}), ("light.b", {"on"}), ("light.c", {"on"}), ("light.zz", {"on"})]
    assert w.zle(h, lista) == [("light.b", "off"), ("light.c", "unavailable")]
