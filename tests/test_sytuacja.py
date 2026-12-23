"""Wyczucie sytuacji: szept, ktoś śpi, dziennik poleceń, Ucho Ducha."""
import asyncio
import struct
from types import SimpleNamespace
from unittest.mock import MagicMock

import custom_components.domownik.sytuacja as s
from custom_components.domownik.conversation import ocena_polecenia


def _pcm(amp, n=1600):
    return struct.pack(f"<{n}h", *([amp, -amp] * (n // 2)))


def test_glosnosc_pcm():
    assert s.glosnosc_pcm(_pcm(16000)) > s.glosnosc_pcm(_pcm(300)) > -90


def test_szept_wzgledem_zwyklego_glosu():
    h = MagicMock(); h.data = {}
    for _ in range(6):
        s.zapisz_pomiar(h, "dom", -25.0)
    assert s.zapisz_pomiar(h, "dom", -38.0) == "szept"
    assert s.poziom_mowy(h) == "szept"
    assert s.glos_z_sytuacji(h) == ("ciszej", "[whispering]")
    assert s.zapisz_pomiar(h, "dom", -15.0) == "glosno"
    assert s.glos_z_sytuacji(h)[0] == "głośniej"


def _stany(slonce, swiatla_on, gra=False):
    st = {"sun.sun": SimpleNamespace(state=slonce)}
    h = MagicMock(); h.data = {}
    h.states.get.side_effect = st.get
    def wszystkie(dom):
        if dom == "light":
            return [SimpleNamespace(state="on")] * swiatla_on + [SimpleNamespace(state="off")] * 3
        return [SimpleNamespace(state="playing" if gra else "idle")]
    h.states.async_all.side_effect = wszystkie
    return h


def test_ktos_spi_z_sytuacji_nie_z_zegara():
    assert s.ktos_spi(_stany("below_horizon", 0)) is True
    assert s.ktos_spi(_stany("below_horizon", 3)) is False  # wieczór, światła się palą
    assert s.ktos_spi(_stany("below_horizon", 0, gra=True)) is False  # film leci
    assert s.ktos_spi(_stany("above_horizon", 0)) is False
    assert s.glos_z_sytuacji(_stany("below_horizon", 0)) == ("ciszej", "[soft tone]")
    assert s.glos_z_sytuacji(_stany("below_horizon", 4)) == (None, None)


def test_ocena_polecenia():
    assert ocena_polecenia("szybka", "Zgaszone.", 0.4) == "ok"
    assert ocena_polecenia("ai", "Nie zrozumiałem, możesz powtórzyć?", 2) == "niezrozumiane"
    assert ocena_polecenia("ai", "Jest 21 stopni.", 8) == "za_wolno"
    assert ocena_polecenia("blad", "", 1) == "blad"


def test_ucho_przepuszcza_dzwiek_i_mierzy():
    from homeassistant.components import stt
    import custom_components.domownik.stt as ucho

    odebrane = []

    class Zrodlo:
        async def async_process_audio_stream(self, metadata, stream):
            async for k in stream:
                odebrane.append(k)
            return stt.SpeechResult("zgaś światło", stt.SpeechResultState.SUCCESS)

    h = MagicMock(); h.data = {}
    e = ucho.UchoDucha(h)
    e._zrodlo = lambda: Zrodlo()
    meta = stt.SpeechMetadata(
        language="pl-PL", format=stt.AudioFormats.WAV, codec=stt.AudioCodecs.PCM,
        bit_rate=stt.AudioBitRates.BITRATE_16, sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
        channel=stt.AudioChannels.CHANNEL_MONO,
    )

    async def strumien():
        for a in (0, 8000, 9000, 0):
            yield _pcm(a)

    wynik = asyncio.run(e.async_process_audio_stream(meta, strumien()))
    assert wynik.text == "zgaś światło" and len(odebrane) == 4
    assert s.poziom_mowy(h) in ("normalnie", "glosno")
