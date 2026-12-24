"""0.15: indeks brzmień, rozbijacz zdań, cofnij, przewidywanie z historii."""
import time

from custom_components.domownik import nauka_sluchu as ns, silnik as s


class _H:
    def __init__(self):
        self.data = {}


def _hass():
    h = _H()
    pary = [("Światło kuchnia", "light.kuchnia"), ("Lampka nocna", "light.lampka_nocna"),
            ("Telewizor salon", "media_player.salon_tv"), ("Rolety salon", "cover.rolety_salon")]
    h.data["domownik_indeks_brzmien"] = (time.monotonic(), [(s.brzmienie(n), n, e) for n, e in pary])
    return h


def test_brzmienie_i_podobne():
    h = _hass()
    assert s.podobne_urzadzenia(h, "Zapal lampkę nastą")[0][1] == "light.lampka_nocna"
    assert s.podobne_urzadzenia(h, "zgaś świało w kuchni")[0][1] == "light.kuchnia"
    assert "light.kuchnia" in s.podpowiedz_brzmienia(h, "zgaś świało w kuchni")


def test_rozbij():
    assert s.rozbij("Zgaś w kuchni i zapal w salonie") == ["Zgaś w kuchni", "zapal w salonie"]
    assert s.rozbij("zgaś w kuchni i w salonie") == ["zgaś w kuchni", "zgaś w salonie"]
    assert s.rozbij("włącz telewizor i powiedz mi jaka pogoda") == []
    assert s.rozbij("Która godzina i jaka temperatura") == []


def test_cofnij_wzor_i_zapis():
    assert s.COFNIJ.match("cofnij to")
    assert s.COFNIJ.match("odwróć co zrobiłeś")
    assert not s.COFNIJ.match("cofnij rolety w salonie")
    h = _H()
    s.zapamietaj_akcje(h, [{"usluga": "light.turn_on", "encja": "light.kuchnia"},
                           {"usluga": "lock.unlock", "encja": "lock.drzwi"},
                           {"usluga": "switch.turn_off", "encja": "switch.dzieci_plugin_tomka"}])
    _, do = h.data["domownik_do_cofniecia"]
    assert do == [("light", "turn_off", ["light.kuchnia"])]


def test_najblizsze_polecenie():
    ns._dane["polecenia"] = {"zapal światło w kuchni": {"uslugi": [], "razy": 2}}
    assert "zapal światło w kuchni" in ns.najblizsze_polecenie("zapal świało w kuchni")
    assert ns.najblizsze_polecenie("która godzina") == ""
