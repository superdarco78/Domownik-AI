from datetime import date

from custom_components.domownik.okazje import linia, okazja, _wielkanoc
from custom_components.domownik.rzeczy import pasujace, znajdz_rzecz


def test_rzeczy_szukanie_odmiana():
    r = [{"co": "kluczyki od auta", "gdzie": "szuflada w przedpokoju", "kiedy": "x"}]
    assert znajdz_rzecz(r, "kluczyków")[0]["gdzie"].startswith("szuflada")
    assert znajdz_rzecz(r, "pilot") == []


def test_przypomnienia_na_zdarzenie():
    p = [{"zdarzenie": "wyjscie", "tekst": "śmieci", "osoba": "person.darek"},
         {"zdarzenie": "powrot", "tekst": "obiad", "osoba": "person.kuba"}]
    assert [x["tekst"] for x in pasujace(p, "person.darek", "home", "not_home")] == ["śmieci"]
    assert [x["tekst"] for x in pasujace(p, "person.kuba", "Szkoła", "home")] == ["obiad"]
    assert pasujace(p, "person.darek", "unavailable", "home") == []


def test_okazje():
    assert _wielkanoc(2027) == date(2027, 3, 28)
    assert okazja(date(2026, 12, 23))[:1] == ("Wigilia",) and okazja(date(2026, 12, 23))[2] == 1
    t, g = linia(date(2026, 12, 24))
    assert "Wigilia" in t and g == "[warm]"
    assert linia(date(2026, 3, 3)) == ("", None)
