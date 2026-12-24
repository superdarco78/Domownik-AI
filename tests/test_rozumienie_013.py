"""0.12.1–0.13: strzępki z tła, dwa pytania, przepisywanie pomyłek, zwyczaje."""
from unittest.mock import MagicMock

import custom_components.domownik.conversation as c
import custom_components.domownik.nauka_sluchu as ns


def test_strzepki_z_tla():
    assert c._fragment_z_tla("No, fajnie, że")
    assert c._fragment_z_tla("Czekaj, chwilę.")
    assert not c._fragment_z_tla("No, tak.")
    assert not c._fragment_z_tla("Zapal lampkę")
    assert not c._fragment_z_tla("Nie rozumiem.")


def test_dwa_pytania_i_sluch():
    assert c._DWA_PYTANIA.search("Która godzina i jaka temperatura w salonie?")
    assert not c._DWA_PYTANIA.search("Włącz telewizor i radio")
    assert c.popraw_sluch("Ospal telewizję.").startswith("Włącz")


def test_przepisywanie_pomylki():
    ns._dane.update({"slownik": {}, "polecenia": {}})
    ns._ostatnie.clear()
    ns._store = None
    ok = [{"usluga": "light.turn_on", "encja": "light.kuchnia", "dane": {}}]
    ns.zapisz_wynik(None, "t", "Zapal w kierunku", "ai", [])
    ns.zapisz_wynik(None, "t", "Zapal światło w kuchni", "ai", ok)
    assert ns.popraw("zapal w kierunku") == "Zapal światło w kuchni"
    ns.zapisz_wynik(None, "t", "zgaś", "ai", [])
    ns.zapisz_wynik(None, "t", "zgaś lampkę", "szybka", [])
    assert "zgaś" not in ns._dane["slownik"]
    ns.zapisz_wynik(None, "t", "Zapal światło w kuchni", "ai", ok)  # drugi raz = zwyczaj
    h = MagicMock()
    h.states.get.return_value = None
    from homeassistant.util import dt as dt_util

    assert "kuchnia" in ns.zwyczaje_teraz(h, dt_util.now().hour)
