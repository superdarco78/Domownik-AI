"""Gadatliwość Ducha: jak często sam zagaduje (1 prawie wcale – 5 gaduła)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode

from .const import DOMAIN
from .encje import DuchEncja


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    from .encje import wspolne  # noqa: PLC0415

    e = [Gadatliwosc(eng)]
    if wspolne(hass, entry.entry_id):
        e.append(GlosnoscNocna(eng))
    async_add_entities(e)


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


class GlosnoscNocna(DuchEncja, NumberEntity):
    """Głośność Nabu w nocy (Duch ścisza sam, rano oddaje dzienną). Dawny suwak „Głośność nocna” z firmware."""

    _attr_native_min_value = 5
    _attr_native_max_value = 100
    _attr_native_step = 5
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    def __init__(self, eng) -> None:
        super().__init__(eng, "nabu_glos_noc", "🌙 Głośność Nabu w nocy", "mdi:volume-low")
        from homeassistant.const import EntityCategory  # noqa: PLC0415

        self._attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> float:
        return float(self.engine.options.get("nabu_glos_noc", 30))

    async def async_set_native_value(self, value: float) -> None:
        self.engine.ustaw("nabu_glos_noc", int(value))
