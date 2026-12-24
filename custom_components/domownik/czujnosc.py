"""Nabu sam oducza się budzenia od telewizora.

Każde puste albo „telewizyjne” obudzenie (Duch nic nie zrobił: mowa z TV, szum, samo słowo
budzenia, pusta wypowiedź) jest liczone. Trzy takie w ciągu godziny = głośnik przestawia się sam
na „Mało czuły”. Po 12 godzinach spokoju wraca do ustawienia domownika. Pomysł z forów HA:
ludzie zmniejszają czułość, gdy gra TV, i odrzucają wypowiedzi, w których jest samo słowo budzenia.
"""
from __future__ import annotations

import time
from collections import deque

from homeassistant.components import persistent_notification

KLUCZ = "domownik_czujnosc"
MALO = "Mało czuły (mniej pomyłek)"
ILE, OKNO_S, SPOKOJ_S = 3, 3600, 12 * 3600


def _stan(hass) -> dict:
    return hass.data.setdefault(KLUCZ, {"zdarzenia": deque(maxlen=20), "poprzednia": None, "kiedy": 0.0})


def _select(hass):
    for s in hass.states.async_all("select"):
        if MALO in (s.attributes.get("options") or []):
            return s
    return None


async def falszywe_budzenie(hass) -> None:
    st = _stan(hass)
    teraz = time.monotonic()
    st["zdarzenia"].append(teraz)
    st["kiedy"] = teraz
    if sum(1 for t in st["zdarzenia"] if teraz - t < OKNO_S) < ILE:
        return
    # Dariusz 24.12: NIE zmieniamy sami czułości – „Mało czuły” sprawiał, że Nabu w ogóle się nie budził.
    return
    sel = _select(hass)
    if sel is None or sel.state == MALO:
        return
    st["poprzednia"] = sel.state
    await hass.services.async_call("select", "select_option", {"entity_id": sel.entity_id, "option": MALO})
    persistent_notification.async_create(
        hass, f"Nabu budził się sam {ILE} razy w ciągu godziny (telewizor, szum). Przestawiłem go na "
        f"„{MALO}”. Wróci do „{st['poprzednia']}” po 12 godzinach spokoju.",
        title="👂 Duch – mniej fałszywych budzeń", notification_id="domownik_czujnosc")


async def sprawdz_spokoj(hass, *_a) -> None:
    """Co godzinę: po 12 h bez fałszywych budzeń przywraca czułość wybraną przez domownika."""
    st = _stan(hass)
    if not st["poprzednia"] or time.monotonic() - st["kiedy"] < SPOKOJ_S:
        return
    sel = _select(hass)
    if sel is not None and sel.state == MALO and st["poprzednia"] in (sel.attributes.get("options") or []):
        await hass.services.async_call("select", "select_option",
                                       {"entity_id": sel.entity_id, "option": st["poprzednia"]})
    st["poprzednia"] = None
