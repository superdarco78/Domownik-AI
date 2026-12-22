"""👻 Głos Ducha – jeden głos TTS z automatycznym zapasem.

Najpierw własny głos z Fish Audio (jeśli jest), potem Gemini TTS (polski głos +
styl „na luzie”), a przy błędzie, limicie
albo zbyt długim czekaniu sam przechodzi na Marka z Nabu Casa. Po błędzie
limitu (429) przez 10 minut od razu mówi Markiem, żeby nie czekać na próżno.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from homeassistant.components import tts
from homeassistant.components.tts import TextToSpeechEntity, TtsAudioType, Voice
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

_LOGGER = logging.getLogger(__name__)

FISH = "tts.glos_ducha_fish"  # własny głos z Fish Audio (gdy jest)
GLOWNY = "tts.google_ai_tts"
ZAPAS = "tts.home_assistant_cloud"
ZAPAS_GLOS = "MarekNeural"
DOMYSLNY_GLOS = "pl-pl-podcaster-1"
DOMYSLNY_STYL = (
    "Mów naturalnie i swobodnie, jak kumpel w domu: na luzie, ciepło, "
    "w normalnym tempie, z lekkim uśmiechem w głosie. Czysta polszczyzna."
)
CZEKAJ_S = 15
PRZERWA_PO_LIMICIE_S = 600
_KLUCZ = "domownik_glos"


def _stan(hass: HomeAssistant) -> dict:
    return hass.data.setdefault(_KLUCZ, {"przerwa_do": 0.0, "ostatnio": None, "wpis": None})


async def async_mow(
    hass: HomeAssistant, tekst: str, jezyk: str = "pl-PL", glos: str | None = None, styl: str | None = None
) -> tuple[str, bytes, str]:
    """Zwraca (rozszerzenie, dźwięk, źródło): fish → gemini → marek. Podany głos = od razu Gemini."""
    st = _stan(hass)
    powod = ""
    if not glos and hass.states.get(FISH) and time.monotonic() >= st.get("fish_przerwa_do", 0.0):
        try:
            mid = tts.generate_media_source_id(hass, tekst, FISH, "Any", {}, cache=True)
            async with asyncio.timeout(CZEKAJ_S):
                ext, dane = await tts.async_get_media_source_audio(hass, mid)
            st["ostatnio"] = "fish"
            return ext, dane, "fish"
        except Exception as err:  # noqa: BLE001
            if any(s in str(err).lower() for s in ("429", "402", "quota", "balance", "limit")):
                st["fish_przerwa_do"] = time.monotonic() + PRZERWA_PO_LIMICIE_S
            _LOGGER.warning("Głos Fish nie odpowiedział (%s) – próbuję Gemini", str(err)[:200])
    if time.monotonic() >= st["przerwa_do"] and hass.states.get(GLOWNY):
        opcje: dict[str, Any] = {"voice": glos or DOMYSLNY_GLOS}
        if styl is None:
            try:
                from . import nastroj  # noqa: PLC0415

                styl = nastroj.styl_glosu_teraz(hass) or nastroj.pora(dt_util.now())[2]
            except Exception:  # noqa: BLE001
                styl = DOMYSLNY_STYL
        if styl:
            opcje["style"] = styl
        try:
            mid = tts.generate_media_source_id(hass, tekst, GLOWNY, "pl-PL", opcje, cache=True)
            async with asyncio.timeout(CZEKAJ_S):
                ext, dane = await tts.async_get_media_source_audio(hass, mid)
            st["ostatnio"] = "gemini"
            return ext, dane, "gemini"
        except Exception as err:  # noqa: BLE001 – każdy błąd = mówimy Markiem
            powod = str(err)
            if any(s in powod.lower() for s in ("429", "quota", "exhausted", "limit")):
                st["przerwa_do"] = time.monotonic() + PRZERWA_PO_LIMICIE_S
            _LOGGER.warning("Głos Gemini nie odpowiedział (%s) – mówię Markiem", powod[:200])
    mid = tts.generate_media_source_id(hass, tekst, ZAPAS, "pl-PL", {"voice": ZAPAS_GLOS}, cache=True)
    ext, dane = await tts.async_get_media_source_audio(hass, mid)
    st["ostatnio"] = "marek"
    return ext, dane, "marek"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    st = _stan(hass)
    if st["wpis"] and st["wpis"] != entry.entry_id and hass.config_entries.async_get_entry(st["wpis"]):
        return  # jeden Głos Ducha na cały dom
    st["wpis"] = entry.entry_id
    async_add_entities([GlosDucha(hass)])


class GlosDucha(TextToSpeechEntity):
    _attr_name = "Głos Ducha"
    _attr_unique_id = "domownik_glos_ducha"
    _attr_icon = "mdi:account-voice"
    _attr_supported_languages = ["pl-PL"]
    _attr_default_language = "pl-PL"
    _attr_supported_options = ["voice", "style"]

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    @property
    def default_options(self) -> dict[str, Any]:
        return {"voice": DOMYSLNY_GLOS}

    @callback
    def async_get_supported_voices(self, language: str) -> list[Voice] | None:
        glowny = None
        try:
            glowny = self.hass.data[tts.DATA_COMPONENT].get_entity(GLOWNY)
        except Exception:  # noqa: BLE001
            pass
        if glowny is None:
            return [Voice(DOMYSLNY_GLOS, "Podcaster 1 (male)")]
        glosy = glowny.async_get_supported_voices("pl-PL") or []
        polskie = [v for v in glosy if v.voice_id.startswith("pl-pl-") and "(male)" in v.name]
        reszta = [v for v in glosy if v not in polskie]
        return polskie + reszta

    async def async_get_tts_audio(self, message: str, language: str, options: dict[str, Any]) -> TtsAudioType:
        ext, dane, _ = await async_mow(self.hass, message, language, options.get("voice"), options.get("style"))
        return ext, dane

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        st = _stan(self.hass)
        return {"ostatnio_mowil": st.get("ostatnio"), "glowny": GLOWNY, "zapas": f"{ZAPAS} ({ZAPAS_GLOS})"}
