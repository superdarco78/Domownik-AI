from datetime import datetime
from types import SimpleNamespace
from unittest.mock import patch

from custom_components.domownik import nastroj


def _hass():
    return SimpleNamespace(data={})


def _store_patch(store):
    return patch("custom_components.domownik.rece._store", lambda h: store), patch(
        "custom_components.domownik.rece._save", lambda h: None
    )


def test_pora_i_styl():
    h = _hass()
    store = {}
    a, b = _store_patch(store)
    with a, b:
        linia = nastroj.ton_tury(h, "zgaś światło w salonie", datetime(2026, 12, 22, 23, 10))
    assert "noc" in linia and "usypianiu" in linia
    # sama godzina 23 nie ścisza – liczy się sytuacja (nikt nie śpi wg czujników)
    assert "cicho" not in nastroj.styl_glosu_teraz(h)
    assert nastroj.ustawienia_glosu(h)["glosnosc"] is None


def test_emocja_zlosc_wygrywa():
    h = _hass()
    a, b = _store_patch({})
    with a, b:
        linia = nastroj.ton_tury(h, "kurde znowu nie działa światło", datetime(2026, 12, 22, 8, 0))
    assert "zdenerwowanie" in linia
    assert "rzeczowo" in nastroj.styl_glosu_teraz(h)


def test_autonauka_preferencji():
    h = _hass()
    store = {}
    a, b = _store_patch(store)
    with a, b:
        note = nastroj.ucz_preferencji(h, "Darek", "gadasz za dużo, mów krócej")
        assert "NAUCZYŁEŚ" in note
        assert "bardzo krótko" in nastroj.preferencje_tekst(h, "Darek")
        assert nastroj.ucz_preferencji(h, "Darek", "mów krócej") == ""
        nastroj.ucz_preferencji(h, "Darek", "mów wolniej")
        nastroj.ton_tury(h, "hej", datetime(2026, 12, 22, 14, 0), osoba="Darek")
        assert "wolniej" in nastroj.styl_glosu_teraz(h)


def test_autonauka_z_zachowania():
    h = _hass()
    store = {}
    a, b = _store_patch(store)
    dluga = " ".join(["słowo"] * 30)
    with a, b:
        nastroj.ucz_z_zachowania(h, None, "dobra dobra", dluga)
        nastroj.ucz_z_zachowania(h, None, "wiem wiem", dluga)
        assert "bardzo krótko" in nastroj.preferencje_tekst(h, None)


def test_glosniej_szybciej_z_jednego_zdania():
    h = _hass()
    store = {}
    a, b = _store_patch(store)
    with a, b:
        nastroj.ucz_preferencji(h, None, "Mów głośniej, szybciej, wyraźniej, normalnie, nie cicho. Jaka jest godzina?")
        nastroj.ton_tury(h, "jaka godzina", datetime(2026, 12, 22, 23, 0))
        u = nastroj.ustawienia_glosu(h)
    assert u["glosnosc"] == "głośniej" and u["tempo"] == "szybciej"


def test_echo_podwojne():
    import time
    from custom_components.domownik import conversation as c
    h = _hass()
    h.data["domownik_mowione"] = [(time.monotonic(), c._n("Załatwione, światło w kuchni już świeci."))]
    assert c._echo(h, "…Załatwione,Załatwione, światło w kuchni już świeci. światło w kuchni już świeci.")
    assert not c._echo(h, "zapal światło w salonie i włącz radio")


def test_urwane():
    from custom_components.domownik import conversation as c
    assert c._urwane("zapal światło w")
    assert c._urwane("włącz mi i")
    assert not c._urwane("zapal światło w kuchni")
    assert not c._urwane("tak")
    assert not c._urwane("jaka jest pogoda?")
    h = _hass()
    import time
    h.data["domownik_urwane"] = {"k": ("zapal światło w", time.monotonic())}
    assert c._dokladka(h, "k", "kuchni") == "zapal światło w kuchni"
