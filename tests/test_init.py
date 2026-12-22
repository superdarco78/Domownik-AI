from unittest.mock import patch
from homeassistant.components import conversation
from homeassistant.core import Context
from homeassistant.helpers import intent
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from custom_components.domownik.const import DOMAIN

async def test_flow_and_talk(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    hass.states.async_set("weather.dom", "rainy", {"temperature": 2})
    hass.states.async_set("binary_sensor.okno_lazienka", "on", {"device_class": "window", "friendly_name": "Okno łazienka"})
    entry = MockConfigEntry(domain=DOMAIN, title="Domownik", data={"agent": "conversation.home_assistant", "name": "Domownik"})
    entry.add_to_hass(hass)
    seen = {}
    real = conversation.async_converse
    async def fake(hass_, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None, extra_system_prompt=None):
        if agent_id == "conversation.home_assistant":
            seen.setdefault("sys", []).append(extra_system_prompt); seen["prompt"] = (extra_system_prompt or "") + "\n" + text
            r = intent.IntentResponse(language="pl")
            r.async_set_speech("No hej, okno w łazience otwarte, a leje.")
            return conversation.ConversationResult(response=r, conversation_id="x")
        return await real(hass_, text, conversation_id, context, language, agent_id, device_id, satellite_id, extra_system_prompt)
    with patch("custom_components.domownik.conversation.conversation.async_converse", fake):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        agent = [s.entity_id for s in hass.states.async_all("conversation") if "domownik" in s.entity_id][0]
        res = await real(hass, "zapamiętaj, że w piątki gram w piłkę do 20", None, Context(), "pl", agent)
        assert "okno" in res.response.speech["plain"]["speech"]
        assert "WŁAŚNIE ZAPISAŁEŚ" in seen["prompt"]
        assert "Okno łazienka" in seen["prompt"]
        res = await real(hass, "co mówiłem o piłce?", None, Context(), "pl", agent)
        assert "piątki gram w piłkę" in seen["prompt"]
    assert (hass.states.get("sensor.domownik_pamiec") or hass.states.get("sensor.domownik_memory")).state == "1"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_dusza_decyzje(hass):
    """Pusty dom + światła: silnik sam gasi po cichu i zapisuje myśl."""
    from datetime import timedelta
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_mock_service
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    hass.states.async_set("person.darek", "not_home")
    hass.states.async_set("light.kuchnia", "on", {"friendly_name": "Kuchnia"})
    off = async_mock_service(hass, "light", "turn_off")
    entry = MockConfigEntry(domain=DOMAIN, title="Domownik", data={"agent": "conversation.home_assistant", "name": "Domownik"})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    eng = hass.data[DOMAIN][entry.entry_id]
    p = hass.states.get("person.darek")
    with patch("custom_components.domownik.proactive.dt_util.utcnow", return_value=p.last_changed + timedelta(minutes=20)):
        await eng._look_around()
    assert off and off[0].data["entity_id"] == ["light.kuchnia"]
    assert eng.memory.data["mysli"][-1]["decyzja"] == "zrob"
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_v03_imie_zapas_alarm(hass):
    """0.3: zapasowy mózg, przedstawienie się, nastrój w prompcie, alarm zalania."""
    from pytest_homeassistant_custom_component.common import async_mock_service
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    async_mock_service(hass, "persistent_notification", "create")
    hass.states.async_set("person.darek", "home")
    hass.states.async_set("media_player.lazienka", "playing", {"friendly_name": "Głośnik łazienka", "media_artist": "Męskie Granie", "media_title": "Elektryczny"})
    entry = MockConfigEntry(domain=DOMAIN, title="Domownik", data={"agent": "conversation.zly", "agent_backup": "conversation.dobry", "name": "Domownik", "persona": "zadziorny", "proactive": True})
    entry.add_to_hass(hass)
    seen = {}
    real = conversation.async_converse
    async def fake(hass_, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None, extra_system_prompt=None):
        r = intent.IntentResponse(language="pl")
        if agent_id == "conversation.zly":
            r.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, "Insufficient funds for OpenAI")
            return conversation.ConversationResult(response=r, conversation_id="x")
        if agent_id == "conversation.dobry":
            seen.setdefault("sys", []).append(extra_system_prompt); seen["prompt"] = (extra_system_prompt or "") + "\n" + text
            r.async_set_speech("Cześć Ola!")
            return conversation.ConversationResult(response=r, conversation_id="x")
        return await real(hass_, text, conversation_id, context, language, agent_id, device_id, satellite_id, extra_system_prompt)
    with patch("custom_components.domownik.conversation.conversation.async_converse", fake), \
         patch("custom_components.domownik.async_think", return_value="Uwaga, zalanie w łazience!"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        agent = [s.entity_id for s in hass.states.async_all("conversation") if "domownik" in s.entity_id][0]
        res = await real(hass, "Cześć, jestem Ola", None, Context(), "pl", agent, device_id="sat1")
        assert res.response.speech["plain"]["speech"] == "Cześć Ola!"
        assert "Ola" in seen["prompt"] and "TWÓJ NASTRÓJ" in seen["prompt"]
        assert "Męskie Granie" in seen["prompt"]
        assert "zadziornym" in seen["prompt"]
        eng = hass.data[DOMAIN][entry.entry_id]
        assert eng.memory.data["devices"]["sat1"] == "Ola"
        res = await real(hass, "co tam?", None, Context(), "pl", agent, device_id="sat1")
        assert "Teraz rozmawiasz z: Ola" in seen["prompt"]
        assert seen["sys"][-1] == seen["sys"][-2]  # stały prompt systemowy w rozmowie
        hass.states.async_set("binary_sensor.zalanie", "on", {"device_class": "moisture", "friendly_name": "Zalanie łazienka"})
        eng.memory.data["cooldowns"]["poranek"] = "2099-01-01T00:00:00+00:00"
        eng._poranek = __import__("homeassistant.util.dt", fromlist=["x"]).now().date()
        hass.states.async_set("person.darek", "home", force_update=True)
        eng.memory.data["cooldowns"]["powrot:person.darek:" + str(eng._poranek)] = "2099-01-01T00:00:00+00:00"
        await eng._look_around()
        assert any(m["co"].startswith("alarm:") and m["decyzja"] != "milcz" for m in eng.memory.data["mysli"])
        assert eng.feedback("dzieki")
        assert eng.dusza.nagroda.wartosc("alarm_czujnik", "mow") > 0
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_wszystkie_mozgi_padly(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Domownik", data={"agent": "conversation.zly", "name": "Domownik"})
    entry.add_to_hass(hass)
    real = conversation.async_converse
    async def fake(hass_, text, conversation_id, context, language=None, agent_id=None, device_id=None, satellite_id=None, extra_system_prompt=None):
        r = intent.IntentResponse(language="pl")
        r.async_set_error(intent.IntentResponseErrorCode.UNKNOWN, "Insufficient funds for OpenAI")
        return conversation.ConversationResult(response=r, conversation_id="x")
    with patch("custom_components.domownik.conversation.conversation.async_converse", fake):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        agent = [s.entity_id for s in hass.states.async_all("conversation") if "domownik" in s.entity_id][0]
        res = await real(hass, "hej", None, Context(), "pl", agent)
        assert "zacięło" in res.response.speech["plain"]["speech"]
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_godzina_po_polsku():
    from datetime import datetime
    from custom_components.domownik.zegar import PYTANIE, slownie
    assert slownie(datetime(2026, 1, 1, 19, 43)) == "dziewiętnasta czterdzieści trzy"
    assert slownie(datetime(2026, 1, 1, 7, 5)) == "siódma zero pięć"
    assert PYTANIE.search("Która godzina?")
    assert PYTANIE.search("która jest?")
    assert PYTANIE.search("Któraś godzina?")
    assert not PYTANIE.search("która jest najlepsza lampa")
