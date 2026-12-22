"""👥 Kto mówi – Duch rozpoznaje domowników po koncie, telefonie, imieniu i stylu mówienia.

Konto HA i telefon dają pewność. Gdy ich brak (np. wspólny głośnik), Duch
porównuje słowa i zwroty wypowiedzi z profilem stylu każdej osoby, który sam
buduje z rozmów. Rozpoznanie po stylu jest tylko przypuszczeniem.
"""

from __future__ import annotations

import math
import re
from collections import Counter

_SLOWO = re.compile(r"[a-ząćęłńóśźż]{2,}")
_MAX_SLOW = 300


def _profile(hass) -> dict:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("styl_osob", {})


def _slowa(tekst: str) -> list[str]:
    s = _SLOWO.findall((tekst or "").lower())
    return s + [f"{a}_{b}" for a, b in zip(s, s[1:])]


def ucz(hass, osoba: str | None, tekst: str) -> None:
    if not osoba:
        return
    p = _profile(hass).setdefault(osoba, {"n": 0, "slowa": {}})
    c = Counter(p["slowa"])
    c.update(_slowa(tekst))
    p["slowa"] = dict(c.most_common(_MAX_SLOW))
    p["n"] += 1
    dl = p.get("dl", 0.0)
    p["dl"] = dl + (len(tekst.split()) - dl) / p["n"]


def zgadnij(hass, tekst: str) -> tuple[str, float] | None:
    """(osoba, pewność 0–1) albo None. Potrzeba ≥2 osób z ≥15 wypowiedziami."""
    prof = {k: v for k, v in _profile(hass).items() if v.get("n", 0) >= 15}
    if len(prof) < 2:
        return None
    w = _slowa(tekst)
    if len(w) < 3:
        return None
    wyniki = []
    for osoba, p in prof.items():
        sl = p["slowa"]
        suma = sum(sl.values()) or 1
        wynik = sum(math.log((sl.get(x, 0) + 0.5) / suma) for x in w) / len(w)
        wynik -= abs(len(tekst.split()) - p.get("dl", 5)) * 0.02
        wyniki.append((wynik, osoba))
    wyniki.sort(reverse=True)
    roznica = wyniki[0][0] - wyniki[1][0]
    pewnosc = 1 - math.exp(-roznica * 3)
    return (wyniki[0][1], pewnosc) if pewnosc > 0.5 else None
