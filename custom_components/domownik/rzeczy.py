"""Pamięć rzeczy („kluczyki są w szufladzie”) i przypomnienia na zdarzenie, nie na godzinę
(„przypomnij mi, jak wyjdę”, „…jak Kuba wróci”)."""

from __future__ import annotations

import unicodedata

import voluptuous as vol
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from .const import DOMAIN


def _n(t: str) -> str:
    t = unicodedata.normalize("NFKD", (t or "").lower())
    return "".join(c for c in t if not unicodedata.combining(c)).replace("ł", "l").strip()


def _st(hass):
    from .rece import _store  # noqa: PLC0415

    return _store(hass)


def _zapisz(hass):
    from .rece import _save  # noqa: PLC0415

    _save(hass)


def _rdzen(slowo: str) -> str:
    s = _n(slowo)
    return s[:5] if len(s) > 5 else s


def znajdz_rzecz(rzeczy: list[dict], co: str) -> list[dict]:
    klucze = [_rdzen(w) for w in co.split() if len(w) > 2]
    return [r for r in rzeczy if any(k and k in _n(r["co"]) for k in klucze)]


class Rzeczy(llm.Tool):
    name = "duch_rzeczy"
    description = (
        "Pamięć rzeczy w domu. Gdy ktoś mówi, gdzie coś położył/schował („kluczyki są w szufladzie”), "
        "zapisz (co, gdzie). Gdy pyta „gdzie jest/są…”, szukaj (co). Bez 'gdzie' = szukanie."
    )
    parameters = vol.Schema({vol.Required("co"): str, vol.Optional("gdzie"): str})

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        co, gdzie = str(a.get("co", ""))[:80], str(a.get("gdzie") or "")[:120]
        rzeczy = _st(hass).setdefault("rzeczy", [])
        if gdzie:
            for r in znajdz_rzecz(rzeczy, co):
                rzeczy.remove(r)
            rzeczy.append({"co": co, "gdzie": gdzie, "kiedy": dt_util.now().isoformat(timespec="minutes")})
            del rzeczy[:-100]
            _zapisz(hass)
            return {"zapamietane": f"{co}: {gdzie}"}
        traf = znajdz_rzecz(rzeczy, co)
        if not traf:
            return {"nie_wiem": "nikt mi nie mówił, gdzie to jest – powiedz po ludzku, że nie wiesz"}
        return {"gdzie": [{"co": r["co"], "gdzie": r["gdzie"], "od_kiedy": r["kiedy"]} for r in traf[-3:]]}


class PrzypomnijPrzy(llm.Tool):
    name = "duch_przypomnij_przy"
    description = (
        "Przypomnienie na ZDARZENIE, nie na godzinę: 'wyjscie' (ktoś wychodzi z domu – przypomni na telefon) "
        "albo 'powrot' (ktoś wraca – powie w domu). osoba = imię albo 'ja' (kto mówi)."
    )
    parameters = vol.Schema({
        vol.Required("zdarzenie"): vol.In(["wyjscie", "powrot"]),
        vol.Required("tekst"): str,
        vol.Optional("osoba", default="ja"): str,
    })

    async def async_call(self, hass, tool_input, llm_context):
        a = tool_input.tool_args
        osoba = osoba_encja(hass, str(a.get("osoba") or "ja"), getattr(llm_context.context, "user_id", None))
        p = _st(hass).setdefault("przypomnienia_zdarzen", [])
        p.append({"zdarzenie": a["zdarzenie"], "tekst": str(a["tekst"])[:200], "osoba": osoba,
                  "kiedy": dt_util.now().isoformat(timespec="minutes")})
        del p[:-30]
        _zapisz(hass)
        kto = hass.states.get(osoba).name if osoba and hass.states.get(osoba) else "ktoś"
        return {"ustawione": f"{'gdy wyjdzie' if a['zdarzenie'] == 'wyjscie' else 'gdy wróci'}: {kto}"}


def osoba_encja(hass, osoba: str, user_id: str | None) -> str | None:
    osoby = hass.states.async_all("person")
    if _n(osoba) in ("ja", "mnie", "mi", "") and user_id:
        for s in osoby:
            if s.attributes.get("user_id") == user_id:
                return s.entity_id
    r = _rdzen(osoba)
    for s in osoby:
        if r and (r in _n(s.name) or r in _n(s.entity_id)):
            return s.entity_id
    return None


def pasujace(przyp: list[dict], encja: str, stary: str, nowy: str) -> list[dict]:
    if stary == nowy or "unavailable" in (stary, nowy) or "unknown" in (stary, nowy):
        return []
    zd = "wyjscie" if stary == "home" else "powrot" if nowy == "home" else None
    if not zd:
        return []
    return [p for p in przyp if p["zdarzenie"] == zd and p.get("osoba") in (encja, None)]


@callback
def async_sluchaj(hass: HomeAssistant) -> None:
    if hass.data.get(f"{DOMAIN}_rzeczy_unsub"):
        return

    @callback
    def _zmiana(event) -> None:
        eid = event.data.get("entity_id", "")
        if not eid.startswith("person."):
            return
        o, n = event.data.get("old_state"), event.data.get("new_state")
        if not o or not n:
            return
        p = _st(hass).get("przypomnienia_zdarzen") or []
        traf = pasujace(p, eid, o.state, n.state)
        if not traf:
            return
        for t in traf:
            p.remove(t)
        _zapisz(hass)
        from .rece import _engine  # noqa: PLC0415

        eng = _engine(hass)
        if eng is None:
            return
        tekst = "Przypominam: " + "; ".join(t["tekst"] for t in traf)
        hass.async_create_task(eng.deliver(tekst, tag=f"przyp_{eid.split('.')[1]}",
                                           speak=traf[0]["zdarzenie"] == "powrot"))

    hass.data[f"{DOMAIN}_rzeczy_unsub"] = hass.bus.async_listen(EVENT_STATE_CHANGED, _zmiana)


NARZEDZIA = (Rzeczy, PrzypomnijPrzy)
