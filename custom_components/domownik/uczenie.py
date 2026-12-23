"""Zeszyt do douczania własnego silnika (krok 1 w stronę Ducha bez płatnych AI).

Każde polecenie, które poszło do AI, trafia tu jako para: zdanie → narzędzia/usługi z argumentami → ocena.
Ocena „źle” pojawia się sama, gdy w ciągu 90 s ktoś poprawia („nie ta lampa”, „nie o to chodziło”)
albo Duch nie zrozumiał. Z tych par powstanie zbiór do douczenia małego polskiego modelu (na GitHubie,
nie na serwerze domu), a najczęstsze zdania zamieniamy na szybkie ścieżki w kodzie.
Co tydzień (poniedziałek 9:10) raport: ile poleceń bez AI, ile przez AI i 10 najczęstszych z AI.
Zapis leniwy (raz na kilka minut) – zero obciążenia serwera.
"""

from __future__ import annotations

import logging
import re
import time
from collections import Counter
from datetime import timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_K = f"{DOMAIN}_uczenie"
MAKS = 3000
_POPRAWKA = re.compile(r"\b(nie ta|nie to|nie tak|źle|zle|pomyliłeś|pomyliles|nie o to|miałem na myśli|cofnij)\b", re.I)


def _dane(hass) -> dict:
    return hass.data.setdefault(_K, {"pary": [], "store": None, "ost": None})


async def async_wczytaj(hass: HomeAssistant) -> None:
    d = _dane(hass)
    if d["store"] is None:
        d["store"] = Store(hass, 1, f"{DOMAIN}.uczenie")
        try:
            d["pary"] = (await d["store"].async_load() or {}).get("pary", [])
        except Exception:  # noqa: BLE001
            d["pary"] = []


def _zapisz(hass) -> None:
    d = _dane(hass)
    if d["store"] is not None:
        d["store"].async_delay_save(lambda: {"pary": d["pary"][-MAKS:]}, 300)


def norm(t: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", (t or "").lower())).strip()


@callback
def zapisz_pare(hass, tekst: str, droga: str, ocena: str, narzedzia: list | None = None,
                uslugi: list | None = None, odpowiedz: str = "") -> None:
    if not tekst or droga in ("telewizor", "szum", "samo_slowo", "echo"):
        return
    d = _dane(hass)
    teraz = time.monotonic()
    # poprawka w ciągu 90 s = poprzednia para była zła
    if (ost := d.get("ost")) and teraz - ost[0] < 90 and _POPRAWKA.search(tekst):
        ost[1]["ocena"] = "zle"
    para = {"kiedy": dt_util.now().isoformat(timespec="seconds"), "tekst": tekst[:200], "droga": droga,
            "ocena": "zle" if ocena in ("niezrozumiane", "blad") else ("ok" if ocena in ("ok", "za_wolno") else ocena)}
    if droga == "ai":
        para["narzedzia"] = [{"n": n.get("narzedzie"), "a": {k: str(v)[:80] for k, v in (n.get("args") or {}).items()}}
                             for n in (narzedzia or [])][:8]
        para["uslugi"] = [{"u": u.get("usluga"), "e": u.get("encja", "")[:120], "d": u.get("dane", {})}
                          for u in (uslugi or [])][:8]
        para["odpowiedz"] = (odpowiedz or "")[:200]
    d["pary"].append(para)
    del d["pary"][:-MAKS]
    d["ost"] = (teraz, para)
    _zapisz(hass)


def statystyka(hass, dni: int = 7) -> dict:
    od = (dt_util.now() - timedelta(days=dni)).isoformat()
    p = [x for x in _dane(hass)["pary"] if x.get("kiedy", "") >= od]
    ai = [x for x in p if x.get("droga") == "ai"]
    bez = len(p) - len(ai)
    top = Counter(norm(x["tekst"]) for x in ai).most_common(10)
    return {"dni": dni, "wszystkich": len(p), "bez_ai": bez, "przez_ai": len(ai),
            "procent_bez_ai": round(100 * bez / len(p)) if p else None,
            "zle": sum(x.get("ocena") == "zle" for x in p), "najczestsze_z_ai": top}


async def _raport(hass, _now=None) -> None:
    if dt_util.now().weekday() != 0:
        return
    s = statystyka(hass)
    if not s["wszystkich"]:
        return
    from .rece import _engine  # noqa: PLC0415

    if (e := _engine(hass)) is None:
        return
    top = ", ".join(f"„{t}” ({n}×)" for t, n in s["najczestsze_z_ai"][:5])
    msg = (f"📊 Tydzień Ducha: {s['wszystkich']} poleceń, {s['bez_ai']} bez płatnego AI ({s['procent_bez_ai']}%), "
           f"{s['przez_ai']} przez AI. Najczęściej przez AI: {top or 'brak'}. Te zamienię na szybkie ścieżki.")
    try:
        await e.deliver(msg, "uczenie_tydzien", speak=False)
    except TypeError:
        await e.deliver(msg, "uczenie_tydzien")


@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{_K}_unsub"):
        return
    hass.async_create_task(async_wczytaj(hass))
    hass.data[f"{_K}_unsub"] = async_track_time_change(hass, _raport, hour=9, minute=10, second=0)


@callback
def async_stop(hass: HomeAssistant) -> None:
    if f := hass.data.pop(f"{_K}_unsub", None):
        f()


from homeassistant.helpers import llm  # noqa: E402


class Statystyka(llm.Tool):
    name = "duch_statystyka"
    description = ("Ile poleceń Duch zrobił sam (bez płatnego AI), ile przez AI, ile wyszło źle i które zdania "
                   "najczęściej idą do AI. Użyj przy „ile robisz sam”, „jak ci idzie”, „ile kosztujesz”.")

    async def async_call(self, hass, tool_input, llm_context):
        return statystyka(hass, 7)


NARZEDZIA = [Statystyka]
