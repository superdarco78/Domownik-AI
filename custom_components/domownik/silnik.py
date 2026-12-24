"""Silnik Ducha 0.15: indeks domu po brzmieniu (B), najbliższe udane polecenie (J), cofnij (39),
podpowiadające błędy (AK) i bezpiecznik czasu mózgu (A/AJ). Własny kod, pomysły z przeglądu świata."""

from __future__ import annotations

import difflib
import re
import time

from .const import DOMAIN

_DOMENY = ("light", "switch", "cover", "media_player", "climate", "fan", "humidifier", "vacuum", "scene", "script")
_NIGDY = ("lock.", "alarm_control_panel.", "brama", "garaz", "gate", "garage", "domofon", "furtk",
          "parental", "block_internet", "plugin", "gniazd", "router", "gt_ax")
_PL = str.maketrans("ąćęłńóśźż", "acelnuszz")
_POLECENIE = re.compile(r"^\W*(?:zapal|zga[sś]|w[lł][aą]cz|wy[lł][aą]cz|ustaw|podg[lł]o[sś]nij|[sś]cisz|otw[oó]rz|"
                        r"zamknij|odsło[nń]|zas[lł]o[nń]|pu[sś][cć]|zatrzymaj)\w*\s+(?:mi\s+|to\s+)?", re.I)


def brzmienie(t: str) -> str:
    """Klucz brzmienia: bez ogonków i z uproszczeniem par, które słuch myli (rz/ż, ch/h, ó/u, w/f na końcu)."""
    t = (t or "").lower().translate(_PL)
    for a, b in (("rz", "z"), ("ch", "h"), ("sz", "s"), ("cz", "c"), ("dz", "c"), ("ii", "i"), ("y", "i")):
        t = t.replace(a, b)
    t = re.sub(r"w\b", "f", t)
    return re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\s+", " ", t)).strip()


def _miejscownik(n: str) -> list[str]:
    """„w kuchni”, „w salonie”, „w łazience” – słuch słyszy pokój w tej formie."""
    n = n.strip()
    f = [n]
    if n.endswith("ka"):
        f.append(n[:-2] + "ce")
    elif n.endswith("ia"):
        f.append(n[:-1])
    elif n.endswith("a"):
        f.append(n[:-1] + "ie")
    elif n.endswith("ój"):
        f.append(n[:-2] + "oju")
    elif n[-1:].isalpha():
        f.append(n + "ie")
    return f


def _indeks(hass) -> list[tuple[str, str, str]]:
    """(klucz brzmienia, nazwa do pokazania, entity_id) – odświeżany co 10 min."""
    pam = hass.data.get(f"{DOMAIN}_indeks_brzmien")
    if pam and time.monotonic() - pam[0] < 600:
        return pam[1]
    from homeassistant.helpers import area_registry as ar, entity_registry as er  # noqa: PLC0415

    try:
        from homeassistant.components.homeassistant.exposed_entities import async_should_expose  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        async_should_expose = None
    reg, areas = er.async_get(hass), ar.async_get(hass)
    wynik = []
    for st in hass.states.async_all(_DOMENY):
        e = st.entity_id
        if any(n in e for n in _NIGDY):
            continue
        try:
            if async_should_expose and not async_should_expose(hass, "conversation", e):
                continue
        except Exception:  # noqa: BLE001
            pass
        nazwy = [st.name or ""]
        pokoj = ""
        if (w := reg.async_get(e)) is not None:
            nazwy += [str(a) for a in (w.aliases or set()) if a]
            if w.area_id and (a := areas.async_get_area(w.area_id)):
                pokoj = a.name
        for n in dict.fromkeys(x for x in nazwy if x):
            wynik.append((brzmienie(n), n, e))
            if pokoj and pokoj.lower() not in n.lower():
                wynik.append((brzmienie(f"{n} {pokoj}"), f"{n} ({pokoj})", e))
    for a in areas.async_list_areas():
        for forma in _miejscownik(a.name):
            wynik.append((brzmienie(forma), f"pokój {a.name}", f"obszar:{a.id}"))
    hass.data[f"{DOMAIN}_indeks_brzmien"] = (time.monotonic(), wynik)
    return wynik


def podobne_urzadzenia(hass, tekst: str, ile: int = 3) -> list[tuple[str, str, float]]:
    """Najbliżej brzmiące urządzenia dla przekręconej nazwy („w kierunku” ≈ „w kuchni”)."""
    reszta = _POLECENIE.sub("", tekst or "")
    reszta = re.sub(r"^\W*(?:w|we|na|przy|u)\s+", "", reszta, flags=re.I)
    k = brzmienie(reszta)
    if len(k) < 3:
        return []
    najlepsze: dict[str, tuple[str, str, float]] = {}
    for klucz, nazwa, e in _indeks(hass):
        r = difflib.SequenceMatcher(None, k, klucz).ratio()
        # krótka nazwa w dłuższym zdaniu – porównaj też z kawałkiem tej samej długości
        if len(klucz) < len(k):
            r = max(r, max((difflib.SequenceMatcher(None, k[i:i + len(klucz)], klucz).ratio()
                            for i in range(0, len(k) - len(klucz) + 1, 2)), default=0) - 0.05)
        # słowo do słowa („kierunku” ≈ „kuchni”): średnia najlepszych dopasowań dłuższych słów
        sl = [w for w in k.split() if len(w) >= 4]
        kl = klucz.split()
        if sl and kl:
            r = max(r, sum(max(difflib.SequenceMatcher(None, w, x).ratio() for x in kl) for w in sl) / len(sl) - 0.05)
        if r >= 0.5 and (e not in najlepsze or r > najlepsze[e][2]):
            najlepsze[e] = (nazwa, e, r)
    return sorted(najlepsze.values(), key=lambda x: -x[2])[:ile]


def podpowiedz_brzmienia(hass, tekst: str) -> str:
    p = podobne_urzadzenia(hass, tekst)
    if not p:
        return ""
    return ("NAJBLIŻEJ BRZMIĄCE URZĄDZENIA (z indeksu domu, od najbardziej podobnego): "
            + "; ".join(f"{n} = {e}" for n, e, _ in p) + ". Jeśli pierwsze wyraźnie pasuje, użyj go.")


# ── Cofnij moje zmiany (39) ─────────────────────────────────────────────
COFNIJ = re.compile(r"^\W*(?:duch\w*\W+)?(?:cofnij|odwr[oó][cć]|przywr[oó][cć])(?:\s+(?:to|tamto|ostatnie|"
                    r"co zrobi[lł]e[sś]|zmian\w*|jak by[lł]o|wszystko))*\W*$", re.I)
_ODWROTNE = {"turn_on": "turn_off", "turn_off": "turn_on", "open_cover": "close_cover", "close_cover": "open_cover",
             "media_play": "media_pause", "media_pause": "media_play", "toggle": "toggle"}
_ZAPAS_S = 600


def zapamietaj_akcje(hass, uslugi: list[dict] | None) -> None:
    """Po turze, w której Duch coś zrobił: zapamiętaj odwracalne usługi (bez zamków, bramy, internetu, gniazdek)."""
    do = []
    for w in uslugi or []:
        dom, _, usl = str(w.get("usluga", "")).partition(".")
        encje = re.findall(r"[a-z_]+\.[a-z0-9_]+", str(w.get("encja", "")))
        if usl in _ODWROTNE and encje and not any(n in x for x in encje for n in _NIGDY):
            do.append((dom, _ODWROTNE[usl], encje))
    if do:
        hass.data[f"{DOMAIN}_do_cofniecia"] = (time.monotonic(), do)


async def cofnij(hass, context) -> str:
    z = hass.data.get(f"{DOMAIN}_do_cofniecia")
    if not z or time.monotonic() - z[0] > _ZAPAS_S:
        return "Nie mam nic świeżego do cofnięcia."
    hass.data.pop(f"{DOMAIN}_do_cofniecia", None)
    nazwy = []
    for dom, usl, encje in z[1]:
        await hass.services.async_call(dom, usl, {"entity_id": encje}, blocking=True, context=context)
        for e in encje:
            st = hass.states.get(e)
            nazwy.append(st.name if st else e)
    from .tts import po_ludzku  # noqa: PLC0415

    return "Cofnięte: " + ", ".join(po_ludzku(n).lower() for n in nazwy[:4]) + "."


# ── Bezpiecznik czasu mózgu (A + AJ) ──────────────────────────────────────
BUDZET_S = 25.0
ZA_DLUGO = "Długo mi to schodzi, chyba coś się zacięło po drodze. Powiedz jeszcze raz, proszę."


# ── Rozbijacz zdań złożonych (C) ─────────────────────────────────────────
_I = re.compile(r"\s*(?:,\s*)?\b(?:i|oraz|a potem|potem)\s+", re.I)


def rozbij(tekst: str) -> list[str]:
    """„Zgaś w kuchni i zapal w salonie” → dwa proste polecenia; „zgaś w kuchni i w salonie” → czasownik przechodzi dalej.
    Zwraca [] gdy to nie są same polecenia (wtedy całość idzie do mózgu)."""
    czesci = [c.strip(" ,.") for c in _I.split(tekst or "") if c.strip(" ,.")]
    if not 2 <= len(czesci) <= 3:
        return []
    m = _POLECENIE.match(czesci[0])
    if not m:
        return []
    czasownik = m.group(0).strip()
    wynik = [czesci[0]]
    for c in czesci[1:]:
        if _POLECENIE.match(c):
            czasownik = _POLECENIE.match(c).group(0).strip()
            wynik.append(c)
        elif len(c.split()) <= 4 and re.match(r"(?:w|we|na|przy|u|te[zż]|tak[zż]e|jeszcze)\b", c, re.I):
            wynik.append(f"{czasownik} {c}")
        else:
            return []
    return wynik
