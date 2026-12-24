"""👂 Ucho Ducha – ten sam słuch (Gemini), ale Duch przy okazji słyszy, JAK mówisz.

Przepuszcza dźwięk bez zmian do „Słuchu Ducha” i mierzy głośność wypowiedzi:
szept → Duch odpowiada szeptem, krzyk przez hałas → mówi głośniej.
Gdy coś pójdzie nie tak z pomiarem, słuch działa dalej jak dawniej.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterable

from homeassistant.components import stt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import glos, sytuacja

_LOGGER = logging.getLogger(__name__)
ZRODLO = "stt.sluch_ducha"
# Szybkie ucho: słuch Nabu Casa podaje tekst praktycznie w chwili końca mowy. Wygrywa tylko przy
# prostych poleceniach (światło, rolety, głośność); rozmowa zawsze czeka na dokładny słuch Gemini.
SZYBKIE_UCHO = "stt.home_assistant_cloud"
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

    def _chmura(self) -> bool:
        # Dariusz 24.12: słuch tylko przez chmurę Nabu Casa (Gemini nie jest potrzebne do słuchania).
        # Ucho zostaje pośrednikiem, żeby działał odcisk głosu i pomiar głośności.
        return bool(self._opcja("ucho_chmura", True))

    def _zrodlo(self):
        try:
            return stt.async_get_speech_to_text_entity(self.hass, SZYBKIE_UCHO if self._chmura() else ZRODLO)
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
        wynik = await self._wyscig(metadata, przez(), metoda)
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

    def _szybkie(self):
        if not self._opcja("szybkie_ucho", True):
            return None
        try:
            e = stt.async_get_speech_to_text_entity(self.hass, SZYBKIE_UCHO)
        except Exception:  # noqa: BLE001
            return None
        return e if e is not None and "pl-PL" in (e.supported_languages or []) else None

    def _opcja(self, klucz, domyslne):
        try:
            from .rece import _engine  # noqa: PLC0415

            e = _engine(self.hass)
            return e.options.get(klucz, domyslne) if e is not None else domyslne
        except Exception:  # noqa: BLE001
            return domyslne

    async def _wyscig(self, metadata, zrodlo_strumien, metoda):
        """Ten sam dźwięk idzie naraz do dwóch uszu. Proste polecenie bierzemy z szybszego."""
        szybkie = None if self._chmura() else self._szybkie()
        if szybkie is None:
            return await metoda(metadata, zrodlo_strumien)
        from .conversation import _NIE_SZYBKO, _SZYBKIE  # noqa: PLC0415

        kolejki = (asyncio.Queue(), asyncio.Queue())

        async def pompa() -> None:
            try:
                async for k in zrodlo_strumien:
                    for q in kolejki:
                        q.put_nowait(k)
            finally:
                for q in kolejki:
                    q.put_nowait(None)

        async def z(q) -> AsyncIterable[bytes]:
            while (k := await q.get()) is not None:
                yield k

        meta2 = stt.SpeechMetadata(
            language=metadata.language, format=metadata.format, codec=metadata.codec,
            bit_rate=metadata.bit_rate, sample_rate=metadata.sample_rate, channel=metadata.channel,
        )
        m2 = getattr(szybkie, "internal_async_process_audio_stream", None) or szybkie.async_process_audio_stream
        t_pompa = self.hass.async_create_task(pompa())
        t_dokladne = self.hass.async_create_task(metoda(metadata, z(kolejki[0])))
        t_szybkie = self.hass.async_create_task(m2(meta2, z(kolejki[1])))

        def polecenie(w) -> bool:
            t = (getattr(w, "text", None) or "").strip()
            return bool(t) and bool(_SZYBKIE.search(t)) and not _NIE_SZYBKO.search(t) and len(t.split()) <= 8

        try:
            czekam = {t_dokladne, t_szybkie}
            dokladne_puste = False
            while czekam:
                gotowe, czekam = await asyncio.wait(czekam, return_when=asyncio.FIRST_COMPLETED)
                if t_szybkie in gotowe and dokladne_puste and not t_szybkie.exception() and t_szybkie.result().text:
                    # dokładne ucho nic nie usłyszało (np. Gemini zwróciło pusto) – bierzemy chmurę Nabu Casa
                    _LOGGER.debug("Ucho Ducha: zapas z chmury: %s", t_szybkie.result().text)
                    return t_szybkie.result()
                if t_dokladne in gotowe:
                    w = t_dokladne.result() if not t_dokladne.exception() else None
                    if w is not None and w.text:
                        return w
                    if t_szybkie.done() and not t_szybkie.exception() and t_szybkie.result().text:
                        return t_szybkie.result()
                    if not czekam:
                        return w or stt.SpeechResult(None, stt.SpeechResultState.ERROR)
                    dokladne_puste = True
                    continue
                if t_szybkie in gotowe and not t_szybkie.exception() and polecenie(t_szybkie.result()):
                    _LOGGER.debug("Ucho Ducha: szybkie ucho wygrało: %s", t_szybkie.result().text)
                    return t_szybkie.result()
            return stt.SpeechResult(None, stt.SpeechResultState.ERROR)
        finally:
            for t in (t_dokladne, t_szybkie):
                if not t.done():
                    t.cancel()

    @property
    def extra_state_attributes(self):
        o = self.hass.data.get(sytuacja.KLUCZ, {}).get("ostatni")
        return {"zrodlo": SZYBKIE_UCHO if self._chmura() else ZRODLO, "ostatnio": o[0] if o else None, "ostatnio_db": round(o[1], 1) if o else None}
