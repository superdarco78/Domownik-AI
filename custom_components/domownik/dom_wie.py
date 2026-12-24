"""Co dom wie (0.14, pomysły 21–30): „co powinienem wiedzieć?”, paczki, śmieci, sen, puls domu, nowe urządzenia.

Pomysły z cudzych projektów (Household Briefing, „Anything I should know?”, Heartbeat), kod własny.
Duch sam szuka encji po słowach i rodzajach – bez sztywnych nazw z jednego domu.
"""
from __future__ import annotations

import re
from datetime import timedelta

from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import DOMAIN

PYTANIE = re.compile(
    r"co (powinienem|powinnam|muszę|trzeba) wiedzie[cć]|co (jest )?wa[zż]nego|co nowego (w domu|u nas)|"
    r"jest co[sś],? co (powinienem|powinnam)|co mnie (dzi[sś] )?czeka|jakie[sś] wie[sś]ci|co s[lł]ycha[cć] w domu",
    re.I,
)
_PACZKA = re.compile(r"paczk|parcel|przesy[lł]k|inpost(?!_air)|dpd|dhl|allegro_one|orlen_paczka", re.I)
_SMIECI = re.compile(r"[sś]mieci|odpad|wyw[oó]z|waste|bio\b|plastik|szk[lł]o|papier|zmieszane|segreg", re.I)
_NIE_SWIATLA = ("gt_ax", "router", "awtrix", "matrix", "zegar", "pierscien", "nabu", "aura", "rolety_", "sterowanie",
                "led_status", "wskaznik", "indicator")


def _st(hass) -> dict:
    return hass.data.setdefault(f"{DOMAIN}_dom_wie", {"powiedziane": {}, "puls": {}, "znane_encje": None})


def _nazwa(s) -> str:
    from .tts import po_ludzku  # noqa: PLC0415

    return po_ludzku(s.name or s.entity_id)


def paczki(hass) -> list[str]:
    """Czujniki paczek z liczbą > 0 (InPost, DPD, Allegro…) – bez czujników powietrza InPost-Air."""
    out = []
    for s in hass.states.async_all("sensor"):
        if not (_PACZKA.search(s.entity_id) or _PACZKA.search(s.name or "")) or "air" in s.entity_id:
            continue
        try:
            n = int(float(s.state))
        except (TypeError, ValueError):
            continue
        if n > 0 and re.search(r"czek|odbi|ready|pickup|paczkomat|do_odbioru|delivered|w_drodze|transit", s.entity_id + (s.name or "").lower()):
            out.append(f"{_nazwa(s)}: {n}")
    return out


def smieci_jutro(hass) -> list[str]:
    """Wywóz jutro: czujnik z liczbą dni = 1, stan z „jutro”, albo kalendarz z wydarzeniem jutro."""
    out = []
    jutro = (dt_util.now() + timedelta(days=1)).date()
    for s in hass.states.async_all(("sensor", "calendar")):
        if not (_SMIECI.search(s.entity_id) or _SMIECI.search(s.name or "")):
            continue
        st = str(s.state).lower()
        dni = s.attributes.get("days") if "days" in s.attributes else s.attributes.get("daysTo")
        if st in ("1", "jutro", "tomorrow") or dni == 1 or "jutro" in st:
            out.append(_nazwa(s))
            continue
        start = s.attributes.get("start_time")
        if s.entity_id.startswith("calendar.") and start:
            d = dt_util.parse_datetime(str(start))
            if d and dt_util.as_local(d).date() == jutro:
                out.append(s.attributes.get("message") or _nazwa(s))
    return out[:3]


def otwarte(hass) -> list[str]:
    utc = dt_util.utcnow()
    out = []
    for s in hass.states.async_all("binary_sensor"):
        if s.state == "on" and s.attributes.get("device_class") in ("window", "door", "garage_door", "opening"):
            if (utc - s.last_changed).total_seconds() > 600:
                out.append(_nazwa(s))
    return out[:4]


def wazne_teraz(hass: HomeAssistant) -> str:
    """Jedna krótka odpowiedź na „co powinienem wiedzieć?” – tylko to, co ważne teraz."""
    czesci = []
    if p := paczki(hass):
        czesci.append("czekają paczki (" + ", ".join(p[:2]) + ")")
    if sm := smieci_jutro(hass):
        czesci.append("jutro wywóz: " + ", ".join(sm))
    if o := otwarte(hass):
        czesci.append("otwarte: " + ", ".join(o))
    try:
        from .problemy import zbierz  # noqa: PLC0415

        if pr := zbierz(hass):
            czesci.append(pr[0][0].lower() + pr[0][1:] if pr[0] else "")
            if len(pr) > 1:
                czesci[-1] += f" i jeszcze {len(pr) - 1} drobnych spraw"
    except Exception:  # noqa: BLE001
        pass
    for s in hass.states.async_all("sensor"):
        if s.attributes.get("device_class") == "battery" and s.attributes.get("unit_of_measurement") == "%":
            try:
                if float(s.state) <= 8:
                    czesci.append(f"słaba bateria: {_nazwa(s)}")
                    break
            except (TypeError, ValueError):
                continue
    if not czesci:
        return "Nic ważnego. W domu spokój."
    t = "; ".join(c for c in czesci if c)
    return t[0].upper() + t[1:] + "."


def spi_dom(hass) -> bool:
    """Lepsze „ktoś śpi”: późno albo ciemno, pokojowe światła zgaszone (bez routera, zegarów, Nabu), nic nie gra,
    a telefon domownika się ładuje albo od 20 min brak ruchu."""
    teraz = dt_util.now()
    slonce = hass.states.get("sun.sun")
    if not (teraz.hour >= 22 or teraz.hour < 7 or (slonce and slonce.state == "below_horizon" and teraz.hour >= 21)):
        return False
    pokojowe = [s for s in hass.states.async_all("light")
                if s.state == "on" and not any(n in s.entity_id for n in _NIE_SWIATLA)]
    if len(pokojowe) > 1 or any(s.state == "playing" for s in hass.states.async_all("media_player")):
        return False
    laduje = any(s.state in ("charging", "full") for s in hass.states.async_all("sensor")
                 if s.entity_id.endswith("_battery_state"))
    utc = dt_util.utcnow()
    ruch = [s for s in hass.states.async_all("binary_sensor")
            if s.attributes.get("device_class") in ("motion", "occupancy", "presence")]
    cisza = bool(ruch) and all(s.state == "off" and (utc - s.last_changed).total_seconds() > 1200 for s in ruch)
    return laduje or cisza


def _raz_dziennie(hass, klucz: str) -> bool:
    st = _st(hass)["powiedziane"]
    dzis = dt_util.now().strftime("%Y-%m-%d")
    if st.get(klucz) == dzis:
        return False
    st[klucz] = dzis
    return True


async def _powiedz(hass, tekst: str, tag: str) -> None:
    from .rece import _engine  # noqa: PLC0415

    if (eng := _engine(hass)) is not None:
        await eng.deliver(tekst, tag=tag, speak=False)


async def _na_powrot(hass, kto: str) -> None:
    """Ktoś wrócił: paczki raz dziennie, wieczorem śmieci raz."""
    if (p := paczki(hass)) and _raz_dziennie(hass, "paczki"):
        await _powiedz(hass, f"{kto}, czeka paczka: {', '.join(p[:2])}.", "paczki")
    if dt_util.now().hour >= 16 and (sm := smieci_jutro(hass)) and _raz_dziennie(hass, "smieci"):
        await _powiedz(hass, f"Jutro wywóz: {', '.join(sm)}. Trzeba wystawić.", "smieci")


async def _wieczor(hass, _now=None) -> None:
    from .proactive import anyone_home  # noqa: PLC0415

    if anyone_home(hass) and (sm := smieci_jutro(hass)) and _raz_dziennie(hass, "smieci"):
        await _powiedz(hass, f"Jutro wywóz: {', '.join(sm)}. Wystawić?", "smieci")


async def _puls(hass, _now=None) -> None:
    """Cichy puls domu co 3 h: ile encji niedostępnych w każdej integracji; zmiany zapisane do „co się zmieniło”."""
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    reg = er.async_get(hass)
    licz: dict[str, int] = {}
    for s in hass.states.async_all():
        if s.state == "unavailable" and (e := reg.async_get(s.entity_id)) and e.platform:
            licz[e.platform] = licz.get(e.platform, 0) + 1
    st = _st(hass)
    stare = st.get("puls") or {}
    zmiany = []
    for k in set(licz) | set(stare):
        a, b = stare.get(k, 0), licz.get(k, 0)
        if b - a >= 3:
            zmiany.append(f"{k}: {b - a} więcej niedostępnych")
        elif a - b >= 3:
            zmiany.append(f"{k}: wróciło {a - b}")
    st["puls"] = licz
    if stare and zmiany:
        hist = st.setdefault("puls_zmiany", [])
        hist.append(f"{dt_util.now():%d.%m %H:%M} " + "; ".join(zmiany[:4]))
        del hist[:-12]


@callback
def _nowe_urzadzenie(hass, ev) -> None:
    """Nowa encja w HA (pomysł 29): zapisz do „propozycje nazw” – Duch zapyta przy rozmowie i nada polską nazwę."""
    if ev.data.get("action") != "create":
        return
    eid = ev.data.get("entity_id", "")
    if not eid.startswith(("light.", "switch.", "cover.", "climate.", "media_player.", "fan.")):
        return
    lst = _st(hass).setdefault("nowe", [])
    lst.append(eid)
    del lst[:-10]


def nowe_do_nazwania(hass) -> list[str]:
    return list(_st(hass).get("nowe", []))


def async_start(hass: HomeAssistant) -> list:
    from homeassistant.helpers.event import async_track_time_change  # noqa: PLC0415
    from homeassistant.helpers.event import async_track_time_interval  # noqa: PLC0415

    unsubs = []

    @callback
    def _osoba(ev) -> None:
        n, o = ev.data.get("new_state"), ev.data.get("old_state")
        if n and o and n.state == "home" and o.state not in ("home", "unavailable", "unknown"):
            hass.async_create_task(_na_powrot(hass, n.name))

    @callback
    def _zmiana(ev) -> None:
        if str(ev.data.get("entity_id", "")).startswith("person."):
            _osoba(ev)

    unsubs.append(hass.bus.async_listen("state_changed", _zmiana))

    @callback
    def _rejestr(ev) -> None:
        _nowe_urzadzenie(hass, ev)

    async def _minuta(now) -> None:
        await _co_minute(hass, now)

    async def _wiecz(now) -> None:
        await _wieczor(hass, now)

    async def _pul(now) -> None:
        await _puls(hass, now)

    unsubs.append(hass.bus.async_listen("entity_registry_updated", _rejestr))
    unsubs.append(async_track_time_change(hass, _minuta, second=5))
    unsubs.append(async_track_time_change(hass, _wiecz, hour=19, minute=30, second=0))
    unsubs.append(async_track_time_interval(hass, _pul, timedelta(hours=3)))
    hass.async_create_task(wczytaj_rutyny(hass))
    return unsubs


# ---------- narzędzia (pomysły 27 i 29) ----------
import voluptuous as vol  # noqa: E402
from homeassistant.helpers import llm  # noqa: E402
from homeassistant.helpers.storage import Store  # noqa: E402

_NIGDY = ("lock.", "alarm_control_panel.", "brama", "gate", "garage", "garaz", "domofon", "furtk",
          "parental", "block_internet", "plugin", "gniazd")
_rutyny_store: Store | None = None


def _rutyny(hass) -> list:
    return _st(hass).setdefault("rutyny", [])


async def wczytaj_rutyny(hass) -> None:
    global _rutyny_store  # noqa: PLW0603
    _rutyny_store = Store(hass, 1, "domownik_rutyny")
    _st(hass)["rutyny"] = (await _rutyny_store.async_load() or {}).get("lista", [])


def _zapisz_rutyny(hass) -> None:
    if _rutyny_store:
        _rutyny_store.async_delay_save(lambda: {"lista": _rutyny(hass)}, 3)


async def _co_minute(hass, now=None) -> None:
    now = dt_util.now()
    hhmm = f"{now.hour:02d}:{now.minute:02d}"
    for r in _rutyny(hass):
        if r.get("godzina") != hhmm or (r.get("dni") and now.weekday() not in r["dni"]):
            continue
        dom, _, usl = r["usluga"].partition(".")
        try:
            await hass.services.async_call(dom, usl, {"entity_id": r["encje"]}, blocking=False)
        except Exception:  # noqa: BLE001
            pass


class Rutyna(llm.Tool):
    name = "duch_rutyna"
    description = (
        "Rutyna na słowo, trzymana w Duchu (bez nowej automatyzacji): „rób tak codziennie o 22”, „w dni robocze o 6:30 "
        "włącz grzanie w łazience”. akcja: 'dodaj' (godzina HH:MM, usluga np. light.turn_off, encje = lista entity_id, "
        "dni = lista 0–6 od poniedziałku, puste = codziennie, opis), 'lista', 'usun' (fragment opisu). Nigdy zamki, brama, "
        "alarm, gniazdka i internet dzieci. „przestań to robić” = usun."
    )
    parameters = vol.Schema({
        vol.Required("akcja"): vol.In(["dodaj", "lista", "usun"]),
        vol.Optional("godzina"): str, vol.Optional("usluga"): str, vol.Optional("encje"): [str],
        vol.Optional("dni"): [int], vol.Optional("opis"): str,
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        lst = _rutyny(hass)
        if a["akcja"] == "lista":
            return {"rutyny": [f"{r['godzina']} {r.get('opis') or r['usluga']}" for r in lst] or ["brak"]}
        if a["akcja"] == "usun":
            frag = str(a.get("opis") or "").lower()
            przed = len(lst)
            lst[:] = [r for r in lst if frag not in (r.get("opis") or "").lower() + r["usluga"]]
            _zapisz_rutyny(hass)
            return {"usuniete": przed - len(lst)}
        g = str(a.get("godzina") or "")
        m = re.match(r"^(\d{1,2})[:.](\d{2})$", g) or re.match(r"^(\d{1,2})$", g)
        encje = [e for e in (a.get("encje") or []) if hass.states.get(e)]
        usl = str(a.get("usluga") or "")
        if not m or not encje or "." not in usl or any(n in e for e in encje + [usl] for n in _NIGDY):
            return {"blad": "podaj godzinę HH:MM, usługę i istniejące encje (bez zamków, bramy, alarmu, gniazdek)"}
        godz = f"{int(m.group(1)):02d}:{int(m.group(2)) if m.lastindex and m.lastindex > 1 else 0:02d}"
        lst.append({"godzina": godz, "usluga": usl, "encje": encje, "dni": a.get("dni") or [],
                    "opis": str(a.get("opis") or "")[:80]})
        del lst[:-30]
        _zapisz_rutyny(hass)
        return {"zapisane": f"{godz} {usl} {', '.join(encje)}. Potwierdź jednym zdaniem i dodaj, że „przestań” to odwoła."}


class Nazwij(llm.Tool):
    name = "duch_nazwij"
    description = (
        "Nadaj urządzeniu polską nazwę (i opcjonalnie pokój) – TYLKO po „tak” domownika. Zmienia samą nazwę i dodaje "
        "starą jako alias; identyfikatora encji nie rusza."
    )
    parameters = vol.Schema({vol.Required("encja"): str, vol.Required("nazwa"): str, vol.Optional("pokoj"): str})

    async def async_call(self, hass, tool_input, llm_context):
        from homeassistant.helpers import area_registry as ar, entity_registry as er  # noqa: PLC0415

        a = tool_input.tool_args
        reg = er.async_get(hass)
        e = reg.async_get(a["encja"])
        if not e or any(n in a["encja"] for n in _NIGDY):
            return {"blad": "nie ma takiej encji albo to zabezpieczenie"}
        stara = e.name or e.original_name or ""
        aliasy = {str(x) for x in (e.aliases or set()) if isinstance(x, str)}
        if stara:
            aliasy.add(stara)
        zmiany = {"name": str(a["nazwa"])[:60], "aliases": aliasy}
        if pk := a.get("pokoj"):
            area = next((x for x in ar.async_get(hass).async_list_areas()
                         if x.name.lower() == str(pk).lower() or str(pk).lower() in [al.lower() for al in x.aliases]), None)
            if area:
                zmiany["area_id"] = area.id
        try:
            reg.async_update_entity(a["encja"], **zmiany)
        except Exception as err:  # noqa: BLE001
            return {"blad": str(err)[:120]}
        st = _st(hass).get("nowe", [])
        if a["encja"] in st:
            st.remove(a["encja"])
        return {"zrobione": f"{a['encja']} → {a['nazwa']}"}


NARZEDZIA = (Rutyna, Nazwij)


def gdzie_jestem(hass) -> str | None:
    """Pokój z najświeższym ruchem (pomysł 14: „zgaś u mnie” bez głośnika w pokoju)."""
    from homeassistant.helpers import area_registry as ar, entity_registry as er  # noqa: PLC0415

    reg, areas = er.async_get(hass), ar.async_get(hass)
    najn = None
    for s in hass.states.async_all("binary_sensor"):
        if s.attributes.get("device_class") not in ("motion", "occupancy", "presence"):
            continue
        e = reg.async_get(s.entity_id)
        area_id = e.area_id if e else None
        if not area_id and e and e.device_id:
            from homeassistant.helpers import device_registry as dr  # noqa: PLC0415

            d = dr.async_get(hass).async_get(e.device_id)
            area_id = d.area_id if d else None
        if not area_id:
            continue
        kiedy = s.last_changed if s.state == "on" else s.last_changed - timedelta(minutes=1)
        if najn is None or kiedy > najn[0]:
            najn = (kiedy, area_id)
    if not najn or (dt_util.utcnow() - najn[0]).total_seconds() > 1800:
        return None
    a = areas.async_get_area(najn[1])
    return a.name if a else None
