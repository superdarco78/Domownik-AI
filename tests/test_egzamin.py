"""Egzamin Ducha: ponad 100 poleceń z oczekiwanym wynikiem dla wszystkiego, co kod robi bez AI.
Uruchamiany w GitHub Actions przy każdym pushu i PR (nie na serwerze domu). Spadek = czerwony znak."""

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.domownik import dom, dopasuj, kronika
from custom_components.domownik.conversation import _NIE_SZYBKO, _SZYBKIE
from custom_components.domownik.polszczyzna import WYMOWA_DOMYSLNA, oczysc


def _szybko(t: str) -> bool:
    return bool(_SZYBKIE.search(t)) and not _NIE_SZYBKO.search(t) and len(t.split()) <= 8


SZYBKIE = [
    "zapal światło w kuchni", "zgaś światło w salonie", "zgas lampe", "włącz lampkę w przedpokoju",
    "wyłącz telewizor", "wlacz radio", "podnieś rolety w salonie", "opuść rolety w kuchni",
    "otwórz rolety u dzieci", "zamknij rolety w salonie", "ścisz muzykę", "pogłośnij telewizor",
    "ustaw temperaturę w łazience na 23", "ustaw jasność lampy na 40 procent",
    "jaka jest temperatura w kuchni", "jaka temperatura w salonie", "ile stopni jest w łazience",
    "ile stopni w pokoju dzieci", "zgaś lampę przy kanapie", "zapal lampkę nocną", "wyłącz światło w łazience",
    "włącz oczyszczacz", "ścisz soundbar", "pogłośnij radio w kuchni", "wyłącz radio",
]
NIE_SZYBKIE = [
    "otwórz drzwi", "zamknij zamek", "otwórz bramę", "wyłącz alarm", "otwórz garaż", "włącz alarm na noc",
    "zgaś wszystko", "zgaś światło i powiedz, która godzina", "zapal światło a potem włącz radio",
    "wyłącz to", "włącz go", "jak minął dzień", "opowiedz kawał", "co słychać", "kto wygrał mecz",
    "jaka będzie jutro pogoda", "puść coś spokojnego", "przypomnij mi za 20 minut o praniu",
    "czy wszystko pozamykane", "dobranoc", "włącz światło w kuchni oraz w salonie i ustaw ciepło w łazience na noc",
    "gdzie są klucze", "co leci w telewizji", "zapamiętaj, że Kuba lubi pizzę", "ile kosztuje euro",
]


@pytest.mark.parametrize("t", SZYBKIE)
def test_szybka_sciezka(t):
    assert _szybko(t), t


@pytest.mark.parametrize("t", NIE_SZYBKIE)
def test_nie_szybka_sciezka(t):
    assert not _szybko(t), t


POLSZCZYZNA = [
    ("W salonie 21,5°C.", "21,5 stopnia"), ("Na dworze 5°C", "5 stopni"), ("Wilgotność 60%", "60 procent"),
    ("Wiatr 20 km/h", "kilometrów na godzinę"), ("Zużyło 3 kWh", "kilowatogodzin"), ("Kosztuje 4 zł", "złot"),
    ("Ciśnienie 1013 hPa", "hektopaskal"), ("ok. 10 minut", "około 10 minut"), ("np. lampa", "na przykład lampa"),
    ("**ważne**", "ważne"), ("Paczka z InPost", "In Post"), ("Zegar AWTRIX", "Awtriks"),
    ("Gotowe 😊", "Gotowe"), ("[laughing] Dobra", "[laughing]"), ("OK, robię", "okej"),
    ("Zobacz https://example.com teraz", "teraz"), ("Lampa → włączona", "włączona"),
    ("Opady 2 mm", "milimetr"), ("Za 5 min", "minut"), ("Tom & Jerry", "i"),
]


@pytest.mark.parametrize("wej,ma_byc", POLSZCZYZNA)
def test_polszczyzna(wej, ma_byc):
    wyj = oczysc(wej, WYMOWA_DOMYSLNA)
    assert ma_byc in wyj, (wej, wyj)
    assert "*" not in wyj and "http" not in wyj and "😊" not in wyj


SLOWA = {"kuchnia", "kuchni", "salon", "salonie", "łazienka", "łazience", "przedpokój", "przedpokoju", "dzieci",
         "lampa", "lampę", "lampka", "lampkę", "telewizor", "rolety", "radio", "soundbar", "kanapie", "choinka", "choinkę"}
DOPASUJ = [
    ("zapal światło w kóchni", "kuchni"), ("zgaś lampę w salomie", "salonie"), ("włącz lambę", "lampę"),
    ("zapal lampkie", "lampkę"), ("wyłącz telewisor", "telewizor"), ("podnieś rolęty", "rolety"),
    ("włącz radjo", "radio"), ("zgaś w łazięnce", "łazience"), ("zapal choinke", "choinkę"),
    ("ścisz sondbar", "soundbar"), ("zapal przy kanapię", "kanapie"), ("zgaś w przedpokoj", "przedpokoju"),
]


@pytest.mark.parametrize("wej,ma_byc", DOPASUJ)
def test_poprawka_sluchu(wej, ma_byc):
    assert ma_byc in dopasuj.popraw(wej, SLOWA), wej


@pytest.mark.parametrize("t", ["zapal światło w kuchni", "zgaś wszystko w salonie", "jaka pogoda jutro",
                               "włącz bajkę dla dzieci", "pogłośnij trochę"])
def test_poprawka_nie_psuje(t):
    assert dopasuj.popraw(t, SLOWA) == t


def _w(powiedzial, ocena="ok", droga="ai"):
    return {"powiedzial": powiedzial, "ocena": ocena, "droga": droga}


def test_udany_dzien_idealny():
    assert kronika.udany_dzien([_w("zapal światło")] * 10)["wynik"] == 100


def test_udany_dzien_pusty():
    assert kronika.udany_dzien([])["wynik"] is None


def test_udany_dzien_telewizor_sie_nie_liczy():
    assert kronika.udany_dzien([_w("bla", "ok", "telewizor")] * 5 + [_w("zapal")])["rozmow"] == 1


@pytest.mark.parametrize("zle,najslabsze", [
    (_w("co", "niezrozumiane"), "niezrozumiane"), (_w("nie ta lampa"), "poprawki"),
    (_w("zapal", "za_wolno"), "za_wolno"), (_w("cicho bądź"), "uciszanie"),
])
def test_udany_dzien_najslabsze(zle, najslabsze):
    o = kronika.udany_dzien([_w("zapal")] * 6 + [zle] * 3)
    assert o["najslabsze"] == najslabsze and o["wynik"] < 100


TERAZ = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)


def _p(*mm):
    return [((TERAZ + timedelta(minutes=15 * i)).isoformat(), v) for i, v in enumerate(mm)]


@pytest.mark.parametrize("prog,za", [
    (_p(0, 0.5), 15), (_p(0, 0, 0.3), 30), (_p(0, 0, 0, 0, 1.0), 60), (_p(0, 0, 0, 0, 0, 2), None),
    (_p(0.6, 0.6), None), (_p(0, 0.1, 0.1), None), (_p(0, 0, 0, 0.2), 45), ([], None),
])
def test_deszcz(prog, za):
    assert dom.kiedy_deszcz(prog, TERAZ) == za


@pytest.mark.parametrize("pokoj,dwor,rada", [
    ((22, 75), (5, 85), "wietrz"), ((22, 65), (5, 80), "wietrz"), ((21, 45), (5, 80), "w porządku"),
    ((21, 30), (-5, 80), "za sucho"), ((15, 80), (14, 95), "osuszacz"),
])
def test_wietrzenie(pokoj, dwor, rada):
    o = dom.ocena_wietrzenia({"X": pokoj}, dwor)
    assert rada in o["pokoje"]["X"]["rada"], o
