"""Przełączniki Ducha: „Daj mi spokój”, „Sam zagaduje”, „Internet w rozmowie”."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED
from .encje import DuchEncja, wspolne


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    e = [SamZagaduje(eng)]
    if wspolne(hass, entry.entry_id):
        e += [Spokoj(eng), Internet(eng)]
    async_add_entities(e)


def _st(hass):
    from .rece import _store  # noqa: PLC0415

    return _store(hass)


def _save(hass):
    from .rece import _save as z  # noqa: PLC0415

    z(hass)
    async_dispatcher_send(hass, SIGNAL_UPDATED)


class Spokoj(DuchEncja, SwitchEntity):
    def __init__(self, eng) -> None:
        super().__init__(eng, "spokoj", "🤫 Daj mi spokój", "mdi:account-voice-off")

    @property
    def is_on(self) -> bool:
        from .rzeczy import spokoj_teraz  # noqa: PLC0415

        return spokoj_teraz(self.hass)

    @property
    def extra_state_attributes(self):
        return {"do": _st(self.hass).get("spokoj_do")}

    async def async_turn_on(self, **kw) -> None:
        _st(self.hass)["spokoj_do"] = dt_util.now().replace(hour=23, minute=59).isoformat(timespec="minutes")
        _save(self.hass)

    async def async_turn_off(self, **kw) -> None:
        _st(self.hass).pop("spokoj_do", None)
        _save(self.hass)


class Internet(DuchEncja, SwitchEntity):
    def __init__(self, eng) -> None:
        super().__init__(eng, "internet", "🌍 Internet w rozmowie", "mdi:web")

    @property
    def is_on(self) -> bool:
        return not _st(self.hass).get("internet_off")

    async def async_turn_on(self, **kw) -> None:
        _st(self.hass).pop("internet_off", None)
        _save(self.hass)

    async def async_turn_off(self, **kw) -> None:
        _st(self.hass)["internet_off"] = True
        _save(self.hass)


class SamZagaduje(DuchEncja, SwitchEntity):
    def __init__(self, eng) -> None:
        super().__init__(eng, "sam_zagaduje", "💬 Sam zagaduje", "mdi:chat-processing-outline")

    @property
    def is_on(self) -> bool:
        return bool(self.engine.options.get("proactive"))

    async def async_turn_on(self, **kw) -> None:
        self.engine.ustaw("proactive", True)

    async def async_turn_off(self, **kw) -> None:
        self.engine.ustaw("proactive", False)
