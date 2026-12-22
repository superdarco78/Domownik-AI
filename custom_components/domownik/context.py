"""Co się teraz dzieje w domu – krótki, lekki obraz dla modelu AI.

Czyta tylko stany z pamięci HA (bez bazy, bez historii), więc nie obciąża serwera.
"""

from __future__ import annotations

from homeassistant.const import STATE_HOME, STATE_ON, STATE_OPEN
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

_DAYS = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
_OPENINGS = {"window", "door", "garage_door", "opening"}
_MAX = 8


def _name(state) -> str:
    return state.attributes.get("friendly_name") or state.entity_id


def house_snapshot(hass: HomeAssistant) -> str:
    now = dt_util.now()
    out: list[str] = [f"Teraz: {_DAYS[now.weekday()]}, {now:%H:%M}."]

    sun = hass.states.get("sun.sun")
    if sun:
        out.append("Na dworze jest " + ("jasno." if sun.state == "above_horizon" else "ciemno."))

    weather = next(iter(hass.states.async_all("weather")), None)
    if weather:
        temp = weather.attributes.get("temperature")
        unit = weather.attributes.get("temperature_unit", "°C")
        out.append(f"Pogoda: {weather.state}" + (f", {temp}{unit}." if temp is not None else "."))

    people = hass.states.async_all("person")
    if people:
        home = [_name(p) for p in people if p.state == STATE_HOME]
        away = [
            f"{_name(p)} ({p.state if p.state != 'not_home' else 'poza domem'})"
            for p in people
            if p.state != STATE_HOME
        ]
        if home:
            out.append("W domu: " + ", ".join(home) + ".")
        if away:
            out.append("Poza domem: " + ", ".join(away) + ".")

    opened = [
        _name(s)
        for s in hass.states.async_all("binary_sensor")
        if s.state == STATE_ON and s.attributes.get("device_class") in _OPENINGS
    ]
    if opened:
        out.append("Otwarte: " + ", ".join(opened[:_MAX]) + ".")

    lights = [_name(s) for s in hass.states.async_all("light") if s.state == STATE_ON]
    if lights:
        more = f" i {len(lights) - _MAX} innych" if len(lights) > _MAX else ""
        out.append("Świeci się: " + ", ".join(lights[:_MAX]) + more + ".")

    climates = []
    for s in hass.states.async_all("climate"):
        cur = s.attributes.get("current_temperature")
        tgt = s.attributes.get("temperature")
        if cur is not None:
            climates.append(f"{_name(s)} {cur}°" + (f" (ustawione {tgt}°)" if tgt else ""))
    if climates:
        out.append("Temperatury: " + ", ".join(climates[:_MAX]) + ".")

    covers = [
        f"{_name(s)} {s.attributes.get('current_position', '')}%".replace(" %", "")
        for s in hass.states.async_all("cover")
        if s.state == STATE_OPEN
    ]
    if covers:
        out.append("Podniesione osłony: " + ", ".join(covers[:_MAX]) + ".")

    return " ".join(out)


def person_for_user(hass: HomeAssistant, user_id: str | None) -> str | None:
    """Imię osoby (person.*) przypisanej do konta, które mówi."""
    if not user_id:
        return None
    for p in hass.states.async_all("person"):
        if p.attributes.get("user_id") == user_id:
            return _name(p)
    return None
