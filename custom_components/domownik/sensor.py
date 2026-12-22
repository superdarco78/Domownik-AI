"""Czujniki: propozycje i pamięć (do kart na pulpicie)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN, SIGNAL_UPDATED


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    engine = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([ProposalsSensor(engine), MemorySensor(engine)])


class _Base(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, engine) -> None:
        self.engine = engine
        self._attr_device_info = {"identifiers": {(DOMAIN, engine.entry.entry_id)}}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self.async_write_ha_state)
        )


class ProposalsSensor(_Base):
    _attr_translation_key = "propozycje"
    _attr_icon = "mdi:lightbulb-on-outline"

    def __init__(self, engine) -> None:
        super().__init__(engine)
        self._attr_unique_id = f"{engine.entry.entry_id}_propozycje"

    @property
    def native_value(self) -> int:
        return sum(
            1 for p in self.engine.memory.data["proposals"].values() if p["status"] in ("new", "later", "asked")
        )

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "propozycje": [
                {k: p[k] for k in ("id", "title", "days", "of", "score", "status")}
                for p in self.engine.memory.data["proposals"].values()
            ]
        }


class MemorySensor(_Base):
    _attr_translation_key = "pamiec"
    _attr_icon = "mdi:brain"

    def __init__(self, engine) -> None:
        super().__init__(engine)
        self._attr_unique_id = f"{engine.entry.entry_id}_pamiec"

    @property
    def native_value(self) -> int:
        return len(self.engine.memory.data["facts"])

    @property
    def extra_state_attributes(self) -> dict:
        d = self.engine.memory.data
        return {
            "fakty": [f"({f['who']}) {f['text']}" for f in d["facts"][-30:]],
            "ostatnie_dni": d["days"][-5:],
            "nastroj": self.engine.dusza.opis_nastroju(),
            "nastroj_pad": self.engine.dusza.serce.stan(),
            "osobowosc_big_five": self.engine.dusza.osobowosc.stan(),
            "nauczone_reakcje": self.engine.dusza.nagroda.q,
            "rozpoznane_urzadzenia": d.get("devices", {}),
            "mysli_silnika": d.get("mysli", [])[-10:],
            "zaufanie": d.get("dusza", {}).get("zaufanie", {}),
        }
