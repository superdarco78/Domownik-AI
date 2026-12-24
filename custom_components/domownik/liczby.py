"""Liczby jak człowiek: raz dokładnie („20,7”), raz po ludzku („prawie 21”, „ponad 20”, „20 i pół”) – za każdym razem inaczej."""

from __future__ import annotations

import math
import re
import random


TRYB = {"liczby": "mieszane"}  # ustawiane na każdą turę z wyboru „🔢 Liczby”


def po_ludzku(v: float, los: random.Random | None = None) -> str:
    r = los or random
    znak = -1 if v < 0 else 1
    a = abs(v)
    cale = math.floor(a)
    ulamek = a - cale
    pref = "minus " if znak < 0 else ""
    if ulamek < 0.1:
        return f"{pref}{cale}"
    if ulamek > 0.9:
        return f"{pref}{cale + 1}"
    dokladnie = f"{pref}{cale},{round(ulamek * 10)}"
    if TRYB["liczby"] == "dokladnie":
        return dokladnie
    if ulamek >= 0.6:
        luzem = [f"prawie {pref}{cale + 1}", f"koło {pref}{cale + 1}", f"niecałe {pref}{cale + 1}"]
    elif ulamek <= 0.35:
        luzem = [f"ponad {pref}{cale}", f"{pref}{cale} z kawałkiem", f"troszkę ponad {pref}{cale}"]
    else:
        luzem = [f"{pref}{cale} i pół", f"jakieś {pref}{cale} i pół"]
    if TRYB["liczby"] == "po_ludzku":
        return r.choice(luzem)
    return r.choice([dokladnie, dokladnie, *luzem])


def stopnie(ile: str) -> str:
    """Odmiana: „20,7 stopnia”, „20 i pół stopnia”, ale „21 stopni”, „niecałe 21 stopni”."""
    return "stopnia" if ("," in ile or "pół" in ile) else "stopni"


# --- Liczby słownie dla głosu (TTS czytał „3,4 stopnia”, „3 stopni” jak literówki) ---
_JED = ["zero", "jeden", "dwa", "trzy", "cztery", "pięć", "sześć", "siedem", "osiem", "dziewięć", "dziesięć",
        "jedenaście", "dwanaście", "trzynaście", "czternaście", "piętnaście", "szesnaście", "siedemnaście",
        "osiemnaście", "dziewiętnaście"]
_DZI = ["", "", "dwadzieścia", "trzydzieści", "czterdzieści", "pięćdziesiąt", "sześćdziesiąt", "siedemdziesiąt",
        "osiemdziesiąt", "dziewięćdziesiąt"]
_SET = ["", "sto", "dwieście", "trzysta", "czterysta", "pięćset", "sześćset", "siedemset", "osiemset", "dziewięćset"]


def slownie(n: int) -> str:
    """Liczba całkowita słownie (0–9999), np. 21 → „dwadzieścia jeden”."""
    if n < 0:
        return "minus " + slownie(-n)
    if n < 20:
        return _JED[n]
    if n < 100:
        return (_DZI[n // 10] + (" " + _JED[n % 10] if n % 10 else "")).strip()
    if n < 1000:
        return (_SET[n // 100] + (" " + slownie(n % 100) if n % 100 else "")).strip()
    if n < 10000:
        t = n // 1000
        tys = "tysiąc" if t == 1 else f"{_JED[t]} {'tysiące' if t in (2, 3, 4) else 'tysięcy'}"
        return (tys + (" " + slownie(n % 1000) if n % 1000 else "")).strip()
    return str(n)


def _stopnie_po(n: int, ulamek: bool) -> str:
    if ulamek:
        return "stopnia"
    a = abs(n)
    if a == 1:
        return "stopień"
    if a % 10 in (2, 3, 4) and a % 100 not in (12, 13, 14):
        return "stopnie"
    return "stopni"


_STOP = re.compile(r"(?<![\w,.])(-|minus\s)?(\d{1,4})(?:[,.](\d))?\s*(?:°C?|stopni\w*|stopień)", re.I)
_PROC = re.compile(r"(?<![\w,.])(\d{1,4})(?:[,.](\d))?\s*(%|procent\w*)")
_ULAMEK = re.compile(r"(?<![\w,.])(-?\d{1,4})[,.](\d)(?![\d])")


def _liczba(cale: int, ulamek: str | None) -> str:
    s = slownie(cale)
    if ulamek == "5":
        s += " i pół"
    elif ulamek is not None and ulamek != "0":
        s += " przecinek " + _JED[int(ulamek)]
    return s


def dla_glosu(tekst: str) -> str:
    """Zamienia liczby ze stopniami/procentami i ułamki na słowa z poprawną odmianą (tylko dla głosu)."""
    if not tekst or not re.search(r"\d", tekst):
        return tekst

    def st(m: re.Match) -> str:
        minus = bool(m.group(1))
        n = int(m.group(2)) * (-1 if minus else 1)
        ul = m.group(3) if m.group(3) not in (None, "0") else None
        return f"{_liczba(n, ul)} {_stopnie_po(n, ul is not None)}"

    def pr(m: re.Match) -> str:
        ul = m.group(2) if m.group(2) not in (None, "0") else None
        return f"{_liczba(int(m.group(1)), ul)} procent"

    def ulam(m: re.Match) -> str:
        return _liczba(int(m.group(1)), m.group(2))

    try:
        tekst = _STOP.sub(st, tekst)
        tekst = _PROC.sub(pr, tekst)
        tekst = _ULAMEK.sub(ulam, tekst)
    except Exception:  # noqa: BLE001
        pass
    return tekst
