"""Nauka słuchu od razu (24.12): gdy Duch nie dosłyszał („Nie dosłyszałem…”), a domownik zaraz powtórzył
i tym razem się udało, Duch zapamiętuje: przekręcone zdanie → właściwe. Następnym razem rozumie od razu.
Pamięć w .storage (domownik_nauka_sluchu), bez czekania na nocny przegląd."""
from __future__ import annotations

import re
import time

from homeassistant.helpers.storage import Store

_KLUCZ = "domownik_nauka_sluchu"
_dane: dict = {"slownik": {}, "polecenia": {}}
_store: Store | None = None
_ostatnie: dict = {}


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


async def wczytaj(hass) -> None:
    global _store, _dane  # noqa: PLW0603
    if _store is None:
        _store = Store(hass, 1, _KLUCZ)
        _dane = await _store.async_load() or {"slownik": {}}
        _dane.setdefault("polecenia", {})


def popraw(t: str) -> str:
    return _dane["slownik"].get(_norm(t), t)


# Polecenia, które AI wykonało dobrze: po 2 takich samych razach Duch robi je sam, od razu, bez AI.
_USLUGI_OK = {
    "light.turn_on", "light.turn_off", "light.toggle", "switch.turn_on", "switch.turn_off", "switch.toggle",
    "fan.turn_on", "fan.turn_off", "cover.open_cover", "cover.close_cover", "cover.stop_cover",
    "media_player.media_pause", "media_player.media_play", "media_player.turn_on", "media_player.turn_off",
    "script.turn_on", "scene.turn_on", "input_boolean.turn_on", "input_boolean.turn_off",
}
_NIGDY = ("lock.", "alarm_control_panel.", "brama", "garaz", "gate", "garage", "domofon", "furtk",
          "parental", "block_internet", "plugin", "gniazd")
_ZLE = re.compile(r"^\W*(nie to|nie ta|nie ten|nie tę|nie tak|źle|zle|cofnij|odwróć)\b", re.I)
_CZAS = {"turn_on": "Włączam", "turn_off": "Wyłączam", "toggle": "Przełączam", "open_cover": "Otwieram",
         "close_cover": "Zamykam", "stop_cover": "Zatrzymuję", "media_pause": "Pauza na", "media_play": "Puszczam"}


def _do_nauki(uslugi: list[dict] | None) -> list[dict] | None:
    if not uslugi or len(uslugi) > 3:
        return None
    wynik = []
    for w in uslugi:
        u = str(w.get("usluga", ""))
        encje = re.findall(r"[a-z_]+\.[a-z0-9_]+", str(w.get("encja", "")))
        dane = {k for k in (w.get("dane") or {}) if not k.startswith("entity_id")}
        if u not in _USLUGI_OK or not encje or dane or any(n in e for e in encje for n in _NIGDY):
            return None
        wynik.append({"usluga": u, "encje": encje})
    return wynik


def wyuczone(t: str) -> list[dict] | None:
    p = _dane.get("polecenia", {}).get(_norm(t))
    return p["uslugi"] if p and p.get("razy", 0) >= 2 else None


async def wykonaj(hass, uslugi: list[dict], context) -> str:
    nazwy, slowo = [], None
    for w in uslugi:
        dom, _, usl = w["usluga"].partition(".")
        await hass.services.async_call(dom, usl, {"entity_id": w["encje"]}, blocking=True, context=context)
        slowo = slowo or _CZAS.get(usl, "Robię:")
        for e in w["encje"]:
            st = hass.states.get(e)
            nazwy.append(st.name if st else e)
    from .tts import po_ludzku  # noqa: PLC0415

    return f"{slowo} {', '.join(po_ludzku(n).lower() for n in nazwy[:4])}."


def zapisz_wynik(hass, kto: str, tekst: str, droga: str, uslugi: list[dict] | None = None) -> None:
    """Wołane po każdej odpowiedzi. Uczy się z pary: nie dosłyszał → powtórzone w ciągu 60 s i udane.
    Do tego: polecenie, które AI wykonało, zapamiętuje; po 2 takich samych razach robi je samo."""
    teraz = time.monotonic()
    prev = _ostatnie.get(kto)
    _ostatnie[kto] = (tekst, droga, teraz)
    pol = _dane.setdefault("polecenia", {})
    zmiana = False
    if prev and teraz - prev[2] < 60 and prev[1] in ("ai", "wyuczone") and _ZLE.search(tekst or ""):
        # „nie, nie to” zaraz po wykonaniu – zapomnij to polecenie
        zmiana = pol.pop(_norm(prev[0]), None) is not None
    elif droga == "ai" and (nowe := _do_nauki(uslugi)) and len(_norm(tekst).split()) <= 8:
        k = _norm(tekst)
        stare = pol.get(k)
        pol[k] = {"uslugi": nowe, "razy": (stare["razy"] + 1) if stare and stare["uslugi"] == nowe else 1}
        if len(pol) > 300:
            pol.pop(next(iter(pol)))
        zmiana = True
    if zmiana and _store:
        _store.async_delay_save(lambda: _dane, 5)
    if not prev or teraz - prev[2] > 60 or prev[1] not in ("dopytaj",):
        return
    if droga in ("dopytaj", "szum", "stop", "echo", "samo_slowo", "telewizor", "urwane") or not tekst:
        return
    zle = _norm(prev[0])
    if zle and zle != _norm(tekst):
        _dane["slownik"][zle] = tekst
        if len(_dane["slownik"]) > 300:
            _dane["slownik"].pop(next(iter(_dane["slownik"])))
        if _store:
            _store.async_delay_save(lambda: _dane, 5)
