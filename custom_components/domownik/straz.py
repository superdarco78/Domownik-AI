"""Przypomnienia na czas („za 20 minut pizza”, „o 17 lekarz”), czuwanie nad urządzeniem
(„powiedz, jak piekarnik będzie włączony pół godziny”) i przegląd bezpieczeństwa domu.
Pomysły z podobnych projektów (sentient, llm-reminders, jarvis-aio) – kod własny."""

from __future__ import annotations

import re
from datetime import timedelta

import voluptuous as vol
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import DOMAIN

POWTORZ_MIN = 5
ILE_POWTORZEN = 2


def _st(hass):
    from .rece import _store  # noqa: PLC0415

    return _store(hass)


def _zapisz(hass):
    from homeassistant.helpers.dispatcher import async_dispatcher_send  # noqa: PLC0415

    from .const import SIGNAL_UPDATED  # noqa: PLC0415
    from .rece import _save  # noqa: PLC0415

    _save(hass)
    async_dispatcher_send(hass, SIGNAL_UPDATED)


def kiedy_z(teraz, za_minut=None, o_godzinie: str | None = None):
    if za_minut:
        return teraz + timedelta(minutes=float(za_minut))
    if o_godzinie and (m := re.match(r"^\s*(\d{1,2})(?:[:.](\d{2}))?\s*$", o_godzinie)):
        t = teraz.replace(hour=int(m[1]) % 24, minute=int(m[2] or 0), second=0, microsecond=0)
        return t if t > teraz else t + timedelta(days=1)
    return None


class Przypomnij(llm.Tool):
    name = "duch_przypomnij"
    description = (
        "Przypomnienie NA CZAS: za_minut (np. 20) albo o_godzinie ('17:30'). Albo CZUWANIE: encja + stan + przez_minut "
        "(„powiedz, jak piekarnik będzie włączony pół godziny”, „daj znać, jak pralka skończy” = stan 'off'). "
        "Na wyjście/powrót użyj duch_przypomnij_przy. 'lista' – pokaż, 'anuluj' z fragmentem tekstu. BUDZIK („obudź mnie o 6:30”, „budzik”): dzwonek=true – zadzwoni na głośniku Nabu (krótki klik = drzemka 5 min, przytrzymanie = wyłącz)."
    )
    parameters = vol.Schema({
        vol.Optional("tekst"): str, vol.Optional("za_minut"): vol.Coerce(float), vol.Optional("o_godzinie"): str,
        vol.Optional("encja"): str, vol.Optional("stan"): str, vol.Optional("przez_minut", default=0): vol.Coerce(float),
        vol.Optional("lista", default=False): bool, vol.Optional("anuluj"): str,
        vol.Optional("dzwonek", default=False): bool,
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        lst = _st(hass).setdefault("przypomnienia_czas", [])
        if a.get("lista"):
            return {"przypomnienia": [{"tekst": p["tekst"], "kiedy": p.get("kiedy") or f"gdy {p['encja']} = {p['stan']}"}
                                      for p in lst] or ["brak"]}
        if fr := a.get("anuluj"):
            przed = len(lst)
            lst[:] = [p for p in lst if fr.lower() not in p["tekst"].lower()]
            _zapisz(hass)
            return {"anulowane": przed - len(lst)}
        tekst = str(a.get("tekst") or "")[:200]
        if not tekst:
            return {"potrzebne": "o czym przypomnieć"}
        teraz = dt_util.now()
        if a.get("encja"):
            eid = str(a["encja"]).strip()
            if hass.states.get(eid) is None:
                return {"nie_wyszlo": f"nie ma encji {eid} – znajdź ją duch_szukaj"}
            lst.append({"tekst": tekst, "encja": eid, "stan": str(a.get("stan") or "on"),
                        "przez_min": float(a.get("przez_minut") or 0), "od": None, "powt": 0})
            _zapisz(hass)
            return {"czuwam": f"{eid} = {a.get('stan') or 'on'}", "jak_mowic": "potwierdź krótko"}
        k = kiedy_z(teraz, a.get("za_minut"), a.get("o_godzinie"))
        if not k:
            return {"potrzebne": "za ile minut albo o której"}
        lst.append({"tekst": tekst, "kiedy": k.isoformat(timespec="minutes"), "powt": 0,
                    **({"dzwonek": True} if a.get("dzwonek") else {})})
        _zapisz(hass)
        return {"ustawione": k.strftime("%H:%M"), "jak_mowic": "potwierdź krótko, godzinę po ludzku"}


def do_powiedzenia(lst: list[dict], teraz, stany: dict[str, str]) -> list[dict]:
    """Które przypomnienia teraz odpalić (czysta logika do testów). Zmienia lst w miejscu."""
    out = []
    for p in list(lst):
        if "encja" in p:
            ok = stany.get(p["encja"]) == p["stan"]
            if not ok:
                p["od"] = None
                continue
            p["od"] = p["od"] or teraz.isoformat()
            if (teraz - dt_util.parse_datetime(p["od"])).total_seconds() >= p["przez_min"] * 60:
                out.append(p)
                lst.remove(p)
            continue
        k = dt_util.parse_datetime(p["kiedy"])
        if k and teraz >= k:
            out.append(p)
            p["powt"] += 1
            if p["powt"] >= ILE_POWTORZEN:
                lst.remove(p)
            else:
                p["kiedy"] = (teraz + timedelta(minutes=POWTORZ_MIN)).isoformat(timespec="minutes")
    return out


@callback
def async_start(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_straz_unsub"):
        return

    async def _tik(_now=None) -> None:
        lst = _st(hass).get("przypomnienia_czas") or []
        if not lst:
            return
        stany = {p["encja"]: (s.state if (s := hass.states.get(p["encja"])) else "") for p in lst if "encja" in p}
        teraz = dt_util.now()
        do = do_powiedzenia(lst, teraz, stany)
        if not do:
            return
        _zapisz(hass)
        from .rece import _engine  # noqa: PLC0415

        if eng := _engine(hass):
            for p in do:
                if p.get("dzwonek"):
                    from . import nabu  # noqa: PLC0415

                    if await nabu.zadzwon(hass, budzik=p["tekst"]):
                        p["powt"] = ILE_POWTORZEN
                        if p in lst:
                            lst.remove(p)
                            _zapisz(hass)
                        continue
                drugi = p.get("powt", 0) >= ILE_POWTORZEN
                from . import nabu  # noqa: PLC0415

                tekst_p = ("Jeszcze raz: " if drugi else "Hej, przypominam: ") + p["tekst"]
                if await nabu.ogloszenie(hass, tekst_p):  # minutnik/przypomnienie mówi na Nabu, co się skończyło
                    await eng.deliver(tekst_p, tag="przypomnienie", speak=False)
                    continue
                await eng.deliver(("Jeszcze raz: " if drugi else "Hej, przypominam: ") + p["tekst"],
                                  tag="przypomnienie", speak=True)

    hass.data[f"{DOMAIN}_straz_unsub"] = async_track_time_interval(hass, _tik, timedelta(seconds=60))


@callback
def async_stop(hass: HomeAssistant) -> None:
    if u := hass.data.pop(f"{DOMAIN}_straz_unsub", None):
        u()


class Bezpieczenstwo(llm.Tool):
    name = "duch_bezpieczenstwo"
    description = "Przegląd bezpieczeństwa domu: „czy dom jest bezpieczny?”, „czy wszystko pozamykane?”, „czy mogę spać spokojnie?”."
    parameters = vol.Schema({})

    async def async_call(self, hass, tool_input, llm_context):
        uwagi, ok = [], []
        for st in hass.states.async_all("lock"):
            (uwagi if st.state != "locked" else ok).append(f"zamek {st.name}: {st.state}")
        for st in hass.states.async_all("binary_sensor"):
            dc = st.attributes.get("device_class")
            if dc in ("door", "garage_door", "window", "opening") and st.state == "on":
                uwagi.append(f"otwarte: {st.name}")
            elif dc in ("smoke", "gas", "carbon_monoxide", "moisture") and st.state == "on":
                uwagi.insert(0, f"ALARM: {st.name}")
        for st in hass.states.async_all("cover"):
            if (st.attributes.get("device_class") in ("garage", "gate")) and st.state not in ("closed",):
                uwagi.append(f"{st.name}: {st.state}")
        for st in hass.states.async_all("alarm_control_panel"):
            (ok if st.state.startswith("armed") else uwagi).append(f"alarm {st.name}: {st.state}")
        for st in hass.states.async_all("camera"):
            if st.state in ("unavailable", "unknown"):
                uwagi.append(f"kamera nie działa: {st.name}")
        akt = [s.name for s in hass.states.async_all("update") if s.state == "on" and
               ("core" in s.entity_id or "operating_system" in s.entity_id or "supervisor" in s.entity_id)]
        if akt:
            uwagi.append("czeka aktualizacja systemu (łatki bezpieczeństwa): " + ", ".join(akt[:3]))
        return {"do_uwagi": uwagi[:15] or ["wszystko pozamykane, żadnych alarmów"], "w_porzadku": len(ok),
                "jak_mowic": "najpierw najważniejsze, bez wyliczania wszystkiego; zamki i bramę zamkniesz tylko po „tak”"}


NARZEDZIA = (Przypomnij, Bezpieczenstwo)
