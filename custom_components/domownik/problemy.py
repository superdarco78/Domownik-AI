"""🔔 Problemy domu – Duch sam szuka kłopotów (baterie, naprawy HA, alarmy) i przy najbliższej rozmowie pyta:
„Mam nowe powiadomienia, przeczytać?”. Na „tak” czyta, gdzie jest problem. Każdy problem zgłasza raz.
"""

from __future__ import annotations

import re
import time

from homeassistant.core import HomeAssistant

_KLUCZ = "domownik_problemy"
_TAK = re.compile(r"^\W*(tak|dawaj|czytaj|przeczytaj|poproszę|jasne|pewnie|no|mhm|dobra|okej|ok)\b|przeczytaj", re.I)
PROG_BATERII = 15


def _stan(hass) -> dict:
    return hass.data.setdefault(_KLUCZ, {"zgloszone": set(), "czeka": [], "pytal": 0.0})


_RODZAJ = {"window": "czujnik okna", "door": "czujnik drzwi", "opening": "czujnik otwarcia", "motion": "czujnik ruchu",
           "occupancy": "czujnik obecności", "moisture": "czujnik zalania", "smoke": "czujnik dymu",
           "temperature": "termometr", "humidity": "czujnik wilgotności", "gas": "czujnik gazu"}


def _ludzka_nazwa(hass, st) -> str:
    """„Kontaktron Rezerwa Nowy Okno” → „czujnik okna w kuchni” (rodzaj z urządzenia + pokój)."""
    try:
        from homeassistant.helpers import area_registry as ar, entity_registry as er  # noqa: PLC0415

        reg = er.async_get(hass)
        ent = reg.async_get(st.entity_id)
        if ent and ent.device_id:
            from homeassistant.helpers import device_registry as dr  # noqa: PLC0415

            dev = dr.async_get(hass).async_get(ent.device_id)
            rodzaj = None
            for e in er.async_entries_for_device(reg, ent.device_id):
                s2 = hass.states.get(e.entity_id)
                dc = s2.attributes.get("device_class") if s2 else None
                if dc in _RODZAJ and dc != "battery":
                    rodzaj = _RODZAJ[dc]
                    if e.domain == "binary_sensor":
                        break
            area_id = ent.area_id or (dev.area_id if dev else None)
            pokoj = ar.async_get(hass).async_get_area(area_id).name if area_id else None
            if rodzaj:
                return f"{rodzaj} ({pokoj})" if pokoj else rodzaj
    except Exception:  # noqa: BLE001
        pass
    from .tts import po_ludzku  # noqa: PLC0415

    return po_ludzku(st.name or st.entity_id)


def zbierz(hass: HomeAssistant) -> list[str]:
    wynik: list[str] = []
    for st in hass.states.async_all(("sensor", "binary_sensor")):
        dc = st.attributes.get("device_class")
        if not ((st.domain == "sensor" and dc == "battery") or (st.domain == "binary_sensor" and st.state == "on")):
            continue
        nazwa = _ludzka_nazwa(hass, st)
        if st.domain == "sensor" and dc == "battery":
            try:
                v = float(st.state)
            except (TypeError, ValueError):
                continue
            if v < PROG_BATERII:
                wynik.append(f"{nazwa}: bateria {int(v)} procent")
        elif st.domain == "binary_sensor" and st.state == "on":
            if dc == "battery":
                wynik.append(f"{nazwa}: słaba bateria")
            elif dc in ("smoke", "gas", "moisture", "carbon_monoxide"):
                wynik.append(f"UWAGA, {nazwa} – alarm")
    try:
        from homeassistant.config_entries import ConfigEntryState  # noqa: PLC0415

        zle = (ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY, ConfigEntryState.FAILED_UNLOAD)
        for e in hass.config_entries.async_entries():
            if e.state in zle and not e.disabled_by:
                wynik.append(f"Integracja {e.title} nie działa")
    except Exception:  # noqa: BLE001
        pass
    try:
        from homeassistant.helpers import issue_registry as ir  # noqa: PLC0415

        for (dom, _iid), iss in ir.async_get(hass).issues.items():
            if iss.active and not iss.dismissed_version:
                wynik.append(f"Naprawa w Home Assistancie: {dom} ({(iss.translation_key or _iid).replace('_', ' ')})")
    except Exception:  # noqa: BLE001
        pass
    return wynik


def nowe(hass: HomeAssistant) -> list[str]:
    st = _stan(hass)
    return [p for p in zbierz(hass) if p not in st["zgloszone"]]


def dopisz_pytanie(hass: HomeAssistant, mowa: str) -> str | None:
    """Po odpowiedzi: jeśli są nowe problemy (i nie pytał w ostatnich 20 min), dopisuje pytanie."""
    st = _stan(hass)
    if time.monotonic() - st["pytal"] < 1200:
        return None
    lista = nowe(hass)
    if not lista:
        return None
    st["czeka"], st["pytal"] = lista, time.monotonic()
    pilne = any(p.startswith("UWAGA") for p in lista)
    n = len(lista)
    ile = "jedno nowe powiadomienie" if n == 1 else f"{n} nowe powiadomienia" if n < 5 else f"{n} nowych powiadomień"
    pyt = f" {'Pilne! ' if pilne else ''}Mam {ile} o problemach w domu. Przeczytać?"
    m_ = (mowa or "").rstrip()
    if m_ and m_[-1] not in ".!?…":
        m_ += "."
    return m_ + pyt


def _zepsute(hass) -> list:
    try:
        from homeassistant.config_entries import ConfigEntryState  # noqa: PLC0415

        zle = (ConfigEntryState.SETUP_ERROR, ConfigEntryState.SETUP_RETRY)
        return [e for e in hass.config_entries.async_entries() if e.state in zle and not e.disabled_by]
    except Exception:  # noqa: BLE001
        return []


async def naprawa_na_tak(hass: HomeAssistant, tekst: str) -> str | None:
    """Autonaprawa: po „tak” na „Mam spróbować uruchomić je ponownie?” przeładowuje zepsute integracje."""
    st = _stan(hass)
    ids = st.pop("naprawa", None)
    if not ids or time.monotonic() - st.get("naprawa_kiedy", 0) > 180 or not _TAK.search(tekst or ""):
        return None
    ok, zle = [], []
    for eid in ids:
        e = hass.config_entries.async_get_entry(eid)
        if not e:
            continue
        try:
            await hass.config_entries.async_reload(eid)
        except Exception:  # noqa: BLE001
            pass
        (ok if e.state.name == "LOADED" else zle).append(e.title)
    czesci = []
    if ok:
        czesci.append(f"Działa już: {', '.join(ok)}.")
    if zle:
        czesci.append(f"Dalej nie wstaje: {', '.join(zle)}. Zostawiam to w panelu.")
    return " ".join(czesci) or "Nie było czego naprawiać."


def odpowiedz_na_tak(hass: HomeAssistant, tekst: str) -> str | None:
    st = _stan(hass)
    if not st["czeka"] or not _TAK.search(tekst or ""):
        if st["czeka"] and tekst:
            st["czeka"] = []  # odpowiedział czymś innym – nie czytamy, zapytamy przy następnych nowych
        return None
    lista, st["czeka"] = st["czeka"], []
    st["zgloszone"].update(lista)
    mowa = ". ".join(lista[:8]) + ("." if len(lista) <= 8 else f". I jeszcze {len(lista) - 8} innych w panelu.")
    if zep := _zepsute(hass):
        st["naprawa"], st["naprawa_kiedy"] = [e.entry_id for e in zep], time.monotonic()
        mowa += " Mam spróbować uruchomić " + ("ją" if len(zep) == 1 else "je") + " ponownie?"
    return mowa
