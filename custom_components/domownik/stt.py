"""👂 Ucho Ducha – ten sam słuch (Gemini), ale Duch przy okazji słyszy, JAK mówisz.

Przepuszcza dźwięk bez zmian do „Słuchu Ducha” i mierzy głośność wypowiedzi:
szept → Duch odpowiada szeptem, krzyk przez hałas → mówi głośniej.
Gdy coś pójdzie nie tak z pomiarem, słuch działa dalej jak dawniej.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterable

from homeassistant.components import stt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import glos, sytuacja

_LOGGER = logging.getLogger(__name__)
ZRODLO = "stt.sluch_ducha"
_KLUCZ = "domownik_ucho_wpis"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    wpis = hass.data.get(_KLUCZ)
    if wpis and wpis != entry.entry_id and hass.config_entries.async_get_entry(wpis):
        return  # jedno ucho na dom
    hass.data[_KLUCZ] = entry.entry_id
    async_add_entities([UchoDucha(hass)])


class UchoDucha(stt.SpeechToTextEntity):
    _attr_name = "Ucho Ducha"
    _attr_unique_id = "domownik_ucho_ducha"
    _attr_icon = "mdi:ear-hearing"

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass

    def _zrodlo(self):
        try:
            return stt.async_get_speech_to_text_entity(self.hass, ZRODLO)
        except Exception:  # noqa: BLE001
            return None

    def _z(self, nazwa, domyslne):
        e = self._zrodlo()
        return getattr(e, nazwa) if e is not None else domyslne

    @property
    def supported_languages(self) -> list[str]:
        return self._z("supported_languages", ["pl-PL"])

    @property
    def supported_formats(self):
        return self._z("supported_formats", [stt.AudioFormats.WAV])

    @property
    def supported_codecs(self):
        return self._z("supported_codecs", [stt.AudioCodecs.PCM])

    @property
    def supported_bit_rates(self):
        return self._z("supported_bit_rates", [stt.AudioBitRates.BITRATE_16])

    @property
    def supported_sample_rates(self):
        return self._z("supported_sample_rates", [stt.AudioSampleRates.SAMPLERATE_16000])

    @property
    def supported_channels(self):
        return self._z("supported_channels", [stt.AudioChannels.CHANNEL_MONO])

    @property
    def audio_processing(self):
        e = self._zrodlo()
        return e.audio_processing if e is not None and hasattr(e, "audio_processing") else super().audio_processing

    async def async_process_audio_stream(
        self, metadata: stt.SpeechMetadata, stream: AsyncIterable[bytes]
    ) -> stt.SpeechResult:
        zrodlo = self._zrodlo()
        if zrodlo is None:
            _LOGGER.warning("Ucho Ducha: brak %s", ZRODLO)
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        ramki: list[float] = []
        surowe = bytearray()
        pcm = metadata.codec == stt.AudioCodecs.PCM and metadata.bit_rate == stt.AudioBitRates.BITRATE_16

        async def przez() -> AsyncIterable[bytes]:
            async for kawalek in stream:
                if pcm and len(ramki) < 3000:
                    try:
                        ramki.append(sytuacja.glosnosc_pcm(kawalek))
                    except Exception:  # noqa: BLE001
                        pass
                if pcm and len(surowe) < glos.MAX_BAJTOW:
                    surowe.extend(kawalek)
                yield kawalek

        metoda = getattr(zrodlo, "internal_async_process_audio_stream", None) or zrodlo.async_process_audio_stream
        wynik = await metoda(metadata, przez())
        try:
            if ramki and wynik.text:
                db = sytuacja.glosnosc_mowy(ramki)
                poziom = sytuacja.zapisz_pomiar(self.hass, "dom", db)
                _LOGGER.debug("Ucho Ducha: %.1f dBFS → %s", db, poziom)
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Ucho Ducha: pomiar pominięty", exc_info=True)
        glos.zapamietaj_ostatni(self.hass, None)
        if surowe and wynik.text:
            try:
                wek = await self.hass.async_add_executor_job(glos.odcisk, bytes(surowe))
                glos.zapamietaj_ostatni(self.hass, wek)
            except Exception:  # noqa: BLE001
                _LOGGER.debug("Ucho Ducha: odcisk głosu pominięty", exc_info=True)
        return wynik

    @property
    def extra_state_attributes(self):
        o = self.hass.data.get(sytuacja.KLUCZ, {}).get("ostatni")
        return {"zrodlo": ZRODLO, "ostatnio": o[0] if o else None, "ostatnio_db": round(o[1], 1) if o else None}
