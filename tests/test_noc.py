from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.domownik.noc import przeglad, tekst_raportu


def _w(sek, txt, ocena, czas=1.0, duch="conversation.domownik"):
    t = dt_util.now() - timedelta(hours=2) + timedelta(seconds=sek)
    return {"kiedy": t.isoformat(), "powiedzial": txt, "ocena": ocena, "czas_s": czas, "duch": duch}


def test_uczy_sie_z_powtorki():
    w = [_w(0, "opowiedz kanał", "niezrozumiane"), _w(20, "opowiedz kawał", "ok"),
         _w(300, "zapal światło", "ok"), _w(400, "ile stopni w kuchni", "za_wolno", 9.5)]
    p = przeglad(w)
    assert p["ile"] == 4 and ("opowiedz kanał", "opowiedz kawał") in p["nauczone"]
    t = tekst_raportu(p)
    assert "Nauczyłem się" in t and "9,5 s" in t


def test_bez_nauki_gdy_daleko_lub_inny_duch():
    w = [_w(0, "opowiedz kanał", "niezrozumiane"), _w(200, "opowiedz kawał", "ok"),
         _w(300, "zgaś lampę", "niezrozumiane"), _w(310, "zgaś lampkę", "ok", duch="conversation.inny")]
    assert przeglad(w)["nauczone"] == []


def test_stare_wpisy_pomija():
    stary = {"kiedy": (dt_util.now() - timedelta(days=3)).isoformat(), "powiedzial": "x", "ocena": "ok"}
    assert przeglad([stary])["ile"] == 0
    assert "nikt" in tekst_raportu(przeglad([]))
