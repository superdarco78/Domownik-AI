"""Temperatura w pokoju bez AI."""
from types import SimpleNamespace
from unittest.mock import patch

import custom_components.domownik.temperatura as t

POKOJE = [SimpleNamespace(id="salon", name="Salon", aliases=set()), SimpleNamespace(id="sypialnia", name="Sypialnia", aliases=set()),
          SimpleNamespace(id="kuchnia", name="Kuchnia", aliases=set()), SimpleNamespace(id="lazienka", name="Łazienka", aliases=set())]


def _run(tekst, temp=20.8):
    rej = SimpleNamespace(async_list_areas=lambda: POKOJE)
    with patch("homeassistant.helpers.area_registry.async_get", return_value=rej), patch.object(
        t, "temperatura_pokoju", side_effect=lambda h, a: None if a == "sypialnia" else temp
    ):
        return t.odpowiedz(object(), tekst)


def test_pytania_o_pokoj():
    for q in ("ile jest stopni w salonie", "jaka temperatura w kuchni", "jak ciepło w łazience"):
        o = _run(q)
        assert "20,8 stopnia" in o or "21 stopni" in o, o
    o = _run("jaka jest temperatura w sypialni")
    assert "termometru" in o or "czujnika" in o


def test_nie_bierze_cudzych_pytan():
    assert _run("ustaw temperaturę w salonie na 22") is None
    assert _run("jaka temperatura na dworze") is None
    assert _run("jaka temperatura w salonie i w sypialni") is None
    assert _run("opowiedz kawał") is None
    assert _run("jaka jest temperatura") is None


def test_miejscownik():
    assert t._miejscownik("Salon") == "salonie" and t._miejscownik("Kuchnia") == "kuchni"
    assert t._miejscownik("Łazienka") == "łazience" and t._miejscownik("Przedpokój") == "przedpokoju"
    assert t._miejscownik("Piwnica") == "piwnicy" and t._miejscownik("Sypialnia") == "sypialni"
