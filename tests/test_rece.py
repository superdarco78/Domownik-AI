"""Ręce Domowego Ducha: plan → „tak” → zapis jak w edytorze → cofnij."""
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.domownik.const import DOMAIN
from custom_components.domownik.rece import API_ID


async def _call(api, name, args):
    return await api.async_call_tool(llm.ToolInput(tool_name=name, tool_args=args))


async def test_rece_automatyzacja(hass, tmp_path):
    (tmp_path / 'configuration.yaml').write_text('automation: !include automations.yaml\n')
    (tmp_path / 'automations.yaml').write_text('[]\n')
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    assert await async_setup_component(hass, "automation", {})
    assert await async_setup_component(hass, "system_log", {})
    hass.states.async_set("light.salon", "off", {"friendly_name": "Lampa salon"})
    hass.states.async_set("binary_sensor.dym", "on", {"device_class": "smoke", "friendly_name": "Czujnik dymu"})
    entry = MockConfigEntry(domain=DOMAIN, title="Domownik", data={"agent": "conversation.home_assistant", "name": "Duch"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    eng = hass.data[DOMAIN][entry.entry_id]
    ctx = llm.LLMContext(platform="test", context=None, language="pl", assistant="conversation", device_id=None)
    merged = await llm.async_get_api(hass, ["assist", API_ID], ctx)
    assert any(t.name.endswith("duch_zapisz") for t in merged.tools)
    api = await llm.async_get_api(hass, API_ID, ctx)
    names = {t.name for t in api.tools}
    assert {"duch_szukaj", "duch_zapisz", "duch_cofnij", "duch_logi", "duch_diagnoza", "duch_co_wiedziec"} <= names

    found = await _call(api, "duch_szukaj", {"tekst": "salon"})
    assert found["wyniki"][0]["entity_id"] == "light.salon"

    cfg = {"alias": "💡 Lampa o 18", "triggers": [{"trigger": "time", "at": "18:00:00"}],
           "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.salon"}}]}
    from custom_components.domownik.rece import zapamietaj_wypowiedz
    zapamietaj_wypowiedz(hass, "zrób automatyzację, lampa w salonie o 18")
    plan = await _call(api, "duch_zapisz", {"rodzaj": "automatyzacja", "konfiguracja": cfg})
    assert "Dodam" in plan["plan"]
    # bez „tak” nic nie zapisze
    nie = await _call(api, "duch_zapisz", {"rodzaj": "automatyzacja", "konfiguracja": cfg, "id": plan["id"], "potwierdzone": True})
    assert "blad" in nie
    zapamietaj_wypowiedz(hass, "tak, rób")
    ok = await _call(api, "duch_zapisz", {"rodzaj": "automatyzacja", "konfiguracja": cfg, "id": plan["id"], "potwierdzone": True})
    assert ok["sukces"]
    await hass.async_block_till_done()
    st = hass.states.get("automation.lampa_o_18")
    assert st is not None and st.attributes.get("id") == plan["id"]

    back = await _call(api, "duch_cofnij", {})
    assert back["sukces"]
    await hass.async_block_till_done()
    assert hass.states.get("automation.lampa_o_18") is None

    zle = await _call(api, "duch_zapisz", {"rodzaj": "automatyzacja", "konfiguracja": {"alias": "x", "triggers": "zle"}})
    assert "blad" in zle

    wiedz = await _call(api, "duch_co_wiedziec", {})
    assert any("ALARM" in w for w in wiedz["wazne"])
    assert "wpisy" in await _call(api, "duch_logi", {})
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_logi_krotkie_nazwy():
    """custom_components.x (2 człony) nie może wywalić czytania logów."""
    from types import SimpleNamespace
    from custom_components.domownik import rece

    class R:
        def to_list(self):
            return [
                {"name": "custom_components.smartthinq_sensors", "level": "WARNING", "timestamp": 1, "message": ["a"], "count": 1},
                {"name": "asyncio", "level": "ERROR", "timestamp": 1, "message": ["b"], "count": 2},
                {"name": "homeassistant.components.mqtt.entity", "level": "ERROR", "timestamp": 1, "message": ["c"], "count": 1},
            ]

    hass = SimpleNamespace(data={"system_log": SimpleNamespace(records=R())})
    out = rece.bledy_z_logow(hass)
    assert {o["integracja"] for o in out} == {"smartthinq_sensors", "asyncio", "mqtt"}


def test_poddaje_sie_wykrywane():
    from custom_components.domownik.conversation import _PODDAJE

    assert _PODDAJE.search("No nie mam jak, Darek – nie mam uprawnień ani narzędzia")
    assert _PODDAJE.search("Nie mogę wysłać zdjęcia na telefon.")
    assert not _PODDAJE.search("Na telewizorze leci YouTube.")


def test_nauka_narzedzia_w_api():
    from custom_components.domownik import nauka

    nazwy = {n.name for n in nauka.NARZEDZIA}
    assert {"duch_uslugi", "duch_stan", "duch_obejrzyj", "duch_wykonaj", "duch_naucz_sie", "duch_zeszyt"} <= nazwy
    assert nauka._wrazliwe("lock", "unlock", {}) and nauka._wrazliwe("cover", "open_cover", {"entity_id": "cover.brama"})
    assert nauka._wrazliwe("light", "turn_on", {"entity_id": "light.salon"}) is None


def test_echo_wlasnego_glosu():
    from types import SimpleNamespace
    from custom_components.domownik.conversation import _echo, _zapamietaj_mowe

    hass = SimpleNamespace(data={})
    _zapamietaj_mowe(hass, "Ogłoszenie poszło na soundbar w salonie. Coś jeszcze?")
    assert _echo(hass, "Ogłoszenie poszło na soundbar w salonie")
    assert not _echo(hass, "Włącz światło w kuchni")
    assert not _echo(hass, "Tak")


def test_auto_nauka_scala_tak():
    from types import SimpleNamespace
    from unittest.mock import patch
    from custom_components.domownik import nauka

    zeszyt = []
    hass = SimpleNamespace(data={})
    with patch.object(nauka, "_zeszyt", return_value=zeszyt), patch("custom_components.domownik.rece._save"):
        nauka.auto_naucz(hass, "Wyślij Darkowi zdjęcie z TV", [{"narzedzie": "duch_ekran_tv", "args": {}, "udane": True}], "ok")
        nauka.auto_naucz(hass, "Tak.", [{"narzedzie": "duch_wykonaj", "args": {"usluga": "notify.mobile_app_darek"}, "udane": True}], "ok")
    assert len(zeszyt) == 1
    assert "notify.mobile_app_darek" in zeszyt[0]["jak"] and "duch_ekran_tv" in zeszyt[0]["jak"]


def test_tylko_koniec_bez_myslenia_na_glos():
    from custom_components.domownik.conversation import _tylko_koniec

    t = ("sprawdzić nie mogę.Dobra, to sprawdzę, zanim się poddam.Narzędzie chce zgody, spróbuję jeszcze raz."
         "Poszło, Darek. Soundbar w salonie dostał ogłoszenie o 20:35.")
    assert _tylko_koniec(t) == "Poszło, Darek. Soundbar w salonie dostał ogłoszenie o 20:35."
    assert _tylko_koniec("Jest dwudziesta. W salonie 21 stopni.") == "Jest dwudziesta. W salonie 21 stopni."


def test_dziennik_wlasnych_dzialan():
    import asyncio
    from types import SimpleNamespace
    from custom_components.domownik import rece

    class Bus:
        def async_listen(self, ev, cb):
            self.cb = cb
            return lambda: None

    eng = SimpleNamespace(memory=SimpleNamespace(data={}, save=lambda: None))
    hass = SimpleNamespace(data={"domownik_konteksty": {"ctx1"}}, bus=Bus())
    rece._engine = lambda h: eng  # noqa: SLF001
    rece._sluchaj_wlasnych_dzialan(hass)
    ev = SimpleNamespace(context=SimpleNamespace(id="ctx1", parent_id=None),
                         data={"domain": "tts", "service": "speak",
                               "service_data": {"entity_id": "tts.marek", "media_player_entity_id": "media_player.soundbar",
                                                "message": "Kuba, weź się za robotę"}})
    hass.bus.cb(ev)
    obcy = SimpleNamespace(context=SimpleNamespace(id="inny", parent_id=None), data={"domain": "light", "service": "turn_on"})
    hass.bus.cb(obcy)
    t = rece.dziennik_tekst(hass)
    assert "tts.speak" in t and "Kuba" in t and "light" not in t


def test_styl_i_niezawodnosc():
    from types import SimpleNamespace
    from custom_components.domownik import conversation as c, nauka, rece

    hass = SimpleNamespace(data={})
    c._zapamietaj_mowe(hass, "Gotowe, zgasiłem światło.")
    t = c._styl_tury(hass)
    assert "„Gotowe zgasiłem…”" in t or "Gotowe, zgasiłem" in t or "Gotowe zgasiłem" in t
    eng = SimpleNamespace(memory=SimpleNamespace(data={}, save=lambda: None))
    rece._engine = lambda h: eng  # noqa: SLF001
    z = nauka._zeszyt(hass)
    z.append({"kiedy": "gdy ktoś prosi np. „czy pralka skończyła prać”", "jak": "x", "typ": "sposob", "uzyte": 0})
    rece._last_user_text = lambda h: "pralka"  # noqa: SLF001
    assert "pralka" in nauka.zeszyt_do_promptu(hass)
    nauka.oslab_sposoby(hass, "czy pralka skończyła prać?")
    nauka.oslab_sposoby(hass, "czy pralka skończyła prać?")
    assert nauka.zeszyt_do_promptu(hass) == "" or "pralka" not in nauka.zeszyt_do_promptu(hass)


def test_podpowiedz_i_brak_papugowania():
    from custom_components.domownik.conversation import _PODDAJE, _podpowiedz

    assert "duch_co_sie_dzialo" in _podpowiedz("co się działo w domu?")
    assert _podpowiedz("zapal światło") == ""
    assert _PODDAJE.search("Pralka jest offline, więc nie odczytam. Możesz zajrzeć.")
