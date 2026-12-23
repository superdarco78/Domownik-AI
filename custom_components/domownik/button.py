"""Przyciski Ducha."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity

from .const import DOMAIN
from .encje import DuchEncja, wspolne


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    if wspolne(hass, entry.entry_id):
        async_add_entities([NocnyPrzeglad(eng)])


class NocnyPrzeglad(DuchEncja, ButtonEntity):
    def __init__(self, eng) -> None:
        super().__init__(eng, "nocny_przeglad", "🌙 Zrób przegląd teraz", "mdi:weather-night")

    async def async_press(self) -> None:
        from . import noc  # noqa: PLC0415

        await noc.nocna_samonaprawa(self.hass)
