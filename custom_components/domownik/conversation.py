"""Domownik jako agent rozmowy w Assist (wybierasz go w Ustawienia → Asystenci głosowi)."""

from __future__ import annotations

from homeassistant.helpers.dispatcher import async_dispatcher_send

import re
from typing import Literal

from homeassistant.components import conversation
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import intent
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CONF_AGENT, DOMAIN, SIGNAL_UPDATED
from .context import house_snapshot, person_for_user
from .persona import build_prompt

_REMEMBER = re.compile(r"^\s*(?:hej\W+)?zapami[eę]taj(?:\s+sobie)?[\s,:]+(?P<fact>.+)$", re.I)
_FORGET = re.compile(r"^\s*zapomnij(?:\s+o)?[\s,:]+(?P<fact>.+)$", re.I)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    async_add_entities([DomownikAgent(hass, entry)])


class DomownikAgent(conversation.ConversationEntity):
    """Agent: charakter + pamięć + obraz domu, a myśli wybrany „mózg”."""

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self._attr_unique_id = f"{entry.entry_id}_agent"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": entry.title,
            "manufacturer": "Domownik AI",
            "model": "Silnik osobowości",
        }

    @property
    def supported_languages(self) -> list[str] | Literal["*"]:
        return MATCH_ALL

    @property
    def _engine(self):
        return self.hass.data[DOMAIN][self.entry.entry_id]

    async def async_process(
        self, user_input: conversation.ConversationInput
    ) -> conversation.ConversationResult:
        engine = self._engine
        opts = engine.options
        person = person_for_user(self.hass, user_input.context.user_id)
        text = user_input.text
        note = ""

        if m := _REMEMBER.match(text):
            engine.memory.add_fact(m["fact"], person, importance=4)
            note = (
                f"\nWŁAŚNIE ZAPISAŁEŚ W PAMIĘCI: „{m['fact']}”. Potwierdź krótko, "
                "po swojemu, że zapamiętałeś, i ewentualnie powiedz, co z tym zrobisz."
            )
        elif m := _FORGET.match(text):
            n = engine.memory.forget(m["fact"])
            note = f"\nWŁAŚNIE USUNĄŁEŚ Z PAMIĘCI {n} wpis(ów) o: „{m['fact']}”. Potwierdź krótko."

        if note:
            async_dispatcher_send(self.hass, SIGNAL_UPDATED)
        memory_text, history_text = engine.memory.recall(person, text)
        prompt = build_prompt(
            name=opts["name"],
            persona=opts["persona"],
            persona_custom=opts["persona_custom"],
            humor=opts["humor"],
            person_name=person,
            memory_text=memory_text,
            context_text=house_snapshot(self.hass),
            history_text=history_text,
        ) + note
        if user_input.extra_system_prompt:
            prompt += "\n\n" + user_input.extra_system_prompt

        brain = opts[CONF_AGENT]
        if brain == self.entity_id:  # zabezpieczenie przed pętlą
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech("Nie mam wybranego mózgu AI. Ustaw go w opcjach Domownika.")
            return conversation.ConversationResult(
                response=response, conversation_id=user_input.conversation_id
            )

        result = await conversation.async_converse(
            self.hass,
            text=text,
            conversation_id=user_input.conversation_id,
            context=user_input.context,
            language=user_input.language,
            agent_id=brain,
            device_id=user_input.device_id,
            satellite_id=user_input.satellite_id,
            extra_system_prompt=prompt,
        )
        answer = result.response.speech.get("plain", {}).get("speech", "")
        engine.memory.add_episode(person, text, answer)
        return result
