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
    from .encje import wspolne  # noqa: PLC0415

    e = [ProposalsSensor(engine), MemorySensor(engine), Nastroj(engine)]
    if wspolne(hass, entry.entry_id):
        e += [CzasOdpowiedzi(engine), Skutecznosc(engine), OstatniePolecenie(engine), OstatniaOdpowiedz(engine), Okazja(engine)]
    async_add_entities(e)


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


def _dzis(hass) -> list[dict]:
    from homeassistant.util import dt as dt_util  # noqa: PLC0415

    from .rece import _store  # noqa: PLC0415

    d = dt_util.now().date().isoformat()
    return [w for w in (_store(hass).get("dziennik_polecen") or []) if str(w.get("kiedy", "")).startswith(d)]


class _Nowy(_Base):
    def __init__(self, engine, klucz, nazwa, ikona) -> None:
        super().__init__(engine)
        self._attr_unique_id = f"{engine.entry.entry_id}_{klucz}"
        self._attr_name = nazwa
        self._attr_icon = ikona


class Nastroj(_Nowy):
    def __init__(self, engine) -> None:
        super().__init__(engine, "nastroj", "😊 Nastrój Ducha", "mdi:emoticon-outline")

    @property
    def native_value(self) -> str:
        return (self.engine.dusza.opis_nastroju() or "spokojny")[:250]


class CzasOdpowiedzi(_Nowy):
    _attr_native_unit_of_measurement = "s"

    def __init__(self, engine) -> None:
        super().__init__(engine, "czas_odpowiedzi", "⏱️ Czas odpowiedzi dziś", "mdi:timer-outline")

    @property
    def native_value(self):
        c = sorted(float(w.get("czas_s") or 0) for w in _dzis(self.hass) if w.get("czas_s") is not None)
        return round(c[len(c) // 2], 1) if c else None


class Skutecznosc(_Nowy):
    _attr_native_unit_of_measurement = "%"

    def __init__(self, engine) -> None:
        super().__init__(engine, "skutecznosc", "✅ Udane polecenia dziś", "mdi:check-circle-outline")

    @property
    def native_value(self):
        d = _dzis(self.hass)
        return round(100 * sum(w.get("ocena") in ("ok", "za_wolno") for w in d) / len(d)) if d else None

    @property
    def extra_state_attributes(self):
        d = _dzis(self.hass)
        o: dict = {}
        for w in d:
            o[w.get("ocena", "?")] = o.get(w.get("ocena", "?"), 0) + 1
        return {"rozmow_dzis": len(d), "oceny": o}


class OstatniePolecenie(_Nowy):
    def __init__(self, engine) -> None:
        super().__init__(engine, "ostatnie_polecenie", "🗨️ Ostatnie polecenie", "mdi:message-text-outline")

    @property
    def native_value(self):
        from .rece import _store  # noqa: PLC0415

        d = _store(self.hass).get("dziennik_polecen") or []
        return (d[-1].get("powiedzial") or "")[:250] if d else None

    @property
    def extra_state_attributes(self):
        from .rece import _store  # noqa: PLC0415

        d = _store(self.hass).get("dziennik_polecen") or []
        return {k: d[-1].get(k) for k in ("odpowiedz", "droga", "czas_s", "ocena", "kiedy", "duch")} if d else {}


class OstatniaOdpowiedz(_Nowy):
    """Co Duch ostatnio odpowiedział (też na Nabu) – dawny czujnik „Ostatnia odpowiedź” z firmware."""

    def __init__(self, engine) -> None:
        super().__init__(engine, "ostatnia_odpowiedz", "💬 Ostatnia odpowiedź", "mdi:message-reply-text-outline")

    @property
    def native_value(self):
        from .rece import _store  # noqa: PLC0415

        d = _store(self.hass).get("dziennik_polecen") or []
        return (d[-1].get("odpowiedz") or "")[:250] if d else None


class Okazja(_Nowy):
    def __init__(self, engine) -> None:
        super().__init__(engine, "okazja", "🎄 Najbliższa okazja", "mdi:party-popper")

    @property
    def native_value(self):
        from homeassistant.util import dt as dt_util  # noqa: PLC0415

        from .okazje import okazja  # noqa: PLC0415

        o = okazja(dt_util.now().date())
        if not o:
            return "brak"
        return f"{o[0]} ({['dziś', 'jutro', 'pojutrze'][o[2]]})"
