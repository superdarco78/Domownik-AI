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


# ---- samodzielna nauka: co zadziałało dla danej nazwy, Duch pamięta na następny raz ----
_STORE = "domownik_zestawy"


async def _pamiec(hass: HomeAssistant) -> dict:
    from homeassistant.helpers.storage import Store  # noqa: PLC0415

    if (p := hass.data.get(_STORE)) is None:
        store = Store(hass, 1, _STORE)
        p = {"store": store, "dane": (await store.async_load()) or {}}
        hass.data[_STORE] = p
    return p


async def _zapamietaj(hass: HomeAssistant, nazwa: str, sposob: dict) -> None:
    p = await _pamiec(hass)
    p["dane"][_norm(nazwa)] = sposob
    await p["store"].async_save(p["dane"])


def _cel_po_nazwie(hass: HomeAssistant, nazwa: str) -> str | None:
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    import difflib  # noqa: PLC0415

    n, reg = _norm(nazwa), er.async_get(hass)
    wszystkie: dict[str, str] = {}
    for st in hass.states.async_all("media_player"):
        wpis = reg.async_get(st.entity_id)
        nazwy = {(st.name or "").lower()} | {str(a).lower() for a in ((wpis.aliases if wpis else None) or set()) if a}
        if n in nazwy:
            return st.entity_id
        wszystkie.update({x: st.entity_id for x in nazwy if x})
    # 24.12: słuch przekręca nazwy – domyśl się po podobieństwie (np. „telewize”, „telewizornie”)
    if (blisko := difflib.get_close_matches(n, list(wszystkie), n=1, cutoff=0.78)):
        return wszystkie[blisko[0]]
    return None


def _zasilanie(hass: HomeAssistant, nazwa: str) -> str | None:
    """Gniazdko/przekaźnik urządzenia: switch z aliasem „zasilanie …”/„gniazdko …” pasującym do nazwy."""
    from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

    rdzen, reg = _norm(nazwa)[:6], er.async_get(hass)
    for st in hass.states.async_all("switch"):
        wpis = reg.async_get(st.entity_id)
        for a in [st.name or ""] + [str(x) for x in ((wpis.aliases if wpis else None) or set()) if x]:
            a = a.lower()
            if ("zasilan" in a or "gniazd" in a) and rdzen in a:
                return st.entity_id
    return None


async def wykonaj(hass: HomeAssistant, nazwa: str, wyl: bool, context=None) -> str | None:
    """„Włącz/wyłącz <nazwa>” gdy zwykłe włączenie nie wystarcza. Zwraca zdanie albo None (nie moja sprawa)."""
    import asyncio  # noqa: PLC0415

    pam = (await _pamiec(hass))["dane"].get(_norm(nazwa))
    cel = (pam or {}).get("cel") or _cel_po_nazwie(hass, nazwa)
    if not cel:
        return None
    st = hass.states.get(cel)
    dziala = bool(st and st.state not in ("off", "unavailable", "unknown", "standby"))
    if wyl and not dziala:
        return "Już jest wyłączone."
    if not wyl and dziala:
        return "Już działa."
    # 1) automatyzacja-zestaw (przycisk jak pilot) – z pamięci albo szukam
    przycisk = (pam or {}).get("przycisk")
    if not przycisk and (znal := znajdz_przycisk(hass, cel)):
        przycisk = znal[0]
    if przycisk and hass.states.get(przycisk):
        await nacisnij(hass, przycisk, context)
        await _zapamietaj(hass, nazwa, {"cel": cel, "przycisk": przycisk})
        return "Wyłączam cały zestaw." if wyl else "Włączam cały zestaw, chwilka."
    # 2) szukam dłużej: zasilanie (gniazdko) + włączenie urządzenia, sprawdzam czy wstało
    if wyl:
        return None
    plug = (pam or {}).get("zasilanie") or _zasilanie(hass, nazwa)
    if not plug:
        return None
    if hass.states.get(plug) and hass.states.get(plug).state != "on":
        await hass.services.async_call("switch", "turn_on", {"entity_id": plug}, blocking=True, context=context)
    for _ in range(25):
        s = hass.states.get(cel)
        if s and s.state not in ("unavailable", "unknown"):
            break
        await asyncio.sleep(1)
    await hass.services.async_call("media_player", "turn_on", {"entity_id": cel}, blocking=False, context=context)
    await _zapamietaj(hass, nazwa, {"cel": cel, "zasilanie": plug})
    return "Włączam, najpierw dałem prąd."
