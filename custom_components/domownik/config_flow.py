"""Kreator: mózg → charakter → głos i powiadomienia → co wolno."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import (
    LENGTHS,
    AUTONOMY_LEVELS,
    CONF_AGENT,
    DEFAULTS,
    DOMAIN,
    HUMOR_LEVELS,
    PERSONAS,
)

CONF_AI_TASK = "ai_task_entity"


def _schema(hass, d: dict[str, Any], with_agent: bool = True) -> vol.Schema:
    notify = sorted(f"notify.{s}" for s in hass.services.async_services().get("notify", {}))
    fields: dict = {}
    if with_agent:
        fields[vol.Required(CONF_AGENT, default=d.get(CONF_AGENT, vol.UNDEFINED))] = sel.EntitySelector(
            sel.EntitySelectorConfig(domain="conversation")
        )
    fields[vol.Optional("agent_backup", default=d.get("agent_backup", vol.UNDEFINED))] = sel.EntitySelector(
        sel.EntitySelectorConfig(domain="conversation")
    )
    fields.update(
        {
            vol.Required("name", default=d.get("name", DEFAULTS["name"])): sel.TextSelector(),
            vol.Required("persona", default=d.get("persona", DEFAULTS["persona"])): sel.SelectSelector(
                sel.SelectSelectorConfig(options=PERSONAS, translation_key="persona")
            ),
            vol.Optional("persona_custom", default=d.get("persona_custom", "")): sel.TextSelector(
                sel.TextSelectorConfig(multiline=True)
            ),
            vol.Required("humor", default=d.get("humor", DEFAULTS["humor"])): sel.SelectSelector(
                sel.SelectSelectorConfig(options=HUMOR_LEVELS, translation_key="humor")
            ),
            vol.Required("length", default=d.get("length", DEFAULTS["length"])): sel.SelectSelector(
                sel.SelectSelectorConfig(options=LENGTHS, translation_key="length")
            ),
            vol.Optional(CONF_AI_TASK, default=d.get(CONF_AI_TASK, vol.UNDEFINED)): sel.EntitySelector(
                sel.EntitySelectorConfig(domain="ai_task")
            ),
            vol.Optional("notify_service", default=d.get("notify_service", "")): sel.SelectSelector(
                sel.SelectSelectorConfig(options=[""] + notify, custom_value=True)
            ),
            vol.Optional("tts_entity", default=d.get("tts_entity", vol.UNDEFINED)): sel.EntitySelector(
                sel.EntitySelectorConfig(domain="tts")
            ),
            vol.Optional("media_player", default=d.get("media_player", vol.UNDEFINED)): sel.EntitySelector(
                sel.EntitySelectorConfig(domain="media_player")
            ),
            vol.Required("proactive", default=d.get("proactive", True)): sel.BooleanSelector(),
            vol.Required("autonomy", default=d.get("autonomy", DEFAULTS["autonomy"])): sel.SelectSelector(
                sel.SelectSelectorConfig(options=AUTONOMY_LEVELS, translation_key="autonomy")
            ),
            vol.Required("quiet_start", default=d.get("quiet_start", DEFAULTS["quiet_start"])): sel.TimeSelector(),
            vol.Required("quiet_end", default=d.get("quiet_end", DEFAULTS["quiet_end"])): sel.TimeSelector(),
        }
    )
    return vol.Schema(fields)


def _bad_agent(hass, agent: str) -> bool:
    """Mózgiem nie może być sam Domownik (pętla). Sprawdzamy po integracji, nie po nazwie."""
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    ent = er.async_get(hass).async_get(agent)
    return bool(ent and ent.platform == DOMAIN)


class DomownikConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if _bad_agent(self.hass, user_input[CONF_AGENT]):
                errors[CONF_AGENT] = "petla"
            else:
                return self.async_create_entry(title=user_input["name"], data=user_input)
        return self.async_show_form(
            step_id="user", data_schema=_schema(self.hass, user_input or {}), errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(entry: ConfigEntry) -> OptionsFlow:
        return DomownikOptionsFlow()


class DomownikOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if _bad_agent(self.hass, user_input[CONF_AGENT]):
                errors[CONF_AGENT] = "petla"
            else:
                return self.async_create_entry(data=user_input)
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(step_id="init", data_schema=_schema(self.hass, current), errors=errors)
