"""🌡️ Temperatura w pokoju bez modelu AI – z termostatu albo termometru tego pokoju, w ułamek sekundy."""

from __future__ import annotations

import random
import re
import unicodedata

PYTANIE = re.compile(
    r"(temperatur|ile\s+(jest\s+)?stopni|jak\s+(jest\s+)?(ciep[lł]o|zimno)|ciep[lł]o\s+(jest\s+)?w|zimno\s+(jest\s+)?w)",
    re.I,
)
_NIE = re.compile(r"ustaw|podkr[eę]|zwi[eę]ksz|zmniejsz|podgrz|na dworze|za oknem|zewn|jutro|wczoraj|pogod|i\s+\w+\s+w\b", re.I)


def _bez_ogonkow(t: str) -> str:
    t = t.lower().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn")


def _rdzen(nazwa: str) -> str:
    n = _bez_ogonkow(nazwa).strip()
    return n[: max(4, min(len(n) - 1, 6))] if len(n) > 4 else n


def znajdz_pokoj(hass, tekst: str):
    from homeassistant.helpers import area_registry as ar  # noqa: PLC0415

    t = _bez_ogonkow(tekst)
    trafione = []
    for a in ar.async_get(hass).async_list_areas():
        nazwy = [a.name, *(getattr(a, "aliases", None) or [])]
        for n in nazwy:
            r = _rdzen(n)
            if r and re.search(rf"\b{re.escape(r)}", t):
                trafione.append((len(r), a))
                break
    if len({a.id for _, a in trafione}) != 1:
        return None  # żaden albo kilka pokoi naraz – niech odpowie model
    return trafione[0][1]


def temperatura_pokoju(hass, area_id: str) -> float | None:
    from homeassistant.helpers import device_registry as dr, entity_registry as er  # noqa: PLC0415

    ent = er.async_get(hass)
    dev = dr.async_get(hass)

    def w_pokoju(e) -> bool:
        if e.area_id:
            return e.area_id == area_id
        d = dev.async_get(e.device_id) if e.device_id else None
        return bool(d and d.area_id == area_id)

    klimat, termometry = [], []
    for e in ent.entities.values():
        if e.disabled_by or not w_pokoju(e):
            continue
        st = hass.states.get(e.entity_id)
        if st is None or st.state in ("unavailable", "unknown"):
            continue
        if e.domain == "climate" and st.attributes.get("current_temperature") is not None:
            klimat.append(float(st.attributes["current_temperature"]))
        elif e.domain == "sensor" and st.attributes.get("device_class") == "temperature":
            try:
                termometry.append(float(st.state))
            except ValueError:
                pass
    wart = termometry or klimat
    return sum(wart) / len(wart) if wart else None


def _miejscownik(nazwa: str) -> str:
    n = nazwa.strip()
    k = n.lower()
    for kon, zam in (("nia", "ni"), ("ka", "ce"), ("ja", "ji"), ("ca", "cy"), ("ój", "oju"), ("on", "onie"), ("ek", "ku")):
        if k.endswith(kon):
            return (n[: len(n) - len(kon)] + zam).lower()
    if k == "dzieci":
        return "pokoju dzieci"
    return k


def odpowiedz(hass, tekst: str) -> str | None:
    if not PYTANIE.search(tekst) or _NIE.search(tekst) or len(tekst.split()) > 9:
        return None
    pokoj = znajdz_pokoj(hass, tekst)
    if pokoj is None:
        return None
    w = f"w {_miejscownik(pokoj.name)}"
    t = temperatura_pokoju(hass, pokoj.id)
    if t is None:
        return random.choice([f"Tam nie mam termometru, {w} nic nie mierzy.", f"{w.capitalize()} nie mam czujnika temperatury."])
    from .liczby import po_ludzku  # noqa: PLC0415

    ile = po_ludzku(t)
    st = round(t)
    jedn = "stopnia" if "," in ile else "stopni"
    zdania = [f"{ile} {jedn}.", f"Jest {ile} {jedn}.", f"Teraz {ile} {jedn}."]
    if st >= 24:
        zdania += [f"{ile} {jedn}, ciepło."]
    elif st <= 18:
        zdania += [f"{ile} {jedn}, chłodnawo."]
    out = random.choice(zdania)
    return out[:1].upper() + out[1:]
