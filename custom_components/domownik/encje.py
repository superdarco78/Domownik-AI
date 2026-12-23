"""Wspólna baza encji urządzenia „Domowy Duch” + kto ma wspólne (jedne na dom) encje."""

from __future__ import annotations

from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, SIGNAL_UPDATED

_KLUCZ_WSPOLNE = f"{DOMAIN}_wspolne_wpis"


def wspolne(hass, entry_id: str) -> bool:
    """Jedne na dom (cisza, internet, rzeczy) – przy pierwszym wpisie Ducha."""
    wpisy = [e for e in hass.config_entries.async_entries(DOMAIN) if not e.disabled_by]
    if not wpisy:
        return True
    glowny = min(wpisy, key=lambda e: (str(getattr(e, "created_at", "")), e.entry_id))
    return glowny.entry_id == entry_id


class DuchEncja(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, engine, klucz: str, nazwa: str, ikona: str) -> None:
        self.engine = engine
        self._attr_unique_id = f"{engine.entry.entry_id}_{klucz}"
        self._attr_name = nazwa
        self._attr_icon = ikona
        self._attr_device_info = {"identifiers": {(DOMAIN, engine.entry.entry_id)}}

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATED, self.async_write_ha_state))
