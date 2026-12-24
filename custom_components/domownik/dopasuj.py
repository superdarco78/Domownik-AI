"""Poprawka słuchu przed AI: słowa z rozpoznawania mowy dopasowane do nazw z domu.

„zapal światło w kóchni” / „zgaś lampę w salomie” → najbliższe znane słowo (pokoje, aliasy, nazwy
wystawionych urządzeń). Używane tylko jako DRUGA próba szybkiej ścieżki – gdy oryginał nie przeszedł,
więc poprawny tekst nigdy nie jest psuty. Pomysł podpatrzony (hass-closest-intent), kod własny.
"""

from __future__ import annotations

import difflib
import re
import time

from homeassistant.helpers import area_registry as ar, entity_registry as er

_CACHE: dict = {}
_SLOWO = re.compile(r"[a-ząćęłńóśźż]{4,}", re.I)
# odmiany pokoi, które STT często przekręca (forma podstawowa → częste formy)
_KONCOWKI = ("i", "u", "ie", "ach", "em", "a", "y")


def slownik(hass) -> set[str]:
    teraz = time.monotonic()
    if (c := _CACHE.get("s")) and teraz - c[0] < 600:
        return c[1]
    slowa: set[str] = set()
    for a in ar.async_get(hass).async_list_areas():
        for n in (a.name, *(a.aliases or ())):
            if isinstance(n, str):
                slowa.update(w.lower() for w in _SLOWO.findall(n))
    reg = er.async_get(hass)
    for ent in reg.entities.values():
        if ent.disabled_by or ent.hidden_by:
            continue
        opt = (ent.options or {}).get("conversation", {})
        if not opt.get("should_expose"):
            continue
        for n in (ent.name, ent.original_name, *(ent.aliases or ())):
            if isinstance(n, str) and n:  # HA 2026.12: alias bywa obiektem (nazwa encji), nie tekstem
                slowa.update(w.lower() for w in _SLOWO.findall(n))
    # proste odmiany: kuchnia → kuchni, salon → salonie
    for w in list(slowa):
        rdzen = w[:-1] if w[-1] in "aeyio" else w
        slowa.update(rdzen + k for k in _KONCOWKI)
    _CACHE["s"] = (teraz, slowa)
    return slowa


def popraw(tekst: str, slowa: set[str], prog: float = 0.75) -> str:
    """Podmienia tylko słowa, których nie ma w słowniku, a są bardzo podobne do znanego."""
    if not slowa:
        return tekst
    lista = list(slowa)

    def _z(m: re.Match) -> str:
        w = m.group(0)
        if w.lower() in slowa:
            return w
        bliskie = difflib.get_close_matches(w.lower(), lista, n=1, cutoff=prog)
        return bliskie[0] if bliskie else w

    return _SLOWO.sub(_z, tekst)
