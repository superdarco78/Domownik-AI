from datetime import datetime, timedelta, timezone
from custom_components.domownik import dom


def test_wilgotnosc_bezwzgledna():
    assert 9.5 < dom.wilgotnosc_bezwzgledna(21.0, 55) < 10.5
    assert 4.5 < dom.wilgotnosc_bezwzgledna(5.0, 70) < 5.5


def test_ocena_wietrzenia():
    o = dom.ocena_wietrzenia({"Łazienka": (22.0, 75), "Salon": (21.5, 45)}, (5.0, 85))
    assert "wietrz" in o["pokoje"]["Łazienka"]["rada"] and "pleśni" in o["pokoje"]["Łazienka"]["rada"]
    assert o["pokoje"]["Salon"]["rada"] == "w porządku"
    assert "blad" in dom.ocena_wietrzenia({}, None)


def test_kiedy_deszcz():
    teraz = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
    f = lambda m: (teraz + timedelta(minutes=m)).isoformat()
    assert dom.kiedy_deszcz([(f(0), 0), (f(15), 0), (f(30), 0.5)], teraz) == 30
    assert dom.kiedy_deszcz([(f(0), 0.4), (f(15), 0.5)], teraz) is None  # już pada
    assert dom.kiedy_deszcz([(f(15), 0.1), (f(90), 2)], teraz) is None


def test_miejscownik():
    assert dom._miejscownik("Kuchnia") == "w kuchni"
    assert dom._miejscownik("Dzieci") == "u dzieci"
