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


_NOWE = {
    "gadatliwosc": (3, lambda: sel.NumberSelector(sel.NumberSelectorConfig(min=1, max=5, step=1, mode="slider"))),
    "liczby": ("mieszane", lambda: sel.SelectSelector(sel.SelectSelectorConfig(
        options=["mieszane", "dokladnie", "po_ludzku"], translation_key="liczby"))),
    "noc_tylko_panel": (True, sel.BooleanSelector),
    "noc_z_sytuacji": (True, sel.BooleanSelector),
    "samonaprawa": (True, sel.BooleanSelector),
    "pamiec_rzeczy": (True, sel.BooleanSelector),
    "internet": (True, sel.BooleanSelector),
    "okazje": (True, sel.BooleanSelector),
    "straznik": (True, sel.BooleanSelector),
    "imie": ("rzadko", lambda: sel.SelectSelector(sel.SelectSelectorConfig(
        options=["rzadko", "nigdy", "czesto"], translation_key="imie"))),
    "dopytywanie": ("nigdy", lambda: sel.SelectSelector(sel.SelectSelectorConfig(
        options=["nigdy", "przy_watpliwosci"], translation_key="dopytywanie"))),
    "tempo": ("normalnie", lambda: sel.SelectSelector(sel.SelectSelectorConfig(
        options=["normalnie", "wolniej", "szybciej"], translation_key="tempo"))),
    "wtracenia": (True, sel.BooleanSelector),
    "zart_dnia": (False, sel.BooleanSelector),
    "ciekawostki": (False, sel.BooleanSelector),
    "dzieci_prosciej": (True, sel.BooleanSelector),
    "goscie_prywatnosc": (True, sel.BooleanSelector),
    "luzna_rozmowa": (True, sel.BooleanSelector),
    "szept_z_sytuacji": (True, sel.BooleanSelector),
    "emocje_w_glosie": (True, sel.BooleanSelector),
    "powitanie_rano": (True, sel.BooleanSelector),
    "przypomnienia_zdarzen": (True, sel.BooleanSelector),
    "przyciszanie": (True, sel.BooleanSelector),
    "odcisk_glosu": (True, sel.BooleanSelector),
    "weryfikacja": (True, sel.BooleanSelector),
    "rozmowa_ciagla": (True, sel.BooleanSelector),
    "najpierw_mowa": (True, sel.BooleanSelector),
    "szybkie_ucho": (True, sel.BooleanSelector),
    "filtr_telewizora": (True, sel.BooleanSelector),
    "filtr_glosu_tv": (True, sel.BooleanSelector),
    "nabu_gesty": (True, sel.BooleanSelector),
    "nabu_pierscien": (True, sel.BooleanSelector),
    "nabu_alarm": (True, sel.BooleanSelector),
    "nabu_pytania": (True, sel.BooleanSelector),
    "nabu_pogoda": (True, sel.BooleanSelector),
    # pokrętło Nabu: które urządzenia steruje każdy tryb (puste = wszystkie z pokoju głośnika)
    "pokretlo_swiatlo": ([], lambda: sel.EntitySelector(sel.EntitySelectorConfig(domain="light", multiple=True))),
    "pokretlo_grzanie": ([], lambda: sel.EntitySelector(sel.EntitySelectorConfig(domain="climate", multiple=True))),
    "pokretlo_tv": ([], lambda: sel.EntitySelector(sel.EntitySelectorConfig(domain="media_player", multiple=True))),
    "pokretlo_rolety": ([], lambda: sel.EntitySelector(sel.EntitySelectorConfig(domain="cover", multiple=True))),
    # co Nabu mówi po obrocie; {pokoj} i {wartosc} podmieniane, puste = nic nie mówi
    "mowa_swiatlo": ("{pokoj}, światło {wartosc}", sel.TextSelector),
    "mowa_grzanie": ("{pokoj} {wartosc}", sel.TextSelector),
    "mowa_tv": ("", sel.TextSelector),
    "mowa_rolety": ("{pokoj}, rolety {wartosc}", sel.TextSelector),
    "pokretlo_sceny": ([], lambda: sel.EntitySelector(sel.EntitySelectorConfig(domain=["scene", "script"], multiple=True))),
}

DZIALY = {
    "charakter": ["name", "persona", "persona_custom", "humor", "length", "liczby", "gadatliwosc", "imie",
                  "wtracenia", "zart_dnia", "ciekawostki", "dzieci_prosciej"],
    "glos": ["tts_entity", "media_player", "notify_service", "tempo", "szept_z_sytuacji", "emocje_w_glosie",
             "przyciszanie"],
    "noc": ["noc_tylko_panel", "noc_z_sytuacji", "quiet_start", "quiet_end"],
    "nauka": ["samonaprawa", "pamiec_rzeczy", "odcisk_glosu", "weryfikacja", "dopytywanie", "ai_task_entity"],
    "internet": ["luzna_rozmowa", "rozmowa_ciagla", "najpierw_mowa", "szybkie_ucho", "filtr_telewizora", "filtr_glosu_tv", "internet", "proactive"],
    "pokretlo": ["pokretlo_swiatlo", "pokretlo_grzanie", "pokretlo_tv", "pokretlo_rolety", "pokretlo_sceny",
                 "mowa_swiatlo", "mowa_grzanie", "mowa_tv", "mowa_rolety", "nabu_gesty", "nabu_pierscien",
                 "nabu_alarm", "nabu_pytania", "nabu_pogoda"],
    "bezpieczenstwo": ["autonomy", "straznik", "goscie_prywatnosc"],
    "okazje": ["okazje", "powitanie_rano", "przypomnienia_zdarzen"],
    "mozgi": [CONF_AGENT, "agent_backup"],
}


def _dzial(hass, d: dict[str, Any], klucze: list[str]) -> vol.Schema:
    pelny = _schema(hass, d).schema
    out: dict = {}
    for k in klucze:
        if k in _NOWE:
            dom, selektor = _NOWE[k]
            out[vol.Optional(k, default=d.get(k, dom))] = selektor()
            continue
        for marker, selektor in pelny.items():
            if str(marker) == k:
                out[marker] = selektor
    return vol.Schema(out)


class DomownikOptionsFlow(OptionsFlow):
    """„Konfiguruj”: menu działów zamiast jednego długiego formularza."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(step_id="init", menu_options=list(DZIALY))

    def _obecne(self) -> dict[str, Any]:
        d = {**self.config_entry.data, **self.config_entry.options}
        try:  # to, co ustawiono w kreatorze panelu Duch
            from .rece import _engine  # noqa: PLC0415

            if (eng := _engine(self.hass)) is not None:
                d.update({k: v for k, v in eng.memory.data.get("ustawienia", {}).items()
                          if k.startswith(("pokretlo_", "mowa_"))})
        except Exception:  # noqa: BLE001
            pass
        return d

    async def _krok(self, dzial: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            if CONF_AGENT in user_input and _bad_agent(self.hass, user_input[CONF_AGENT]):
                errors[CONF_AGENT] = "petla"
            else:
                if "gadatliwosc" in user_input:
                    user_input["gadatliwosc"] = int(user_input["gadatliwosc"])
                try:  # zapis w Konfiguruj wygrywa z tym, co ustawiono w panelu/przełącznikach
                    from .rece import _engine  # noqa: PLC0415

                    if (eng := _engine(self.hass)) is not None:
                        ust = eng.memory.data.get("ustawienia", {})
                        for k in user_input:
                            if k.startswith(("pokretlo_", "mowa_")):
                                ust.pop(k, None)
                        eng.memory.save()
                except Exception:  # noqa: BLE001
                    pass
                return self.async_create_entry(data={**self.config_entry.options, **user_input})
        return self.async_show_form(step_id=dzial, data_schema=_dzial(self.hass, self._obecne(), DZIALY[dzial]),
                                    errors=errors)

    async def async_step_charakter(self, user_input=None):
        return await self._krok("charakter", user_input)

    async def async_step_glos(self, user_input=None):
        return await self._krok("glos", user_input)

    async def async_step_noc(self, user_input=None):
        return await self._krok("noc", user_input)

    async def async_step_nauka(self, user_input=None):
        return await self._krok("nauka", user_input)

    async def async_step_internet(self, user_input=None):
        return await self._krok("internet", user_input)

    async def async_step_pokretlo(self, user_input=None):
        return await self._krok("pokretlo", user_input)

    async def async_step_bezpieczenstwo(self, user_input=None):
        return await self._krok("bezpieczenstwo", user_input)

    async def async_step_okazje(self, user_input=None):
        return await self._krok("okazje", user_input)

    async def async_step_mozgi(self, user_input=None):
        return await self._krok("mozgi", user_input)
