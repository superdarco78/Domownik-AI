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


def zbierz(hass: HomeAssistant) -> list[str]:
    wynik: list[str] = []
    for st in hass.states.async_all(("sensor", "binary_sensor")):
        dc = st.attributes.get("device_class")
        nazwa = st.name or st.entity_id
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


def odpowiedz_na_tak(hass: HomeAssistant, tekst: str) -> str | None:
    st = _stan(hass)
    if not st["czeka"] or not _TAK.search(tekst or ""):
        if st["czeka"] and tekst:
            st["czeka"] = []  # odpowiedział czymś innym – nie czytamy, zapytamy przy następnych nowych
        return None
    lista, st["czeka"] = st["czeka"], []
    st["zgloszone"].update(lista)
    return ". ".join(lista[:8]) + ("." if len(lista) <= 8 else f". I jeszcze {len(lista) - 8} innych w panelu.")
