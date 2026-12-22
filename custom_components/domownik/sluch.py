"""👂 Słuch Ducha – sam uczy się, jak domownicy mówią.

Rozpoznawanie mowy przekręca słowa. Gdy Duch zgadnie sens („[ZROZUMIAŁEM: …]”)
albo domownik sam poprawi („nie, chodziło mi o …”), zapisujemy parę
„usłyszane → znaczy”. Przy kolejnej podobnej wypowiedzi podpowiadamy ją
modelowi, więc ten sam błąd nie wraca.
"""

from __future__ import annotations

import difflib
import re

from homeassistant.util import dt as dt_util

_ZROZUMIALEM = re.compile(r"^\s*\[\s*ZROZUMIA[ŁL]EM\s*:\s*([^\]]{2,200})\]\s*", re.I)
_POPRAWKA = re.compile(
    r"^\s*(nie[,!.]?\s*)?(chodzi(?:[lł]o)? mi o|mia[lł]em na my[sś]li|mówi[lł]em|pyta[lł]em o|nie o to,?)\s*[:,-]?\s*(.+)$",
    re.I,
)
_KLUCZ_OST = "domownik_ostatnio_uslyszane"


def _norm(t: str) -> str:
    return re.sub(r"[^\wąćęłńóśźż ]+", "", (t or "").lower()).strip()


def _slownik(hass) -> list[dict]:
    from .rece import _store  # noqa: PLC0415

    return _store(hass).setdefault("slownik_mowy", [])


def zapamietaj(hass, uslyszane: str, znaczy: str) -> None:
    u, z = _norm(uslyszane), (znaczy or "").strip()
    if not u or not z or _norm(z) == u:
        return
    s = _slownik(hass)
    for wpis in s:
        if wpis["u"] == u:
            wpis.update(z=z, ile=wpis.get("ile", 1) + 1, kiedy=dt_util.now().isoformat())
            break
    else:
        s.append({"u": u, "z": z[:200], "ile": 1, "kiedy": dt_util.now().isoformat()})
    del s[:-150]
    try:
        from .rece import _save  # noqa: PLC0415

        _save(hass)
    except Exception:  # noqa: BLE001
        pass


def przypomnij(hass, tekst: str) -> str:
    """Podpowiedź z wcześniejszych pomyłek, gdy usłyszane zdanie jest podobne."""
    t = _norm(tekst)
    if not t:
        return ""
    trafione = []
    for wpis in _slownik(hass):
        r = difflib.SequenceMatcher(None, t, wpis["u"]).ratio()
        if r >= 0.78:
            trafione.append((r, wpis))
    if not trafione:
        return ""
    trafione.sort(key=lambda x: -x[0])
    pary = "; ".join(f"„{w['u']}” znaczyło „{w['z']}”" for _, w in trafione[:3])
    return f"TWÓJ SŁOWNIK MOWY (wcześniej tak to usłyszałeś i tak to rozumiałeś): {pary}. Użyj tego od razu."


def wyciagnij(hass, tekst: str, odpowiedz: str) -> str:
    """Zdejmuje „[ZROZUMIAŁEM: …]” z odpowiedzi i zapamiętuje znaczenie."""
    m = _ZROZUMIALEM.match(odpowiedz or "")
    if not m:
        return odpowiedz
    zapamietaj(hass, tekst, m.group(1))
    return odpowiedz[m.end():].strip() or odpowiedz


def poprawka(hass, tekst: str) -> None:
    """„Nie, chodziło mi o …” – poprzednie usłyszane zdanie znaczyło to, co teraz."""
    m = _POPRAWKA.match(tekst or "")
    poprzednie = hass.data.get(_KLUCZ_OST)
    if m and poprzednie:
        zapamietaj(hass, poprzednie, m.group(3))


def zapisz_ostatnie(hass, tekst: str) -> None:
    hass.data[_KLUCZ_OST] = tekst
