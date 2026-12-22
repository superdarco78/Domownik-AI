"""Sam z siebie: Domownik co kilka minut rozgląda się po domu i zagaduje, gdy warto.

Reguły są lekkie (tylko bieżące stany) i mają przerwy, żeby nie zanudzać.
Treść wiadomości układa mózg AI w charakterze Domownika, więc nie jest szablonowa.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

RAINY = {"rainy", "pouring", "lightning-rainy", "snowy-rainy", "hail"}
OPENINGS = {"window", "door", "garage_door"}


def _name(state) -> str:
    return state.attributes.get("friendly_name") or state.entity_id


def _outdoor_temp(hass: HomeAssistant) -> float | None:
    w = next(iter(hass.states.async_all("weather")), None)
    try:
        return float(w.attributes.get("temperature")) if w else None
    except (TypeError, ValueError):
        return None


def find_situations(hass: HomeAssistant) -> list[tuple[str, str, bool]]:
    """Zwraca listę (klucz, opis faktów dla mózgu, czy_pilne)."""
    now = dt_util.utcnow()
    out: list[tuple[str, str, bool]] = []
    weather = next(iter(hass.states.async_all("weather")), None)
    raining = bool(weather and weather.state in RAINY)
    temp = _outdoor_temp(hass)

    for s in hass.states.async_all("binary_sensor"):
        if s.state != STATE_ON or s.attributes.get("device_class") not in OPENINGS:
            continue
        open_for = now - s.last_changed
        minutes = int(open_for.total_seconds() // 60)
        if raining and open_for > timedelta(minutes=3):
            out.append((f"deszcz:{s.entity_id}", f"Pada, a {_name(s)} jest otwarte od {minutes} min.", True))
        elif temp is not None and temp < 10 and open_for > timedelta(minutes=30):
            out.append(
                (
                    f"zimno:{s.entity_id}",
                    f"{_name(s)} otwarte od {minutes} min, a na dworze {temp:.0f}°C.",
                    False,
                )
            )

    people = hass.states.async_all("person")
    if people and all(p.state != "home" for p in people):
        empty_since = max(p.last_changed for p in people)
        if now - empty_since > timedelta(minutes=15):
            lights = [_name(s) for s in hass.states.async_all("light") if s.state == STATE_ON]
            if lights:
                out.append(
                    (
                        "pusto:swiatla",
                        "Nikogo nie ma w domu od "
                        f"{int((now - empty_since).total_seconds() // 60)} min, a świeci się: "
                        + ", ".join(lights[:6])
                        + ". Zapytaj, czy zgasić.",
                        False,
                    )
                )
    return out


def in_quiet_hours(start: str, end: str) -> bool:
    now = dt_util.now().time()
    s = dt_util.parse_time(start)
    e = dt_util.parse_time(end)
    if not s or not e:
        return False
    return (now >= s or now < e) if s > e else (s <= now < e)
