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


import random
import re

_ZAPAMIETAJ = re.compile(
    r"^(?:duch\W+)?(?:zapami[eę]taj|pami[eę]taj)\W*(?:sobie\W*)?(?:że\s+)?(?P<co>.{2,60}?)\s+"
    r"(?:jest|s[aą]|le[zż]y|le[zż][aą]|wisi|wisz[aą]|zostawi[lł]em\s+w|po[lł]o[zż]y[lł]em\s+w)\s+(?P<gdzie>.{2,80}?)[.!?]?$",
    re.I)
_GDZIE = re.compile(r"^(?:duch\W+)?gdzie\s+(?:jest|s[aą]|le[zż]y|le[zż][aą]|po[lł]o[zż]y[lł]em|zostawi[lł]em)\s+(?:moje?\s+|moja\s+)?(?P<co>.{2,50}?)\??$", re.I)


def szybko(hass, tekst: str) -> str | None:
    """Bez AI: „zapamiętaj, że X są w Y” i „gdzie są X” (tylko gdy coś o X wiemy)."""
    t = (tekst or "").strip()
    rzeczy = _st(hass).setdefault("rzeczy", [])
    if m := _ZAPAMIETAJ.match(t):
        co, gdzie = m["co"].strip(" ,"), m["gdzie"].strip(" ,")
        for r in znajdz_rzecz(rzeczy, co):
            rzeczy.remove(r)
        rzeczy.append({"co": co, "gdzie": gdzie, "kiedy": dt_util.now().isoformat(timespec="minutes")})
        del rzeczy[:-100]
        _zapisz(hass)
        return random.choice(["Jasne, zapamiętane.", "Dobra, będę pamiętał.", f"Okej, {gdzie} – zapisane.",
                              "Mam to."])
    if m := _GDZIE.match(t):
        traf = znajdz_rzecz(rzeczy, m["co"])
        if traf:
            r = traf[-1]
            return random.choice([f"{r['co'][:1].upper()}{r['co'][1:]}: {r['gdzie']}.",
                                  f"Mówiłeś, że {r['gdzie']}.", f"Ostatnio {r['gdzie']}."])
    return None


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
        kto = hass.states.get(osoba).name if osoba and hass.states.get(osoba) else None
        kiedy = "przy wyjściu z domu" if a["zdarzenie"] == "wyjscie" else "przy powrocie do domu"
        return {"ustawione": f"{kiedy}{' – ' + kto if kto else ''}. Potwierdź krótko, bez tłumaczenia, jak to działa."}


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
        if eng is None or eng.options.get("przypomnienia_zdarzen", True) is False:
            return
        tekst = "Przypominam: " + "; ".join(t["tekst"] for t in traf)
        hass.async_create_task(eng.deliver(tekst, tag=f"przyp_{eid.split('.')[1]}",
                                           speak=traf[0]["zdarzenie"] == "powrot"))

    hass.data[f"{DOMAIN}_rzeczy_unsub"] = hass.bus.async_listen(EVENT_STATE_CHANGED, _zmiana)


class Pamiec(llm.Tool):
    name = "duch_pamiec"
    description = (
        "Twoja pamięć o domownikach. 'pokaz' – gdy ktoś pyta „co o mnie wiesz/pamiętasz”; "
        "'zapomnij' z frazą – „zapomnij, że…” (chowa, nie kasuje); 'przywroc' z frazą – „przypomnij sobie, że…”."
    )
    parameters = vol.Schema({vol.Required("co"): vol.In(["pokaz", "zapomnij", "przywroc"]), vol.Optional("fraza"): str})

    async def async_call(self, hass, tool_input, llm_context):
        from .rece import _engine  # noqa: PLC0415

        eng = _engine(hass)
        if eng is None:
            return {"blad": "pamięć niedostępna"}
        a = tool_input.tool_args
        mem = eng.memory
        if a["co"] == "zapomnij":
            return {"schowane": mem.forget(a.get("fraza", ""))}
        if a["co"] == "przywroc":
            return {"przywrocone": mem.restore(a.get("fraza", ""))}
        uid = getattr(llm_context.context, "user_id", None)
        kto = next((s.name for s in hass.states.async_all("person") if uid and s.attributes.get("user_id") == uid), None)
        fakty = [f for f in mem.data.get("facts", []) if kto is None or f["who"] in (kto, "dom")]
        fakty.sort(key=lambda f: (-f.get("imp", 3), f.get("at", "")))
        return {"pamietam": [f"({f['who']}) {f['text']}" for f in fakty[:15]] or ["jeszcze nic ważnego"],
                "jak_mowic": "Powiedz 2–4 najciekawsze rzeczy po ludzku i dodaj, że można kazać coś zapomnieć."}


class Spokoj(llm.Tool):
    name = "duch_spokoj"
    description = (
        "„Daj mi spokój / nie gadaj dziś / cisza” – przestajesz sam z siebie zagadywać (alarmy dalej działają). "
        "godzin = na ile (domyślnie do końca dnia). wylacz=true, gdy ktoś mówi „możesz znowu gadać”."
    )
    parameters = vol.Schema({vol.Optional("godzin"): vol.Coerce(float), vol.Optional("wylacz", default=False): bool})

    async def async_call(self, hass, tool_input, llm_context):
        from datetime import timedelta  # noqa: PLC0415

        a = tool_input.tool_args
        st = _st(hass)
        if a.get("wylacz"):
            st.pop("spokoj_do", None)
            _zapisz(hass)
            return {"ok": "znowu możesz sam zagadywać"}
        teraz = dt_util.now()
        do = teraz + timedelta(hours=a["godzin"]) if a.get("godzin") else teraz.replace(hour=23, minute=59)
        st["spokoj_do"] = do.isoformat(timespec="minutes")
        _zapisz(hass)
        return {"cisza_do": do.strftime("%H:%M"), "jak_mowic": "potwierdź jednym krótkim słowem, bez obrażania się"}


def spokoj_teraz(hass) -> bool:
    do = _st(hass).get("spokoj_do")
    return bool(do and dt_util.now().isoformat() < do)


NARZEDZIA = (Rzeczy, PrzypomnijPrzy, Pamiec, Spokoj)
