"""Dom, który sam pilnuje drobiazgów (pomysły podpatrzone w cudzych domach, napisane po swojemu).

Wszystko z tego, co już jest w HA – bez nowego sprzętu i bez nowych automatyzacji, a urządzenia
znajduje sam (po rodzaju czujnika i nazwie), więc działa też w innych domach:
- 🌧️ Deszcz za chwilę: gdy jakieś okno jest otwarte, co 10 min zerka w prognozę minutową (Open-Meteo)
  i mówi „za kwadrans zacznie padać, a okno w kuchni jest otwarte”.
- 🧺 Pranie w bębnie: pralka skończyła, a drzwiczki dalej zamknięte – przypomina (45 min, potem co
  1,5 h, najwyżej 3 razy, nie w nocy), aż ktoś je otworzy.
- ⚡ Brak prądu: UPS przeszedł na baterię – od razu mówi, ile zostało; gdy prąd wraca – też.
- 🔋 Baterie: raz w tygodniu jedno zbiorcze zdanie o słabych bateriach i czujnikach, które ucichły.
- 💨 Wietrzyć czy nie: wilgotność bezwzględna w pokojach i na dworze (g/m³) – duch_wietrzenie.
Każde sprawdzenie to tylko odczyt stanów (lekkie); prognoza – jedno małe zapytanie, tylko przy otwartym oknie.
"""

from __future__ import annotations

import logging
import math
import time
from datetime import timedelta

import aiohttp
import voluptuous as vol
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import (
    async_call_later,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
_K = f"{DOMAIN}_dom"


def _eng(hass):
    from .rece import _engine

    return _engine(hass)


def _wl(hass, klucz: str) -> bool:
    e = _eng(hass)
    return bool(e) and e.options.get(klucz, True) is not False


async def _powiedz(hass, tekst: str, tag: str, pilne: bool = False) -> None:
    e = _eng(hass)
    if e is None:
        return
    try:
        await e.deliver(tekst, tag, pilne=pilne)
    except Exception:
        _LOGGER.debug("dom: deliver", exc_info=True)


def _pokoj(hass, entity_id: str) -> str:
    ent = er.async_get(hass).async_get(entity_id)
    area = None
    if ent:
        area = ent.area_id
        if not area and ent.device_id and (d := dr.async_get(hass).async_get(ent.device_id)):
            area = d.area_id
    if area and (a := ar.async_get(hass).async_get_area(area)):
        return a.name
    s = hass.states.get(entity_id)
    return s.name if s else entity_id


def _miejscownik(pokoj: str) -> str:
    """„Kuchnia” → „w kuchni” (najczęstsze nazwy pokoi; reszta „w pokoju X”)."""
    p = pokoj.strip()
    znane = {"kuchnia": "w kuchni", "salon": "w salonie", "łazienka": "w łazience", "lazienka": "w łazience",
             "dzieci": "u dzieci", "przedpokój": "w przedpokoju", "przedpokoj": "w przedpokoju",
             "sypialnia": "w sypialni", "gabinet": "w gabinecie", "garaż": "w garażu", "strych": "na strychu",
             "korytarz": "na korytarzu", "pokój dzieci": "w pokoju dzieci", "taras": "na tarasie"}
    return znane.get(p.lower(), f"w pomieszczeniu {p}")


# ---------- okna ----------
def otwarte_okna(hass) -> list[str]:
    wynik = []
    for s in hass.states.async_all("binary_sensor"):
        if s.state != "on" or s.attributes.get("device_class") != "window":
            continue
        eid = s.entity_id
        if any(x in eid for x in ("rezerwa", "bypass", "pralk", "test")):
            continue
        ent = er.async_get(hass).async_get(eid)
        if ent and (ent.disabled_by or ent.hidden_by):
            continue
        wynik.append(eid)
    return wynik


# ---------- 🌧️ deszcz za chwilę ----------
async def prognoza_minutowa(hass) -> list[tuple[str, float]] | None:
    """Opady co 15 min na najbliższe 2 h (Open-Meteo, bez klucza)."""
    lat, lon = hass.config.latitude, hass.config.longitude
    url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat:.3f}&longitude={lon:.3f}"
           "&minutely_15=precipitation&forecast_minutely_15=8&timezone=auto")
    try:
        async with async_get_clientsession(hass).get(url, timeout=aiohttp.ClientTimeout(total=15)) as r:
            if r.status != 200:
                return None
            d = await r.json()
    except Exception:  # noqa: BLE001
        return None
    m = d.get("minutely_15") or {}
    return list(zip(m.get("time") or [], [float(x or 0) for x in (m.get("precipitation") or [])]))


def kiedy_deszcz(prog: list[tuple[str, float]], teraz=None) -> int | None:
    """Za ile minut zacznie padać (≥0,2 mm/15 min), gdy teraz nie pada. None = nie będzie albo już pada."""
    if not prog:
        return None
    teraz = teraz or dt_util.now()
    przyszle = []
    for t, mm in prog:
        try:
            kiedy = dt_util.parse_datetime(t)
            if kiedy and kiedy.tzinfo is None:
                kiedy = kiedy.replace(tzinfo=teraz.tzinfo)
        except (TypeError, ValueError):
            kiedy = None
        if kiedy:
            przyszle.append(((kiedy - teraz).total_seconds() / 60, mm))
    if any(-15 < m <= 0 and mm >= 0.2 for m, mm in przyszle):
        return None  # już pada
    for m, mm in sorted(przyszle):
        if 0 < m <= 60 and mm >= 0.2:
            return max(5, int(round(m / 5) * 5))
    return None


async def _sprawdz_deszcz(hass, _now=None) -> None:
    if not _wl(hass, "dom_deszcz"):
        return
    okna = otwarte_okna(hass)
    st = hass.data.setdefault(_K, {})
    if not okna or time.monotonic() - st.get("deszcz", -1e9) < 3 * 3600:
        return
    za = kiedy_deszcz(await prognoza_minutowa(hass) or [])
    if za is None:
        return
    pokoje = sorted({_pokoj(hass, e) for e in okna})
    gdzie = ", ".join(_miejscownik(p) for p in pokoje[:3])
    st["deszcz"] = time.monotonic()
    okno = "okno jest otwarte" if len(okna) == 1 else "okna są otwarte"
    await _powiedz(hass, f"🌧️ Za jakieś {za} minut zacznie padać, a {okno} {gdzie}.", "deszcz_okno")


# ---------- 🧺 pranie w bębnie ----------
def _drzwi_pralki(hass) -> str | None:
    for s in hass.states.async_all("binary_sensor"):
        if "pralk" in s.entity_id and s.attributes.get("device_class") in ("door", "window", "opening") \
                and s.state in ("on", "off"):
            return s.entity_id
    return None


@callback
def _pralka_skonczyla(hass) -> None:
    st = hass.data.setdefault(_K, {})
    drzwi = _drzwi_pralki(hass)
    if not drzwi or not _wl(hass, "dom_pranie"):
        return
    st["pranie"] = {"od": time.monotonic(), "ile": 0, "drzwi": drzwi}
    _zaplanuj_pranie(hass, 45 * 60)


def _zaplanuj_pranie(hass, za_s: float) -> None:
    st = hass.data.setdefault(_K, {})
    if u := st.pop("pranie_timer", None):
        u()

    async def _przypomnij(_now=None):
        p = st.get("pranie")
        if not p:
            return
        h = dt_util.now().hour
        if h >= 22 or h < 7:  # nocą nie – rano jeszcze raz
            _zaplanuj_pranie(hass, ((7 - h) % 24) * 3600 + 600)
            return
        p["ile"] += 1
        minut = int((time.monotonic() - p["od"]) / 60)
        czas = f"{minut // 60} godz." if minut >= 90 else f"{minut} minut"
        await _powiedz(hass, f"🧺 Pranie czeka w pralce już {czas} – warto je wyjąć, zanim zacznie pachnieć.", "pranie_beben")
        if p["ile"] < 3:
            _zaplanuj_pranie(hass, 90 * 60)
        else:
            st.pop("pranie", None)

    st["pranie_timer"] = async_call_later(hass, za_s, _przypomnij)


@callback
def _zmiana_stanu(hass, event) -> None:
    st = hass.data.setdefault(_K, {})
    eid = event.data.get("entity_id", "")
    nowy = event.data.get("new_state")
    stary = event.data.get("old_state")
    if not nowy:
        return
    # pralka skończyła: zdarzenie LG albo „zakończono cykl”
    if eid.startswith("event.") and "pralk" in eid and nowy.attributes.get("event_type") == "washing_is_complete" \
            and (not stary or stary.state != nowy.state) or eid.startswith("binary_sensor.") and "pralk" in eid and "zakonczon" in eid and nowy.state == "on" \
            and stary and stary.state == "off" and "pranie" not in st:
        _pralka_skonczyla(hass)
    # drzwiczki otwarte – koniec przypominania
    if (p := st.get("pranie")) and eid == p.get("drzwi") and nowy.state == "on":
        st.pop("pranie", None)
        if u := st.pop("pranie_timer", None):
            u()
    # ⚡ UPS
    if eid.startswith("sensor.") and "ups" in eid and eid.endswith("_status") and stary and stary.state != nowy.state \
            and _wl(hass, "dom_ups"):
        hass.async_create_task(_ups(hass, eid, stary.state, nowy.state))


# ---------- ⚡ UPS ----------
def _pozostalo(hass, status_eid: str) -> str:
    baza = status_eid.removesuffix("_status")
    for kand in (f"{baza}_pozostaly_czas", f"{baza}_time_left", f"{baza}_runtime"):
        if (s := hass.states.get(kand)) and s.state not in ("unknown", "unavailable"):
            try:
                return f"{int(float(s.state))} minut"
            except ValueError:
                return s.state
    return ""


async def _ups(hass, eid: str, stary: str, nowy: str) -> None:
    st, nw = stary.upper(), nowy.upper()
    if "ONBATT" in nw and "ONBATT" not in st:
        ile = _pozostalo(hass, eid)
        await _powiedz(hass, "⚡ Padł prąd – serwer jedzie na UPS-ie" + (f", baterii starczy na jakieś {ile}." if ile else "."),
                       "ups", pilne=True)
    elif "ONLINE" in nw and "ONBATT" in st:
        await _powiedz(hass, "⚡ Prąd wrócił, UPS znowu ładuje baterię.", "ups", pilne=True)


# ---------- 🔋 baterie raz w tygodniu ----------
def przeglad_baterii(hass, prog: float = 15.0, cisza_h: float = 72.0) -> tuple[list[str], list[str]]:
    slabe, ciche = [], []
    teraz = dt_util.utcnow()
    reg = er.async_get(hass)
    for s in hass.states.async_all("sensor"):
        if s.attributes.get("device_class") != "battery" or "telefon" in s.entity_id or "phone" in s.entity_id:
            continue
        ent = reg.async_get(s.entity_id)
        if ent and (ent.disabled_by or ent.hidden_by):
            continue
        nazwa = s.name.replace(" Bateria", "").replace(" bateria", "").replace(" Battery", "")
        try:
            v = float(s.state)
        except ValueError:
            continue
        if v <= prog:
            slabe.append(f"{nazwa} ({int(v)}%)")
        elif (teraz - s.last_reported).total_seconds() > cisza_h * 3600:
            ciche.append(nazwa)
    return slabe, ciche


async def _baterie(hass, _now=None) -> None:
    if not _wl(hass, "dom_baterie"):
        return
    slabe, ciche = przeglad_baterii(hass)
    if not slabe and not ciche:
        return
    czesci = []
    if slabe:
        czesci.append("słabe baterie: " + ", ".join(slabe[:8]))
    if ciche:
        czesci.append("od 3 dni nic nie mówią: " + ", ".join(ciche[:6]))
    await _powiedz(hass, "🔋 Tygodniowy przegląd – " + "; ".join(czesci) + ".", "baterie")


# ---------- 💨 wietrzyć czy nie ----------
def wilgotnosc_bezwzgledna(temp_c: float, rh: float) -> float:
    """g/m³ (wzór Magnusa)."""
    ps = 6.112 * math.exp(17.67 * temp_c / (temp_c + 243.5))
    return round(ps * rh * 2.1674 / (273.15 + temp_c), 1)


def _num(hass, eid: str) -> float | None:
    s = hass.states.get(eid)
    try:
        return float(s.state) if s else None
    except ValueError:
        return None


def pomiary_pokoi(hass) -> tuple[dict[str, tuple[float, float]], tuple[float, float] | None]:
    """{pokój: (temp, wilgotność)} w środku i (temp, wilgotność) na dworze – znalezione same."""
    zew_t = zew_h = None
    pokoje: dict[str, dict[str, float]] = {}
    for s in hass.states.async_all("sensor"):
        dc = s.attributes.get("device_class")
        if dc not in ("temperature", "humidity"):
            continue
        v = _num(hass, s.entity_id)
        if v is None:
            continue
        eid = s.entity_id
        if any(x in eid for x in ("zewn", "outdoor", "outside", "na_dworze")):
            if dc == "temperature" and zew_t is None:
                zew_t = v
            elif dc == "humidity" and zew_h is None:
                zew_h = v
            continue
        if any(x in eid for x in ("gniazd", "ups", "cpu", "serwer", "inpost", "zegarek", "panel", "termostat", "piec", "lodow", "zamraz")):
            continue
        p = _pokoj(hass, eid)
        if p == s.name:  # bez pokoju
            continue
        pokoje.setdefault(p, {}).setdefault(dc, v)
    if zew_t is None and (w := next(iter(hass.states.async_all("weather")), None)):
        zew_t, zew_h = w.attributes.get("temperature"), w.attributes.get("humidity")
    wynik = {p: (d["temperature"], d["humidity"]) for p, d in pokoje.items() if "temperature" in d and "humidity" in d}
    return wynik, ((zew_t, zew_h) if zew_t is not None and zew_h is not None else None)


def ocena_wietrzenia(pokoje: dict[str, tuple[float, float]], dwor: tuple[float, float] | None) -> dict:
    if not dwor:
        return {"blad": "nie znalazłem czujnika temperatury i wilgotności na dworze"}
    ah_dwor = wilgotnosc_bezwzgledna(*dwor)
    wynik = {}
    for p, (t, rh) in pokoje.items():
        ah = wilgotnosc_bezwzgledna(t, rh)
        if rh >= 60 and ah - ah_dwor >= 1.5:
            rada = "wietrz – na dworze powietrze jest suchsze, wilgoć wyjdzie" + (" (ryzyko pleśni)" if rh >= 70 else "")
        elif rh >= 60:
            rada = "wietrzenie nie pomoże – na dworze jest równie wilgotno, lepiej osuszacz"
        elif rh < 35:
            rada = "za sucho – nie wietrz długo zimą"
        else:
            rada = "w porządku"
        wynik[p] = {"temp": t, "wilgotnosc_proc": rh, "g_m3": ah, "rada": rada}
    return {"na_dworze": {"temp": dwor[0], "wilgotnosc_proc": dwor[1], "g_m3": ah_dwor}, "pokoje": wynik}


class Wietrzenie(llm.Tool):
    name = "duch_wietrzenie"
    description = (
        "Czy wietrzyć: porównuje wilgotność bezwzględną (g/m³) w pokojach i na dworze i mówi, gdzie wietrzenie "
        "pomoże, a gdzie lepiej osuszacz. Użyj przy „wietrzyć?”, „czemu tak wilgotno”, „parują okna”, „pleśń”."
    )
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context):
        pokoje, dwor = pomiary_pokoi(hass)
        o = ocena_wietrzenia(pokoje, dwor)
        if okna := otwarte_okna(hass):
            o["otwarte_okna"] = sorted({_pokoj(hass, e) for e in okna})
        # wykonalność teraz (przydatność × wykonalność): pada, wichura albo mróz zmieniają radę
        if w := next(iter(hass.states.async_all("weather")), None):
            if w.state in ("rainy", "pouring", "snowy", "snowy-rainy", "hail", "lightning-rainy"):
                o["teraz"] = "pada – wietrz krótko i szeroko albo poczekaj, aż przestanie"
            elif w.state == "windy" or (w.attributes.get("wind_speed") or 0) > 50:
                o["teraz"] = "mocno wieje – tylko krótko"
            elif dwor := (o.get("na_dworze") or {}).get("temp"):
                if dwor < -5:
                    o["teraz"] = "mróz – 3–5 minut na oścież, nie uchylaj na długo"
        return o


# ---------- start ----------
@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{_K}_unsub"):
        return

    async def _deszcz(now=None):
        try:
            await _sprawdz_deszcz(hass, now)
        except Exception:
            _LOGGER.debug("dom: deszcz", exc_info=True)

    async def _bat(now=None):
        if dt_util.now().weekday() == 6:  # niedziela
            try:
                await _baterie(hass, now)
            except Exception:
                _LOGGER.debug("dom: baterie", exc_info=True)

    @callback
    def _ev(event):
        try:
            _zmiana_stanu(hass, event)
        except Exception:
            _LOGGER.debug("dom: zdarzenie", exc_info=True)

    u = [
        async_track_time_interval(hass, _deszcz, timedelta(minutes=10)),
        async_track_time_change(hass, _bat, hour=10, minute=15, second=0),
        hass.bus.async_listen(EVENT_STATE_CHANGED, _ev),
    ]

    def _stop():
        for f in u:
            f()
        if t := hass.data.get(_K, {}).pop("pranie_timer", None):
            t()

    hass.data[f"{_K}_unsub"] = _stop


@callback
def async_stop(hass: HomeAssistant) -> None:
    if f := hass.data.pop(f"{_K}_unsub", None):
        f()


NARZEDZIA = [Wietrzenie]
