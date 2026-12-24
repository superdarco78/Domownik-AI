"""Nauka słuchu od razu (24.12): gdy Duch nie dosłyszał („Nie dosłyszałem…”), a domownik zaraz powtórzył
i tym razem się udało, Duch zapamiętuje: przekręcone zdanie → właściwe. Następnym razem rozumie od razu.
Pamięć w .storage (domownik_nauka_sluchu), bez czekania na nocny przegląd."""
from __future__ import annotations

import re
import time

from homeassistant.helpers.storage import Store

_KLUCZ = "domownik_nauka_sluchu"
_dane: dict = {"slownik": {}}
_store: Store | None = None
_ostatnie: dict = {}


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


async def wczytaj(hass) -> None:
    global _store, _dane  # noqa: PLW0603
    if _store is None:
        _store = Store(hass, 1, _KLUCZ)
        _dane = await _store.async_load() or {"slownik": {}}


def popraw(t: str) -> str:
    return _dane["slownik"].get(_norm(t), t)


def zapisz_wynik(hass, kto: str, tekst: str, droga: str) -> None:
    """Wołane po każdej odpowiedzi. Uczy się z pary: nie dosłyszał → powtórzone w ciągu 60 s i udane."""
    teraz = time.monotonic()
    prev = _ostatnie.get(kto)
    _ostatnie[kto] = (tekst, droga, teraz)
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
