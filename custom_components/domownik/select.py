"""Wybory Ducha: charakter, humor, liczby."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity

from .const import DOMAIN, HUMOR_LEVELS, PERSONAS
from .encje import DuchEncja

_CHARAKTER = {"kumpel": "Kumpel", "luzak": "Luzak", "zadziorny": "Zadziorny", "cieply": "Ciepły",
              "gawedziarz": "Gawędziarz", "lokaj": "Lokaj", "konkretny": "Konkretny", "wlasny": "Własny"}
_HUMOR = {"brak": "Bez żartów", "troche": "Trochę", "duzo": "Dużo"}
_ODPOWIEDZ = {"nabu": "Nabu", "glosnik": "Głośnik w pokoju", "oba": "Nabu i głośnik"}
_CO_SCISZAC = {"oba": "TV i muzyka", "tv": "Tylko TV", "muzyka": "Tylko muzyka"}
_JAK_SCISZAC = {"wycisz": "Wycisz całkiem", "przycisz": "Przycisz (do 30%)"}
_LICZBY = {"mieszane": "Raz tak, raz tak", "dokladnie": "Dokładnie", "po_ludzku": "Po ludzku"}


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    eng = hass.data[DOMAIN][entry.entry_id]
    e = [
        Wybor(eng, "persona", "🎭 Charakter", "mdi:drama-masks", {k: _CHARAKTER.get(k, k) for k in PERSONAS}),
        Wybor(eng, "humor", "😄 Humor", "mdi:emoticon-happy-outline", {k: _HUMOR.get(k, k) for k in HUMOR_LEVELS}),
        Wybor(eng, "liczby", "🔢 Liczby", "mdi:numeric", _LICZBY, domyslne="mieszane"),
    ]
    from .encje import wspolne  # noqa: PLC0415

    if wspolne(hass, entry.entry_id):
        e.append(Wybor(eng, "nabu_odpowiedz", "🔊 Nabu odpowiada na", "mdi:speaker-wireless", _ODPOWIEDZ,
                       domyslne="nabu"))
        e.append(Wybor(eng, "co_sciszac", "🔇 Gdy Nabu słucha – co ściszać", "mdi:television-off", _CO_SCISZAC,
                       domyslne="oba"))
        e.append(Wybor(eng, "jak_sciszac", "🔇 Gdy Nabu słucha – jak ściszać", "mdi:volume-off", _JAK_SCISZAC,
                       domyslne="wycisz"))
    async_add_entities(e)


class Wybor(DuchEncja, SelectEntity):
    def __init__(self, eng, klucz, nazwa, ikona, mapa: dict[str, str], domyslne: str | None = None) -> None:
        super().__init__(eng, f"wybor_{klucz}", nazwa, ikona)
        self._klucz, self._mapa, self._dom = klucz, mapa, domyslne
        self._attr_options = list(mapa.values())

    @property
    def current_option(self):
        v = self.engine.options.get(self._klucz, self._dom)
        return self._mapa.get(v)

    async def async_select_option(self, option: str) -> None:
        klucz = next(k for k, v in self._mapa.items() if v == option)
        self.engine.ustaw(self._klucz, klucz)
