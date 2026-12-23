from datetime import date, timedelta
import random
from custom_components.domownik.polszczyzna import oczysc, WYMOWA_DOMYSLNA
from custom_components.domownik import kronika


def test_oczysc():
    t = oczysc("**Jest** 21,5°C 😊, np. ok. 20 min. [laughing] OK", WYMOWA_DOMYSLNA)
    assert "*" not in t and "😊" not in t
    assert "21,5 stopnia" in t and "na przykład" in t and "około 20 minut" in t
    assert "[laughing]" in t and "okej" in t


def test_wymowa():
    assert "In Post" in oczysc("Paczka z InPost.", WYMOWA_DOMYSLNA)


def test_termin():
    x = {"co": "filtr", "co_ile_dni": 30, "ostatnio": (date.today() - timedelta(days=31)).isoformat()}
    assert kronika.termin(x) <= date.today()


class _H:
    def __init__(self):
        self.states = _S()


class _S:
    def get(self, e):
        return None


def test_do_rozmowy(monkeypatch):
    st = {}
    monkeypatch.setattr(kronika, "_st", lambda h: st)
    st["watki"] = [{"kto": "Darek", "tekst": "czy auto wróciło?", "kiedy": (date.today() - timedelta(days=3)).isoformat(), "pokazany": 0}]
    r = random.Random(1)
    out = ""
    for _ in range(6):
        out += kronika.do_rozmowy(_H(), "Darek", r)
    assert "ZNAJOMOŚĆ" in out and "auto" in out
    assert st["watki"][0]["pokazany"] <= 2


def test_spokojny():
    assert kronika.serwer_spokojny(_H())
