"""🧩 Zestawy – Duch sam znajduje automatyzację domu, która steruje urządzeniem w całości.

Np. telewizor: automatyzacja „Sterowanie-Zestawem” (blueprint) włącza prąd, TV, Formuler i dźwięk po
naciśnięciu przycisku (switch XIAO). Duch nie robi nowych skryptów – szuka włączonej automatyzacji,
która dotyczy urządzenia i ma wyzwalacz „przycisk → on”, i „naciska” ten przycisk.
"""

from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
_PRZYCISKI = ("switch", "input_boolean", "input_button", "button")


def _automatyzacje(hass: HomeAssistant):
    comp = hass.data.get("automation")
    return list(getattr(comp, "entities", []) or [])


def znajdz_przycisk(hass: HomeAssistant, cel: str) -> tuple[str, str] | None:
    """(przycisk, nazwa automatyzacji) dla automatyzacji sterującej `cel` albo None."""
    for ent in _automatyzacje(hass):
        try:
            if not ent.is_on or cel not in (ent.referenced_entities or set()):
                continue
            for t in getattr(ent, "_trigger_config", None) or []:
                if (t.get("trigger") or t.get("platform")) != "state" or str(t.get("to")) != "on":
                    continue
                ids = t.get("entity_id") or []
                for e in [ids] if isinstance(ids, str) else ids:
                    st = hass.states.get(e)
                    if e.split(".")[0] in _PRZYCISKI and st is not None and st.state not in ("unavailable",):
                        return e, ent.name or ent.entity_id
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Zestaw: pomijam %s", getattr(ent, "entity_id", "?"), exc_info=True)
    return None


async def nacisnij(hass: HomeAssistant, przycisk: str, context=None) -> None:
    dom = przycisk.split(".")[0]
    usluga = "press" if dom in ("button", "input_button") else "turn_on"
    await hass.services.async_call(dom, usluga, {"entity_id": przycisk}, blocking=False, context=context)


def _norm(t: str) -> str:
    t = t.lower().strip(" .!?,")
    for a, b in (("telewizję", "telewizor"), ("telewizji", "telewizor"), ("telewizja", "telewizor"), ("tv", "telewizor")):
        if t == a:
            return b
    return t


def urzadzenie(hass: HomeAssistant, nazwa: str) -> str | None:
    """Odtwarzacz (TV, soundbar, głośnik) o tej nazwie lub aliasie – te zwykle mają zestawy."""
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    n = _norm(nazwa)
    reg = er.async_get(hass)
    for st in hass.states.async_all("media_player"):
        wpis = reg.async_get(st.entity_id)
        nazwy = {(st.name or "").lower()}
        if wpis is not None:
            nazwy |= {str(a).lower() for a in (wpis.aliases or set()) if a}
        if n in nazwy and znajdz_przycisk(hass, st.entity_id):
            return st.entity_id
    return None
