"""Wyczucie sytuacji zamiast sztywnych godzin.

- jak głośno mówi domownik (szept / normalnie / głośno) – względem JEGO zwykłego głosu,
- czy ktoś w domu śpi (ciemno, prawie wszystkie światła zgaszone, nic nie gra).
Z tego Duch sam dobiera głośność i ton – bez reguły „po 22 ciszej”.
"""

from __future__ import annotations

import math
import statistics
import time
from array import array

KLUCZ = "domownik_sytuacja"
WAZNE_S = 90  # pomiar głosu ważny dla najbliższej odpowiedzi
MIN_PROBEK = 5


def _st(hass) -> dict:
    return hass.data.setdefault(KLUCZ, {"historia": {}, "ostatni": None})


def glosnosc_pcm(dane: bytes) -> float:
    """Średnia głośność (RMS w dBFS) z 16-bitowego PCM. Cisza ≈ -90."""
    if len(dane) < 2:
        return -90.0
    a = array("h")
    a.frombytes(dane[: len(dane) // 2 * 2])
    if not a:
        return -90.0
    rms = math.sqrt(sum(x * x for x in a) / len(a))
    return 20 * math.log10(rms / 32768) if rms > 0 else -90.0


def glosnosc_mowy(ramki: list[float]) -> float:
    """Głośność samej mowy: średnia z najgłośniejszej ćwiartki ramek (pomija ciszę przed i po)."""
    if not ramki:
        return -90.0
    g = sorted(ramki, reverse=True)[: max(1, len(ramki) // 4)]
    return sum(g) / len(g)


def zapisz_pomiar(hass, kto: str, db: float) -> str:
    """Zapamiętuje głośność wypowiedzi i zwraca jej ocenę względem zwykłego głosu tej osoby/urządzenia."""
    st = _st(hass)
    hist = st["historia"].setdefault(kto or "dom", [])
    poziom = ocen(hist, db)
    hist.append(round(db, 1))
    del hist[:-60]
    st["ostatni"] = (poziom, db, time.monotonic())
    return poziom


def ocen(hist: list[float], db: float) -> str:
    if db < -60:
        return "szept"  # bardzo cicho niezależnie od historii
    if len(hist) >= MIN_PROBEK:
        zwykly = statistics.median(hist)
        if db < zwykly - 9:
            return "szept"
        if db > zwykly + 7:
            return "glosno"
        return "normalnie"
    if db < -48:
        return "szept"
    if db > -14:
        return "glosno"
    return "normalnie"


def poziom_mowy(hass) -> str | None:
    """Jak głośno domownik właśnie mówił (jeśli mierzyliśmy w ostatnich 90 s)."""
    o = _st(hass).get("ostatni")
    if o and time.monotonic() - o[2] < WAZNE_S:
        return o[0]
    return None


def ktos_spi(hass) -> bool:
    """Ciemno na dworze, w domu najwyżej jedno światło i nic nie gra = pewnie ktoś śpi."""
    try:
        from .dom_wie import spi_dom  # noqa: PLC0415

        if spi_dom(hass):
            return True
        slonce = hass.states.get("sun.sun")
        if slonce is None or slonce.state != "below_horizon":
            return False
        swiatla = [s for s in hass.states.async_all("light") if s.state == "on"]
        if len(swiatla) > 1:
            return False
        if any(s.state == "playing" for s in hass.states.async_all("media_player")):
            return False
        return True
    except Exception:  # noqa: BLE001
        return False


WLACZONE = {"szept": True, "emocje": True}


def glos_z_sytuacji(hass) -> tuple[str | None, str | None]:
    """(głośność, znacznik dla głosu Fish) z sytuacji – bez zegara.

    Szept domownika → szept Ducha; krzyk/hałas → głośniej; ktoś śpi → ciszej i miękko.
    """
    if not WLACZONE["szept"]:
        return None, None
    p = poziom_mowy(hass)
    if p == "szept":
        return "ciszej", "[whispering]"
    if p == "glosno":
        return "głośniej", None
    if p == "normalnie":
        return None, None
    if ktos_spi(hass):
        return "ciszej", "[soft tone]"
    return None, None
