"""Liczby jak człowiek: raz dokładnie („20,7”), raz po ludzku („prawie 21”, „ponad 20”, „20 i pół”) – za każdym razem inaczej."""

from __future__ import annotations

import math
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
