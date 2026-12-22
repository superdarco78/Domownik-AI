"""☔ Pogoda bez modelu AI – odpowiedź z prognozy HA w ułamek sekundy, za każdym razem innymi słowami."""

from __future__ import annotations

import random
import re

POGODA = re.compile(
    r"^\s*(a\s+)?(jaka|jak[aą]?|co z|czy)?\s*(b[eę]dzie\s+|jest\s+)?(jutro\s+|dzi[sś]\s+|teraz\s+|na dworze\s+)?"
    r"(pogod|prognoz|b[eę]dzie pada|pada\b|b[eę]dzie [sś]nieg|zimno na dworze|ile stopni na (dworze|zewn))",
    re.I,
)
_STAN = {
    "rainy": "deszczowo", "pouring": "ulewa", "cloudy": "pochmurno", "partlycloudy": "trochę słońca, trochę chmur",
    "sunny": "słonecznie", "clear-night": "pogodnie", "snowy": "śnieg", "snowy-rainy": "deszcz ze śniegiem",
    "fog": "mgła", "windy": "wietrznie", "windy-variant": "wietrznie i pochmurno", "lightning": "burzowo",
    "lightning-rainy": "burza z deszczem", "hail": "grad", "exceptional": "dziwna pogoda",
}


def _st(x) -> str:
    try:
        return f"{round(float(x))}"
    except (TypeError, ValueError):
        return "?"


_INNE = re.compile(r"pojutrz|weekend|wigili|święt|sobot|niedziel|poniedzia|wtor|środ|czwart|piąt|tydzie|w [A-ZĄĆĘŁŃÓŚŹŻ]|godzin|wieczor|rano", re.I)


async def odpowiedz(hass, tekst: str) -> str | None:
    if _INNE.search(tekst):
        return None  # inny dzień / miasto / godzina – niech odpowie model
    w = next(iter(hass.states.async_all("weather")), None)
    if w is None:
        return None
    jutro = bool(re.search(r"jutr", tekst, re.I))
    try:
        r = await hass.services.async_call(
            "weather", "get_forecasts", {"entity_id": w.entity_id, "type": "daily"}, blocking=True, return_response=True
        )
        prog = r[w.entity_id]["forecast"]
    except Exception:  # noqa: BLE001
        prog = []
    if jutro and len(prog) > 1:
        d = prog[1]
        opis = _STAN.get(d.get("condition"), d.get("condition", ""))
        zdania = [
            f"Jutro {opis}, w dzień około {_st(d.get('temperature'))} stopni, w nocy {_st(d.get('templow'))}.",
            f"Na jutro: {opis}, do {_st(d.get('temperature'))} stopni, nocą spadnie do {_st(d.get('templow'))}.",
            f"Jutro raczej {opis}, maksymalnie {_st(d.get('temperature'))} stopni.",
        ]
        if (d.get("precipitation") or 0) >= 1 and "deszcz" not in opis:
            zdania = [z + " Weź parasol." for z in zdania]
        return random.choice(zdania)
    temp = w.attributes.get("temperature")
    opis = _STAN.get(w.state, w.state)
    dzis = prog[0] if prog else {}
    zdania = [
        f"Teraz {opis}, {_st(temp)} stopni na dworze.",
        f"Za oknem {_st(temp)} stopni i {opis}.",
        f"Na dworze {opis}, {_st(temp)} stopni"
        + (f", w dzień do {_st(dzis.get('temperature'))}." if dzis and _st(dzis.get("temperature")) != _st(temp) else "."),
    ]
    return random.choice(zdania)
