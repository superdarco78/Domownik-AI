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



# Co powiedzieć w nagłym przypadku (krótko, konkretnie; numery alarmowe w Polsce).
_CO_ROBIC = {
    "smoke": "Dym: wyprowadź wszystkich na zewnątrz, nie otwieraj gorących drzwi, nie wracaj po rzeczy; zadzwoń 112 (straż 998).",
    "gas": "Gaz: nie zapalaj światła ani niczego elektrycznego, otwórz okna, zakręć gaz, wyjdź z domu; zadzwoń 992 albo 112.",
    "carbon_monoxide": "Czad: otwórz okna, wyprowadź wszystkich na świeże powietrze, wyłącz piec lub kominek; zadzwoń 112.",
    "moisture": "Zalanie: zakręć główny zawór wody, wyłącz prąd w zalanym miejscu, nie dotykaj mokrych gniazdek.",
}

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


def find_events(hass: HomeAssistant):
    """Zdarzenia dla silnika Dusza: (klucz, Zdarzenie, encje_do_akcji)."""
    from .dusza import Zdarzenie  # noqa: PLC0415

    now = dt_util.now()
    g = now.hour + now.minute / 60
    out = []
    weather = next(iter(hass.states.async_all("weather")), None)
    raining = bool(weather and weather.state in RAINY)
    temp = _outdoor_temp(hass)
    utc = dt_util.utcnow()
    for s in hass.states.async_all("binary_sensor"):
        if s.state != STATE_ON or s.attributes.get("device_class") not in OPENINGS:
            continue
        minutes = int((utc - s.last_changed).total_seconds() // 60)
        if raining and minutes >= 3:
            out.append((f"deszcz:{s.entity_id}", Zdarzenie(g, "deszcz", {"otwarte_okna": f"{_name(s)} od {minutes} min", "pogoda": weather.state}), []))
        elif temp is not None and temp < 10 and minutes >= 30:
            out.append((f"zimno:{s.entity_id}", Zdarzenie(g, "okno_zimno", {"otwarte": f"{_name(s)} od {minutes} min", "na_dworze": f"{temp:.0f} stopni"}), []))
    people = hass.states.async_all("person")
    if people and all(p.state != "home" for p in people):
        empty = max(p.last_changed for p in people)
        mins = int((utc - empty).total_seconds() // 60)
        lights = [s for s in hass.states.async_all("light") if s.state == STATE_ON]
        if mins >= 15 and lights:
            names = ", ".join(_name(s) for s in lights[:6])
            out.append(("pusto:swiatla", Zdarzenie(g, "pusty_dom", {"swiatla": names, "nikogo_od_min": mins, "mozna": f"swiatlo:zgaś {names}"}), [s.entity_id for s in lights]))
    return out


_KONIEC = {"end", "finished", "complete", "completed", "koniec", "zakończono", "zakonczono", "done"}
_AGD = ("pralk", "zmywar", "suszar", "washer", "dishwasher", "dryer")
_ZEWN = ("zewn", "dwór", "dwor", "outdoor", "balkon", "taras", "ogród", "ogrod")


def find_more_events(hass: HomeAssistant):
    """Kolejne zmysły (0.3): powrót, alarmy czujników, garaż, AGD, wilgoć, smog, baterie."""
    from .dusza import Zdarzenie  # noqa: PLC0415

    now = dt_util.now()
    g = now.hour + now.minute / 60
    utc = dt_util.utcnow()
    out = []

    def mins(s) -> int:
        return int((utc - s.last_changed).total_seconds() // 60)

    for p in hass.states.async_all("person"):
        if p.state == "home" and mins(p) <= 6:
            out.append((f"powrot:{p.entity_id}:{now.date()}", Zdarzenie(g, "powrot", {"kto": _name(p)}), []))

    for s in hass.states.async_all("binary_sensor"):
        dc = s.attributes.get("device_class")
        if s.state != STATE_ON:
            continue
        if dc in ("smoke", "moisture", "gas", "carbon_monoxide"):
            out.append((f"alarm:{s.entity_id}", Zdarzenie(g, "alarm_czujnik", {"czujnik": _name(s), "rodzaj": dc, "co_robic": _CO_ROBIC[dc]}), []))
        elif (dc == "garage_door" or "garaż" in _name(s).lower() or "garaz" in s.entity_id) and mins(s) >= 15:
            out.append((f"garaz:{s.entity_id}", Zdarzenie(g, "garaz_otwarty", {"co": _name(s), "otwarte_od_min": mins(s), "mozna": "brama:zamknij"}), []))

    for s in hass.states.async_all("sensor"):
        n = _name(s).lower()
        dc = s.attributes.get("device_class")
        if any(a in n or a in s.entity_id for a in _AGD) and str(s.state).lower() in _KONIEC and mins(s) <= 15:
            out.append((f"agd:{s.entity_id}:{now.date()}:{now.hour}", Zdarzenie(g, "pralka_koniec", {"urzadzenie": _name(s)}), []))
            continue
        try:
            v = float(s.state)
        except (TypeError, ValueError):
            continue
        if dc == "humidity" and v >= 72 and not any(z in n for z in _ZEWN):
            out.append((f"wilgoc:{s.entity_id}", Zdarzenie(g, "wilgoc", {"gdzie": _name(s), "wilgotnosc": f"{v:.0f}%"}), []))
        elif dc == "pm25" and v >= 50:
            out.append((f"smog:{s.entity_id}", Zdarzenie(g, "smog", {"gdzie": _name(s), "pm25": f"{v:.0f}"}), []))
        elif dc == "battery" and v <= 8 and s.attributes.get("unit_of_measurement") == "%":
            out.append((f"bateria:{s.entity_id}:{now.date()}", Zdarzenie(g, "bateria", {"urzadzenie": _name(s), "bateria": f"{v:.0f}%"}), []))
    return out


def anyone_home(hass: HomeAssistant) -> bool:
    people = hass.states.async_all("person")
    return any(p.state == "home" for p in people) if people else True


def someone_busy(hass: HomeAssistant) -> bool:
    return any(s.state == "playing" and s.attributes.get("device_class") == "tv" or (s.state == "playing" and "tv" in s.entity_id) for s in hass.states.async_all("media_player"))
