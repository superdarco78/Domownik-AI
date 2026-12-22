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
            seen["prompt"] = extra_system_prompt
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
