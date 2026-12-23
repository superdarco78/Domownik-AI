"""Przełączniki Ducha: „Daj mi spokój”, „Sam zagaduje”, „Internet w rozmowie”."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_UPDATED
from .encje import DuchEncja, wspolne


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    e = [SamZagaduje(eng)]
    if wspolne(hass, entry.entry_id):
        e += [Spokoj(eng), Internet(eng), *(Opcja(eng, *o) for o in OPCJE)]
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


# Opcje Ducha jako przełączniki na stronie urządzenia: każda nowa opcja z tej listy pojawia się sama
# po aktualizacji (bez ręcznego dodawania w HA). Zmiana działa od razu, bez przeładowania.
OPCJE = (
    ("nabu_gesty", "🔘 Nabu: gesty przycisku", "mdi:gesture-tap-button"),
    ("nabu_pierscien", "🎨 Nabu: kolor i poziom na pierścieniu", "mdi:circle-slice-8"),
    ("nabu_alarm", "🚨 Nabu: alarm na pierścieniu i dzwonek", "mdi:alarm-light"),
    ("nabu_pytania", "❓ Nabu: pytania tak/nie", "mdi:chat-question"),
    ("nabu_pogoda", "⛈️ Nabu: ostrzeżenia pogodowe", "mdi:weather-lightning-rainy"),
    ("rozmowa_ciagla", "💬 Ciągła rozmowa na głośniku", "mdi:account-voice"),
    ("filtr_telewizora", "📺 Nie reaguje na mowę z telewizora", "mdi:television-off"),
    ("filtr_glosu_tv", "🗣️ Przy włączonym TV słucha tylko znanych głosów", "mdi:account-voice-off"),
    ("szybkie_ucho", "👂 Szybki słuch prostych poleceń", "mdi:ear-hearing"),
    ("najpierw_mowa", "⚡ Mówi i robi naraz (proste polecenia)", "mdi:lightning-bolt"),
    ("przyciszanie", "🔉 Ściszaj TV i muzykę, gdy Nabu słucha lub mówi", "mdi:volume-low"),
    ("odcisk_glosu", "🧑 Poznaje głosy domowników", "mdi:account-music"),
    ("weryfikacja", "✔️ Sprawdza, czy polecenie zadziałało", "mdi:check-decagram"),
    ("poprawka_sluchu", "🎯 Poprawia przekręcone słowa (nazwy pokoi i urządzeń)", "mdi:text-search"),
    ("dom_deszcz", "🌧️ Ostrzega: zaraz deszcz, a okno otwarte", "mdi:weather-pouring"),
    ("dom_pranie", "🧺 Przypomina o praniu w bębnie", "mdi:washing-machine-alert"),
    ("dom_ups", "⚡ Mówi, gdy padnie prąd (UPS)", "mdi:power-plug-battery"),
    ("dom_baterie", "🔋 Tygodniowy przegląd baterii", "mdi:battery-alert-variant"),
    ("zagaduje", "🙋 Sam zagaduje (z wyczuciem, uczy się z reakcji)", "mdi:chat-processing"),
    ("lista_zrobionego", "✓ W telefonie linijka, co zrobił", "mdi:format-list-checks"),
    ("odkrywca", "💡 Szuka w nocy pomysłów i rozwiązań w internecie", "mdi:lightbulb-on"),
)


class Opcja(DuchEncja, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, eng, klucz: str, nazwa: str, ikona: str) -> None:
        super().__init__(eng, f"opcja_{klucz}", nazwa, ikona)
        self._klucz = klucz

    @property
    def is_on(self) -> bool:
        return bool(self.engine.options.get(self._klucz, True))

    async def async_turn_on(self, **kw) -> None:
        self.engine.ustaw(self._klucz, True)

    async def async_turn_off(self, **kw) -> None:
        self.engine.ustaw(self._klucz, False)
