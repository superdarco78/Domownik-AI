"""Głos Ducha: Gemini, a przy błędzie sam Marek."""
import asyncio
from unittest.mock import MagicMock, patch

import custom_components.domownik.tts as g


def _hass():
    h = MagicMock()
    h.data = {}
    h.states.get.side_effect = lambda e: None if e == g.FISH else object()
    return h


def _run(blad):
    async def audio(hass, mid):
        if mid[0] == g.GLOWNY and blad:
            raise RuntimeError(blad)
        return "wav", mid[0].encode()

    with patch.object(g.tts, "generate_media_source_id", side_effect=lambda h, t, e, l, o, cache: (e, o)), patch.object(
        g.tts, "async_get_media_source_audio", side_effect=audio
    ):
        h = _hass()
        wynik = asyncio.run(g.async_mow(h, "cześć"))
        return h, wynik


def test_gemini_ok():
    _, (ext, dane, zr) = _run(None)
    assert zr == "gemini" and dane == g.GLOWNY.encode()


def test_blad_marek_i_przerwa():
    h, (_, dane, zr) = _run("429 RESOURCE_EXHAUSTED")
    assert zr == "marek" and dane == g.ZAPAS.encode()
    assert h.data[g._KLUCZ]["przerwa_do"] > 0


def test_fish_pierwszy():
    async def audio(hass, mid):
        return "mp3", mid[0].encode()

    with patch.object(g.tts, "generate_media_source_id", side_effect=lambda h, t, e, l, o, cache: (e, o)), patch.object(
        g.tts, "async_get_media_source_audio", side_effect=audio
    ):
        h = MagicMock()
        h.data = {}
        h.states.get.return_value = object()
        assert asyncio.run(g.async_mow(h, "cześć"))[2] == "fish"


def test_fish_wolny_od_razu_marek():
    async def audio(hass, mid):
        if mid[0] == g.FISH:
            await asyncio.sleep(10)
        return "mp3", mid[0].encode()

    with patch.object(g, "CZEKAJ_FISH_S", 0.05), patch.object(
        g.tts, "generate_media_source_id", side_effect=lambda h, t, e, l, o, cache: (e, o)
    ), patch.object(g.tts, "async_get_media_source_audio", side_effect=audio):
        h = MagicMock()
        h.data = {}
        h.states.get.return_value = object()
        assert asyncio.run(g.async_mow(h, "cześć"))[2] == "marek"
        # w przerwie Fisha też od razu Marek, bez wolnego Gemini
        assert asyncio.run(g.async_mow(h, "drugie"))[2] == "marek"
