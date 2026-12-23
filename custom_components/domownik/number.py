"""Gadatliwość Ducha: jak często sam zagaduje (1 prawie wcale – 5 gaduła)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode

from .const import DOMAIN
from .encje import DuchEncja


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([Gadatliwosc(hass.data[DOMAIN][entry.entry_id])])


class Gadatliwosc(DuchEncja, NumberEntity):
    _attr_native_min_value = 1
    _attr_native_max_value = 5
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    def __init__(self, eng) -> None:
        super().__init__(eng, "gadatliwosc", "🗣️ Gadatliwość", "mdi:account-voice")

    @property
    def native_value(self) -> float:
        return float(self.engine.options.get("gadatliwosc", 3))

    async def async_set_native_value(self, value: float) -> None:
        self.engine.ustaw("gadatliwosc", int(value))
