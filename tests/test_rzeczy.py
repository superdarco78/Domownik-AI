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


def test_szybko_zapamietaj_i_gdzie(monkeypatch):
    from custom_components.domownik import rzeczy

    st = {}
    monkeypatch.setattr(rzeczy, "_st", lambda h: st)
    monkeypatch.setattr(rzeczy, "_zapisz", lambda h: None)
    assert rzeczy.szybko(None, "zapamiętaj, że kluczyki od auta są w szufladzie w przedpokoju")
    assert st["rzeczy"][0]["gdzie"] == "w szufladzie w przedpokoju"
    assert "szufladzie" in rzeczy.szybko(None, "gdzie są kluczyki?")
    assert rzeczy.szybko(None, "gdzie jest pilot") is None
    assert rzeczy.szybko(None, "zapal światło") is None


async def test_muzyka_wybor_glosnika(hass):
    from homeassistant.helpers import area_registry as ar, entity_registry as er
    from custom_components.domownik.muzyka import wybierz

    kuchnia = ar.async_get(hass).async_create("Kuchnia")
    reg = er.async_get(hass)
    reg.async_get_or_create("media_player", "music_assistant", "a", suggested_object_id="ma_salon")
    e = reg.async_get_or_create("media_player", "music_assistant", "b", suggested_object_id="ma_kuchnia")
    reg.async_update_entity(e.entity_id, area_id=kuchnia.id)
    hass.states.async_set("media_player.ma_salon", "playing", {"friendly_name": "Salon"})
    hass.states.async_set("media_player.ma_kuchnia", "idle", {"friendly_name": "Kuchnia głośnik"})
    assert wybierz(hass, "w kuchni") == "media_player.ma_kuchnia"
    assert wybierz(hass, None) == "media_player.ma_salon"


def test_przypomnienia_czas_i_czuwanie():
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    from custom_components.domownik.straz import do_powiedzenia, kiedy_z

    t = dt_util.now().replace(hour=16, minute=0, second=0, microsecond=0)
    assert kiedy_z(t, o_godzinie="17:30").hour == 17
    assert kiedy_z(t, o_godzinie="15").day != t.day
    lst = [{"tekst": "pizza", "kiedy": (t - timedelta(minutes=1)).isoformat(), "powt": 0},
           {"tekst": "piekarnik", "encja": "switch.piekarnik", "stan": "on", "przez_min": 30, "od": None, "powt": 0}]
    assert [p["tekst"] for p in do_powiedzenia(lst, t, {"switch.piekarnik": "on"})] == ["pizza"]
    assert len(lst) == 2  # pizza powtórzy się raz, piekarnik dopiero liczy
    assert [p["tekst"] for p in do_powiedzenia(lst, t + timedelta(minutes=31), {"switch.piekarnik": "on"})] == ["pizza", "piekarnik"]
    assert lst == []
