"""Nowy głos: Duch pyta „kto to?” od razu; przy grającym TV nie zakłada nowych głosów."""
from types import SimpleNamespace

from custom_components.domownik import glos


def _hass(monkeypatch):
    h = SimpleNamespace(data={})
    store = {}
    monkeypatch.setattr("custom_components.domownik.rece._store", lambda hass: store, raising=False)
    return h, store


def test_pierwszy_raz_pyta(monkeypatch):
    h, store = _hass(monkeypatch)
    glos.zapamietaj_ostatni(h, [1.0] * 8)
    assert glos.przy_rozmowie(h, None)["zapytaj"] is True
    glos.oznacz_pytanie(h)
    assert glos.nazwij(h, "Kuba")
    assert "Kuba" in store["glos_osob"]


def test_tv_nie_pyta_i_lektor_obcy(monkeypatch):
    h, store = _hass(monkeypatch)
    store["glos_osob"] = {"Darek": {"n": 9, "sr": [0.0] * 8, "war": [0.25] * 8}}
    glos.zapamietaj_ostatni(h, [9.0] * 8)
    w = glos.przy_rozmowie(h, None, tv_gra=True)
    assert w["zapytaj"] is False and w["obcy"] is True
    assert set(store["glos_osob"]) == {"Darek"}
    glos.zapamietaj_ostatni(h, [0.1] * 8)
    assert glos.przy_rozmowie(h, None, tv_gra=True)["obcy"] is False
