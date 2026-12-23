"""Najpierw mowa, potem akcja: Duch mówi „gaszę światło” i światło gaśnie w trakcie zdania.

Rozpoznanie polecenia (bez wykonania) robi wbudowany Assist; zdanie składamy sami w czasie
teraźniejszym, za każdym razem inaczej (bez powtórek ostatnich kilku wzorów), a samo
wykonanie startuje w tle z małym opóźnieniem, żeby trafiło w moment, gdy głos już leci.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
from collections import deque

from homeassistant.components import conversation
from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Zapas: gdy głośnik nie da znaku, że mówi, akcja i tak rusza najpóźniej po tylu sekundach (+3 s).
OPOZNIENIE_S = 1.8

_AKCJE = {
    "HassTurnOn", "HassTurnOff", "HassToggle", "HassLightSet", "HassSetPosition",
    "HassSetVolume", "HassSetVolumeRelative", "HassClimateSetTemperature",
    "HassMediaPause", "HassMediaUnpause", "HassMediaNext", "HassMediaPrevious",
}

# Czasownik z polecenia → czasownik w 1. osobie (to samo dopełnienie pasuje do obu).
_CZASOWNIK = (
    (r"zga[sś]", "gaszę"),
    (r"zapal", "zapalam"),
    (r"wy[lł][aą]cz", "wyłączam"),
    (r"w[lł][aą]cz", "włączam"),
    (r"podnie[sś]", "podnoszę"),
    (r"opu[sś][cć]", "opuszczam"),
    (r"otw[oó]rz", "otwieram"),
    (r"zamknij", "zamykam"),
    (r"[sś]cisz", "ściszam"),
    (r"pog[lł]o[sś]nij", "podgłaśniam"),
    (r"ustaw", "ustawiam"),
)

_WZORY = (
    "{V} {o}.",
    "Już {v} {o}.",
    "Dobra, {v} {o}.",
    "Okej, {v}.",
    "Się robi, {v} {o}.",
    "{V}… i pyk.",
    "Mhm, {v} {o}.",
    "Jasne, już {v}.",
    "No to {v} {o}.",
    "Lecę, {v} {o}.",
    "Spoko, {v}.",
    "Raz-dwa, {v} {o}.",
    "Robi się – {v} {o}.",
    "Pewnie, {v} {o}.",
    "Już się robi.",
    "Załatwiam, {v} {o}.",
    "Tak jest, {v}.",
)


def _ostatnie(hass: HomeAssistant) -> deque:
    return hass.data.setdefault("domownik_zapowiedzi", deque(maxlen=8))


def zdanie(hass: HomeAssistant, tekst: str) -> str | None:
    """Zdanie „robię to teraz” z polecenia, nigdy jak któreś z ostatnich ośmiu."""
    t = tekst.strip().rstrip(".!?")
    for wzor, v in _CZASOWNIK:
        if m := re.match(rf"^\s*(?:prosz[eę]\s+)?{wzor}\w*\s*(.*)$", t, re.I):
            o = re.sub(r"\s*(prosz[eę]|szybko|teraz)\s*$", "", m.group(1), flags=re.I).strip()
            break
    else:
        return None
    o = o[:1].lower() + o[1:]
    uzyte = _ostatnie(hass)
    wolne = [w for w in _WZORY if w not in uzyte and ("{o}" not in w or o)] or list(_WZORY)
    w = random.choice(wolne)
    uzyte.append(w)
    z = w.format(V=v.capitalize(), v=v, o=o)
    return re.sub(r"\s+([.,…])", r"\1", z).strip()


async def rozpoznaj(hass: HomeAssistant, user_input) -> bool:
    """Czy Assist zrozumie to polecenie jako akcję (sprawdza bez wykonywania)."""
    agent = conversation.async_get_agent(hass, conversation.HOME_ASSISTANT_AGENT)
    if agent is None or not hasattr(agent, "async_recognize_intent"):
        return False
    try:
        wejscie = conversation.ConversationInput(
            text=user_input.text,
            context=user_input.context,
            conversation_id=None,
            device_id=user_input.device_id,
            satellite_id=user_input.satellite_id,
            language=user_input.language,
            agent_id=conversation.HOME_ASSISTANT_AGENT,
        )
        wynik = await agent.async_recognize_intent(wejscie, strict_intents_only=True)
    except Exception:  # noqa: BLE001
        return False
    if wynik is None or getattr(wynik, "unmatched_entities", None):
        return False
    return getattr(getattr(wynik, "intent", None), "name", "") in _AKCJE


# Od chwili, gdy głośnik zaczyna „odpowiadać”, do pierwszego słyszalnego dźwięku mija ułamek sekundy.
DO_DZWIEKU_S = 0.35


async def _na_start_glosu(hass: HomeAssistant, satelita: str | None, zapas: float) -> None:
    """Czeka, aż głośnik zacznie mówić (stan „responding”), żeby akcja trafiła w środek zdania.
    Telefon (bez głośnika) – od razu. Gdy głośnik nie da znaku, po czasie zapasowym."""
    if not satelita or hass.states.get(satelita) is None:
        # Telefon: czekamy na znak z Głosu Ducha, że pierwszy dźwięk jest gotowy (zwykle 1–2 s).
        ev = hass.data.get("domownik_glos_start")
        if ev is not None:
            try:
                await asyncio.wait_for(ev.wait(), timeout=3.0)
                await asyncio.sleep(DO_DZWIEKU_S)
            except TimeoutError:
                pass
            finally:
                hass.data.pop("domownik_glos_start", None)
        return
    if hass.states.get(satelita).state == "responding":
        await asyncio.sleep(DO_DZWIEKU_S)
        return
    from homeassistant.helpers.event import async_track_state_change_event  # noqa: PLC0415

    mowi = asyncio.Event()

    def _zmiana(ev) -> None:
        nowy = ev.data.get("new_state")
        if nowy is not None and nowy.state == "responding":
            mowi.set()

    stop = async_track_state_change_event(hass, [satelita], _zmiana)
    try:
        await asyncio.wait_for(mowi.wait(), timeout=max(zapas, 1.0) + 3.0)
        await asyncio.sleep(DO_DZWIEKU_S)
    except TimeoutError:
        pass
    finally:
        stop()


def wykonaj_w_tle(hass: HomeAssistant, user_input, opoznienie: float = OPOZNIENIE_S) -> None:
    """Puszcza wykonanie przez Assist po chwili, równo z głosem."""

    if not user_input.satellite_id:
        hass.data["domownik_glos_start"] = asyncio.Event()

    async def _rob() -> None:
        await _na_start_glosu(hass, user_input.satellite_id, opoznienie)
        try:
            wynik = await conversation.async_converse(
                hass,
                text=user_input.text,
                conversation_id=None,
                context=user_input.context,
                language=user_input.language,
                agent_id=conversation.HOME_ASSISTANT_AGENT,
                device_id=user_input.device_id,
                satellite_id=user_input.satellite_id,
            )
            if wynik.response.response_type.value != "error":
                return
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Duch: zapowiedziane polecenie", exc_info=True)
        _LOGGER.info("Duch: zapowiedziane polecenie nie wyszło: %s", user_input.text)
        await hass.services.async_call(
            "persistent_notification", "create",
            {"title": "👻 Duch – nie wyszło", "message": f"Powiedziałem, że zrobię „{user_input.text}”, ale się nie udało."},
        )

    hass.async_create_background_task(_rob(), "domownik_zapowiedz")
