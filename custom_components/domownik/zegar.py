"""Godzina po polsku liczona w kodzie (model językowy myli godziny)."""

from __future__ import annotations

import re
from datetime import datetime

_GODZ = ["dwunasta", "pierwsza", "druga", "trzecia", "czwarta", "piąta", "szósta", "siódma",
         "ósma", "dziewiąta", "dziesiąta", "jedenasta", "dwunasta", "trzynasta", "czternasta",
         "piętnasta", "szesnasta", "siedemnasta", "osiemnasta", "dziewiętnasta", "dwudziesta",
         "dwudziesta pierwsza", "dwudziesta druga", "dwudziesta trzecia"]
_GODZ[0] = "północ"
_JED = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć",
        "dziesięć", "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście",
        "szesnaście", "siedemnaście", "osiemnaście", "dziewiętnaście"]
_DZ = {2: "dwadzieścia", 3: "trzydzieści", 4: "czterdzieści", 5: "pięćdziesiąt"}

PYTANIE = re.compile(r"\b(któr[aą]\s+(?:jest\s+)?godzin|któr[aą]\s+jest\s*\??\s*$|ile\s+jest\s+godzin|jaka\s+(?:jest\s+)?godzina)", re.I)


def liczba(n: int) -> str:
    if n < 20:
        return _JED[n]
    d, j = divmod(n, 10)
    return _DZ[d] + ("" if j == 0 else " " + _JED[j])


def slownie(t: datetime) -> str:
    """Np. 19:43 → „dziewiętnasta czterdzieści trzy”, 7:05 → „siódma zero pięć”."""
    h, m = t.hour, t.minute
    g = "dwudziesta czwarta" if h == 0 and m else _GODZ[h]
    if m == 0:
        return "północ" if h == 0 else g
    if h == 0:
        g = "zero"
    return f"{g} {'zero ' + _JED[m] if m < 10 else liczba(m)}"


def zdanie(t: datetime) -> str:
    return f"Jest {slownie(t)}."
