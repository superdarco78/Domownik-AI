"""👻 Głos Ducha – jeden głos TTS z automatycznym zapasem.

Najpierw własny głos z Fish Audio (jeśli jest), potem Gemini TTS (polski głos +
styl „na luzie”), a przy błędzie, limicie
albo zbyt długim czekaniu sam przechodzi na Marka z Nabu Casa. Po błędzie
limitu (429) przez 10 minut od razu mówi Markiem, żeby nie czekać na próżno.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import AsyncGenerator
from typing import Any

from homeassistant.components import tts
from homeassistant.components.tts import TextToSpeechEntity, TtsAudioType, Voice

try:  # HA ≥ 2025.5: głos w kawałkach (zaczyna mówić po pierwszym zdaniu)
    from homeassistant.components.tts import TTSAudioRequest, TTSAudioResponse
except ImportError:  # pragma: no cover
    TTSAudioRequest = TTSAudioResponse = None  # type: ignore[assignment,misc]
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
CZEKAJ_FISH_S = 4  # darmowy Fish bywa w kolejce – po 4 s od razu szybki Marek, nie czekamy
PRZERWA_FISH_WOLNY_S = 120
PRZERWA_PO_LIMICIE_S = 600
_KLUCZ = "domownik_glos"


def _stan(hass: HomeAssistant) -> dict:
    return hass.data.setdefault(_KLUCZ, {"przerwa_do": 0.0, "ostatnio": None, "wpis": None})


def filtr_audio(glosnosc: str | None, tempo: str | None) -> str:
    """Zawsze równa, normalna głośność (loudnorm); „głośniej/ciszej/szybciej/wolniej” z autonauki."""
    cel = {"głośniej": -11, "ciszej": -19}.get(glosnosc or "", -14)
    f = f"loudnorm=I={cel}:TP=-1.0:LRA=11"
    t = {"szybciej": 1.12, "wolniej": 0.9}.get(tempo or "")
    if t:
        f += f",atempo={t}"
    return f


async def wyrownaj(hass: HomeAssistant, dane: bytes, glosnosc: str | None = None, tempo: str | None = None) -> bytes | None:
    """Przepuszcza nagranie przez ffmpeg: głośniej i równo, bez względu na to, który głos mówił."""
    try:
        from homeassistant.components.ffmpeg import get_ffmpeg_manager  # noqa: PLC0415

        binarka = get_ffmpeg_manager(hass).binary
    except Exception:  # noqa: BLE001
        binarka = "ffmpeg"
    proc = await asyncio.create_subprocess_exec(
        binarka, "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
        "-af", filtr_audio(glosnosc, tempo), "-ar", "44100", "-ac", "1", "-b:a", "128k",
        "-write_xing", "0", "-id3v2_version", "0", "-f", "mp3", "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(10):
            wyjscie, blad = await proc.communicate(dane)
    except TimeoutError:
        proc.kill()
        return None
    if proc.returncode != 0 or len(wyjscie) < 1000:
        _LOGGER.warning("ffmpeg nie wyrównał głosu: %s", (blad or b"")[:200])
        return None
    return wyjscie


SZYBKI_GLOS = "marek"
# Nazwy z systemu na głos po ludzku: bez [LG], kodów modeli (OLED55GX3LA), wersji (v2)
_TECHNICZNE = (re.compile(r"\[[^\]]{1,20}\]\s*"), re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{6,}\b"),
               re.compile(r"\s+v\d+\b"), re.compile(r"\bwebOS\s+", re.I))


def po_ludzku(tekst: str) -> str:
    for r in _TECHNICZNE:
        tekst = r.sub(" ", tekst)
    return re.sub(r"\s{2,}", " ", tekst).strip()
_KONIEC_ZDANIA = re.compile(r"(?<=[.!?…])\s+")
MIN_KAWALEK = 40  # krótsze zdania łączymy z następnym – mniej osobnych wywołań głosu


def podziel_na_zdania(tekst: str) -> list[str]:
    """Dzieli odpowiedź na kawałki do mówienia: pierwszy jak najszybciej, krótkie sklejone."""
    czesci = [c.strip() for c in _KONIEC_ZDANIA.split(tekst.strip()) if c.strip()]
    wynik: list[str] = []
    for c in czesci:
        if wynik and (len(wynik[-1]) < MIN_KAWALEK and len(wynik) > 1 or len(c) < 12):
            wynik[-1] = f"{wynik[-1]} {c}"
        else:
            wynik.append(c)
    return wynik or [tekst]


async def async_mow(
    hass: HomeAssistant, tekst: str, jezyk: str = "pl-PL", glos: str | None = None, styl: str | None = None,
    znacznik: str | None = None,
) -> tuple[str, bytes, str]:
    """Zwraca (rozszerzenie, dźwięk, źródło): fish → gemini → marek. Podany głos = od razu Gemini."""
    st = _stan(hass)
    powod = ""
    if glos == SZYBKI_GLOS:  # „Marek (szybki)”: od razu, bez czekania na Fish/Gemini – ale z czyszczeniem tekstu Ducha
        mid = tts.generate_media_source_id(hass, tekst, ZAPAS, "pl-PL", {"voice": ZAPAS_GLOS}, cache=True)
        ext, dane = await tts.async_get_media_source_audio(hass, mid)
        st["ostatnio"] = "marek"
        return ext, dane, "marek"
    if not glos and hass.states.get(FISH) and time.monotonic() >= st.get("fish_przerwa_do", 0.0):
        t0 = time.monotonic()
        try:
            # Znacznik emocji Fish S2 (np. [whispering], [happy]) – głos to słyszy, ale go nie czyta.
            mid = tts.generate_media_source_id(hass, f"{znacznik} {tekst}" if znacznik else tekst, FISH, "Any", {}, cache=True)
            async with asyncio.timeout(CZEKAJ_FISH_S):
                ext, dane = await tts.async_get_media_source_audio(hass, mid)
            st["ostatnio"] = "fish"
            st["fish_s"] = round(time.monotonic() - t0, 2)
            _LOGGER.info("Głos Ducha: Fish %.2f s (%d znaków)", st["fish_s"], len(tekst))
            return ext, dane, "fish"
        except Exception as err:  # noqa: BLE001
            blad = str(err).lower() or type(err).__name__
            if any(s in blad for s in ("429", "402", "quota", "balance", "limit")):
                st["fish_przerwa_do"] = time.monotonic() + PRZERWA_PO_LIMICIE_S
            else:  # za wolno / chwilowy błąd – 2 min przerwy, żeby nie czekać przy każdym zdaniu
                st["fish_przerwa_do"] = time.monotonic() + PRZERWA_FISH_WOLNY_S
            st["fish_bledy"] = st.get("fish_bledy", 0) + 1
            _LOGGER.warning("Głos Fish nie zdążył w %ss (%s) – mówię Markiem", CZEKAJ_FISH_S, blad[:200])
    # Gemini tylko gdy nie ma Fisha albo wybrano głos Gemini – przy kłopocie z Fishem od razu szybki Marek.
    if (glos or not hass.states.get(FISH)) and time.monotonic() >= st["przerwa_do"] and hass.states.get(GLOWNY):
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



def _glos_rusza(hass) -> None:
    """Pierwszy dźwięk gotowy – telefon zaraz zagra. Zapowiedziana akcja (zapowiedz.py) czeka na ten znak,
    żeby światło zapaliło się razem z „Włączam…”, a nie kilka sekund przed głosem."""
    ev = hass.data.get("domownik_glos_start")
    if ev is not None:
        ev.set()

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
        szybki = Voice(SZYBKI_GLOS, "Marek – szybki (od razu)")
        if glowny is None:
            return [Voice(DOMYSLNY_GLOS, "Podcaster 1 (male)"), szybki]
        glosy = glowny.async_get_supported_voices("pl-PL") or []
        polskie = [v for v in glosy if v.voice_id.startswith("pl-pl-") and "(male)" in v.name]
        reszta = [v for v in glosy if v not in polskie]
        return polskie + [szybki] + reszta

    async def _kawalek(self, tekst: str, language: str, options: dict[str, Any]) -> tuple[str, bytes]:
        try:
            from .nastroj import ustawienia_glosu  # noqa: PLC0415

            u = ustawienia_glosu(self.hass)
        except Exception:  # noqa: BLE001
            u = {}
        # Domyślny głos z ustawień encji to NIE wybór użytkownika – wtedy najpierw Fish (szybki, jego głos),
        # Gemini tylko gdy ktoś świadomie wybrał inny głos. (Wcześniej domyślny „podcaster” wymuszał wolne Gemini ~4 s.)
        glos = options.get("voice")
        if glos == DOMYSLNY_GLOS:
            glos = None
        ext, dane, _ = await async_mow(self.hass, tekst, language, glos, options.get("style"), u.get("znacznik"))
        if glos == SZYBKI_GLOS and not u.get("glosnosc") and not u.get("tempo"):
            return ext, dane  # szybki: bez przeliczania ffmpeg
        try:
            nowe = await wyrownaj(self.hass, dane, u.get("glosnosc"), u.get("tempo"))
            if nowe:
                return "mp3", nowe
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Wyrównanie głośności pominięte", exc_info=True)
        return ext, dane

    async def async_get_tts_audio(self, message: str, language: str, options: dict[str, Any]) -> TtsAudioType:
        from .nabu import bez_paska  # noqa: PLC0415

        from .polszczyzna import oczysc_dla  # noqa: PLC0415

        from .liczby import dla_glosu  # noqa: PLC0415

        wynik = await self._kawalek(dla_glosu(oczysc_dla(self.hass, po_ludzku(bez_paska(message) or message))), language, options)
        _glos_rusza(self.hass)
        return wynik

    async def async_stream_tts_audio(self, request: TTSAudioRequest) -> TTSAudioResponse:
        """Mówi zdanie po zdaniu: pierwsze leci od razu, kolejne liczą się w tle równolegle.

        Telefon zaczyna grać po pierwszym zdaniu zamiast czekać na całą odpowiedź.
        """
        from .nabu import bez_paska  # noqa: PLC0415

        from .liczby import dla_glosu  # noqa: PLC0415
        from .polszczyzna import oczysc_dla  # noqa: PLC0415

        def przygotuj(k: str) -> str:
            k = bez_paska(k) or k
            return dla_glosu(oczysc_dla(self.hass, po_ludzku(k))).strip()

        t0 = time.monotonic()
        sem = asyncio.Semaphore(3)
        kolejka: asyncio.Queue = asyncio.Queue()

        async def jeden(k: str) -> tuple[str, bytes]:
            async with sem:
                return await self._kawalek(k, request.language, request.options)

        def wyslij(k: str) -> None:
            k = przygotuj(k)
            if k:
                kolejka.put_nowait(asyncio.create_task(jeden(k)))

        async def czytaj() -> None:
            # W LOCIE (24.12): głos rusza, gdy tylko gotowe jest pierwsze zdanie – nie czeka na całą odpowiedź.
            # Pierwszy kawałek krótki (do przecinka), żeby pierwszy dźwięk był jak najszybciej.
            bufor, pierwszy = "", True
            try:
                async for c in request.message_gen:
                    bufor += c
                    while True:
                        m = _KONIEC_ZDANIA.search(bufor)
                        if pierwszy and not m and len(bufor) > 60 and (p := bufor.find(", ", 20)) > 0:
                            wyslij(bufor[:p + 1]); bufor = bufor[p + 2:]; pierwszy = False
                            continue
                        if not m:
                            break
                        zd, bufor = bufor[:m.start()], bufor[m.end():]
                        if pierwszy and len(zd) > 60 and (p := zd.find(", ", 20)) > 0:
                            wyslij(zd[:p + 1]); zd = zd[p + 2:]
                        wyslij(zd); pierwszy = False
                if bufor.strip():
                    wyslij(bufor)
            finally:
                kolejka.put_nowait(None)

        czytnik = asyncio.create_task(czytaj())

        async def dane() -> AsyncGenerator[bytes]:
            zadania = []
            try:
                i = 0
                while (z := await kolejka.get()) is not None:
                    zadania.append(z)
                    ext, d = await z
                    if i == 0:
                        _stan(self.hass)["pierwszy_dzwiek_s"] = round(time.monotonic() - t0, 2)
                        _glos_rusza(self.hass)
                    i += 1
                    yield d
            finally:
                czytnik.cancel()
                for z in zadania:
                    z.cancel()
                while not kolejka.empty():
                    if (z := kolejka.get_nowait()) is not None:
                        z.cancel()

        return TTSAudioResponse("mp3", dane())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        st = _stan(self.hass)
        return {
            "ostatnio_mowil": st.get("ostatnio"),
            "fish_ostatni_czas_s": st.get("fish_s"),
            "fish_bledy": st.get("fish_bledy", 0),
            "pierwszy_dzwiek_s": st.get("pierwszy_dzwiek_s"),
            "glowny": GLOWNY,
            "zapas": f"{ZAPAS} ({ZAPAS_GLOS})",
        }
