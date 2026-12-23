"""Budzik od Ducha na Nabu (firmware 3.3).

Głośnik o godzinie budzika wysyła zdarzenie „dzwoni”. Duch za każdym razem budzi czymś innym:
wiadomością (pogoda, plan dnia), muzyką albo radiem – potem pyta bez słowa budzenia „wstajesz czy drzemka?”.
Klik przycisku = drzemka, przytrzymanie = wyłącz (robi to sam głośnik). Po wyłączeniu Duch mówi,
co jest dziś do zapamiętania. Gdy HA nie odpowie w 45 s, głośnik dzwoni zwykłym dzwonkiem.
Pomysł: budziki z radiem / „sunrise alarm” z forów HA; wykonanie własne.
"""
from __future__ import annotations

import asyncio
import logging
import random

from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_KLUCZ = f"{DOMAIN}_budzik_ducha"
RODZAJE = ("wiadomosc", "muzyka", "radio")
MUZYKA_S = 75


def wybierz(ostatnie: list[str], opcja: str, weekend: bool) -> str:
    """Za każdym razem coś innego: nie powtarza ostatniego, w weekend częściej muzyka."""
    if opcja.startswith("Wiadomość"):
        return "wiadomosc"
    if opcja.startswith("Muzyka"):
        return "radio" if ostatnie[-1:] == ["muzyka"] else "muzyka"
    wagi = {"wiadomosc": 2, "muzyka": 3 if weekend else 1, "radio": 1}
    for r in ostatnie[-1:]:
        wagi.pop(r, None)
    return random.choices(list(wagi), weights=list(wagi.values()))[0]


def _stan(hass) -> dict:
    return hass.data.setdefault(_KLUCZ, {"ostatnie": [], "zadanie": {}})


async def zdarzenie(hass, g: dict, rodzaj: str | None) -> None:
    from . import nabu

    st = _stan(hass)
    if rodzaj == "dzwoni":
        if (t := st["zadanie"].pop(g["satelita"], None)) and not t.done():
            t.cancel()
        st["zadanie"][g["satelita"]] = hass.async_create_task(_budz(hass, g))
        return
    if rodzaj in ("drzemka", "wylacz"):
        if (t := st["zadanie"].pop(g["satelita"], None)) and not t.done():
            t.cancel()
        if g.get("media"):
            await nabu._usluga(hass, "media_player", "media_stop", {"entity_id": g["media"]})
        nabu._zdarzenie(hass, g, "budzik_" + rodzaj)
        if rodzaj == "wylacz":
            await asyncio.sleep(1.5)
            await nabu._duch_mowi(hass, g, (
                "Właśnie wyłączyłem budzik. Powiedz krótko, co jest dziś do zapamiętania: przypomnienia, kalendarz, "
                "wywóz śmieci, lekcje. Najwyżej trzy zdania. Jeśli nic nie ma – jedno miłe zdanie na dobry dzień."))


async def _budz(hass, g: dict) -> None:
    from . import nabu

    if e := g.get("duch_budzi"):
        await nabu._usluga(hass, "switch", "turn_on", {"entity_id": e})  # „przejąłem” – głośnik nie dzwoni sam
    st = _stan(hass)
    opcja = (hass.states.get(g["budzik_czym"]).state if g.get("budzik_czym") and hass.states.get(g["budzik_czym"]) else "")
    teraz = dt_util.now()
    rodzaj = wybierz(st["ostatnie"], opcja, teraz.weekday() >= 5)
    st["ostatnie"] = (st["ostatnie"] + [rodzaj])[-5:]
    nabu._zdarzenie(hass, g, "budzik_ducha", rodzaj=rodzaj)
    media = g.get("media") or g["satelita"]
    try:
        if rodzaj == "wiadomosc":
            await nabu._duch_mowi(hass, g, (
                f"Budzisz domownika na głośniku (jest {teraz:%H:%M}). Powiedz ciepło dzień dobry i dwa, trzy zdania: "
                "pogoda na dziś, co w kalendarzu, coś miłego. Za każdym razem inaczej, bez powtarzania wczorajszych słów."))
        else:
            co = ("spokojną, radosną muzykę na pobudkę (np. z ulubionych albo playlistę na dzień dobry)" if rodzaj == "muzyka"
                  else "radio z wiadomościami albo ulubione radio")
            await nabu._duch_mowi(hass, g, f"Budzik: włącz teraz na głośniku {media} {co}. Nic nie mów.", mow=False)
            await asyncio.sleep(MUZYKA_S)
            if g.get("media"):
                await nabu._usluga(hass, "media_player", "media_stop", {"entity_id": g["media"]})
        odp = await hass.services.async_call("assist_satellite", "ask_question", {
            "entity_id": g["satelita"], "question": random.choice(
                ["Wstajesz czy drzemka?", "No to jak, wstajemy czy jeszcze chwilka?", "Pobudka! Wstajesz, czy dać ci pięć minut?"]),
            "preannounce": False,
            "answers": [
                {"id": "drzemka", "sentences": ["drzemka", "jeszcze chwila", "chwilka", "pięć minut", "daj pospać", "później"]},
                {"id": "wylacz", "sentences": ["wyłącz", "wstaję", "już wstaję", "wstajemy", "nie dzwoń", "stop", "dobra"]}]},
            blocking=True, return_response=True)
        wynik = (odp or {}).get(g["satelita"]) or odp or {}
        ident = wynik.get("id") if isinstance(wynik, dict) else None
    except asyncio.CancelledError:
        raise
    except Exception:
        _LOGGER.debug("Budzik od Ducha: rozmowa nie wyszła", exc_info=True)
        ident = None
    if ident == "drzemka" and g.get("drzemka_btn"):
        await nabu._usluga(hass, "button", "press", {"entity_id": g["drzemka_btn"]})
    elif ident == "wylacz" and g.get("wylacz_btn"):
        await nabu._usluga(hass, "button", "press", {"entity_id": g["wylacz_btn"]})
    elif g.get("dzwonek"):
        # bez odpowiedzi (śpi dalej) → zwykły dzwonek; klik = drzemka, przytrzymanie = wyłącz
        if e := g.get("duch_budzi"):
            await nabu._usluga(hass, "switch", "turn_off", {"entity_id": e})
        await nabu._usluga(hass, "switch", "turn_on", {"entity_id": g["dzwonek"]})
