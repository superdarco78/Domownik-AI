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


def _area_of(hass: HomeAssistant, entity_id: str) -> str | None:
    """Nazwa pokoju encji (z encji albo z jej urządzenia)."""
    from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er  # noqa: PLC0415

    ent = er.async_get(hass).async_get(entity_id)
    area_id = ent.area_id if ent else None
    if ent and not area_id and ent.device_id:
        dev = dr.async_get(hass).async_get(ent.device_id)
        area_id = dev.area_id if dev else None
    if not area_id:
        return None
    area = ar.async_get(hass).async_get_area(area_id)
    return area.name if area else None


def _where(hass: HomeAssistant, s) -> str:
    a = _area_of(hass, s.entity_id)
    n = _name(s)
    return f"{n} ({a})" if a and a.lower() not in n.lower() else n


_PLAYING = {"playing", "on", "paused", "buffering"}


def _media(hass: HomeAssistant) -> list[str]:
    """Co gra albo jest włączone, gdzie i co dokładnie."""
    out = []
    seen = set()
    for s in hass.states.async_all("media_player"):
        if s.state not in _PLAYING:
            continue
        a = s.attributes
        what = " – ".join(x for x in (a.get("media_artist"), a.get("media_title")) if x)
        app = a.get("app_name") or a.get("source")
        key = (what, app)
        if what and key in seen:
            continue
        seen.add(key)
        desc = _where(hass, s) + (": " + what if what else "") + (f" [{app}]" if app else "")
        if s.state == "paused":
            desc += " (pauza)"
        out.append(desc)
    return out[:_MAX]


def _by_area(hass: HomeAssistant, states) -> str:
    groups: dict[str, list[str]] = {}
    for s in states:
        groups.setdefault(_area_of(hass, s.entity_id) or "bez pokoju", []).append(_name(s))
    return "; ".join(f"{a}: {', '.join(v[:4])}" + (f" +{len(v) - 4}" if len(v) > 4 else "") for a, v in groups.items())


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

    media = _media(hass)
    if media:
        out.append("Gra / włączone: " + "; ".join(media) + ".")

    opened = [
        _where(hass, s)
        for s in hass.states.async_all("binary_sensor")
        if s.state == STATE_ON and s.attributes.get("device_class") in _OPENINGS
    ]
    if opened:
        out.append("Otwarte: " + ", ".join(opened[:_MAX]) + ".")

    alarms = [
        _where(hass, s)
        for s in hass.states.async_all("binary_sensor")
        if s.state == STATE_ON and s.attributes.get("device_class") in ("smoke", "moisture", "gas", "carbon_monoxide")
    ]
    if alarms:
        out.append("UWAGA, alarm czujnika: " + ", ".join(alarms) + ".")

    # 24.12: diody routera, zegarek AWTRIX, pierścień Nabu to nie lampy – Dariusz nie chce ich słyszeć w „co świeci”
    _nie_lampy = ("gt_ax", "router", "awtrix", "matrix", "zegar", "pierscien", "nabu", "_led_", "status", "aura", "rolety_", "sterowanie")
    lights = [s for s in hass.states.async_all("light") if s.state == STATE_ON
              and not any(x in s.entity_id or x in (s.name or "").lower() for x in _nie_lampy)]
    if lights:
        out.append("Świeci się – " + _by_area(hass, lights) + ".")

    climates = []
    for s in hass.states.async_all("climate"):
        cur = s.attributes.get("current_temperature")
        tgt = s.attributes.get("temperature")
        if cur is not None:
            climates.append(f"{_where(hass, s)} {cur}°" + (f" (ustawione {tgt}°)" if tgt else ""))
    if climates:
        out.append("Temperatury: " + ", ".join(climates[:_MAX]) + ".")

    covers = [
        f"{_where(hass, s)} {s.attributes.get('current_position', '')}%".replace(" %", "")
        for s in hass.states.async_all("cover")
        if s.state == STATE_OPEN
    ]
    if covers:
        out.append("Podniesione osłony: " + ", ".join(covers[:_MAX]) + ".")

    return " ".join(out)


def speakers_list(hass: HomeAssistant) -> str:
    """Głośniki i telewizory z pokojami – żeby wiedział, „gdzie co stoi”."""
    items = []
    for s in hass.states.async_all("media_player"):
        if s.state == "unavailable":
            continue
        items.append(_where(hass, s))
    return ", ".join(items[:15])


def person_for_user(hass: HomeAssistant, user_id: str | None) -> str | None:
    """Imię osoby (person.*) przypisanej do konta, które mówi."""
    if not user_id:
        return None
    for p in hass.states.async_all("person"):
        if p.attributes.get("user_id") == user_id:
            return _name(p)
    return None
