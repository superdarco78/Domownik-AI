"""Noc Ducha: w nocy nic nie mówi i nikogo nie budzi. Sam przegląda dziennik poleceń,
uczy się z powtórzeń („nie zrozumiał – powiedziałem inaczej – zadziałało”) i zostawia
krótki raport w panelu na rano."""

from __future__ import annotations

import difflib
from datetime import timedelta
from statistics import median

from homeassistant.util import dt as dt_util

NOTIF_ID = "domownik_noc"
OKNO_POWTORKI_S = 90
_ZLE = ("niezrozumiane", "echo", "blad", "czeka_na_reszte")


def cicho_teraz(hass, quiet_hours: bool) -> bool:
    """Noc albo ktoś śpi – tylko panel, bez głosu i bez dzwonka w telefonie."""
    if quiet_hours:
        return True
    try:
        from . import sytuacja  # noqa: PLC0415

        return sytuacja.ktos_spi(hass)
    except Exception:  # noqa: BLE001
        return False


def _czas(w):
    try:
        return dt_util.parse_datetime(w.get("kiedy", ""))
    except Exception:  # noqa: BLE001
        return None


def przeglad(wpisy: list[dict], teraz=None) -> dict:
    """Czysta analiza dziennika z ostatniej doby (bez HA) – łatwa do testów."""
    teraz = teraz or dt_util.now()
    od = teraz - timedelta(hours=24)
    dzis = [w for w in wpisy if (t := _czas(w)) and t >= od]
    oceny: dict[str, int] = {}
    for w in dzis:
        oceny[w.get("ocena", "?")] = oceny.get(w.get("ocena", "?"), 0) + 1
    # nauka z powtórzeń: źle → (≤90 s, ten sam Duch) → dobrze, inne słowa
    pary = []
    for a, b in zip(dzis, dzis[1:]):
        ta, tb = _czas(a), _czas(b)
        if a.get("ocena") not in _ZLE or b.get("ocena") not in ("ok", "za_wolno"):
            continue
        if a.get("duch") != b.get("duch") or (tb - ta).total_seconds() > OKNO_POWTORKI_S:
            continue
        ua, ub = (a.get("powiedzial") or "").lower().strip(), (b.get("powiedzial") or "").lower().strip()
        if not ua or not ub or ua == ub:
            continue
        if difflib.SequenceMatcher(None, ua, ub).ratio() >= 0.4:
            pary.append((ua, ub))
    # co było wolne i powtarza się – kandydaci na szybką drogę
    wolne: dict[str, list[float]] = {}
    for w in dzis:
        if w.get("ocena") == "za_wolno":
            k = (w.get("powiedzial") or "").lower().strip()
            wolne.setdefault(k, []).append(float(w.get("czas_s") or 0))
    czasy = [float(w.get("czas_s") or 0) for w in dzis if w.get("czas_s") is not None]
    return {
        "ile": len(dzis),
        "oceny": oceny,
        "mediana_s": round(median(czasy), 1) if czasy else None,
        "nauczone": pary,
        "wolne": sorted(((k, max(v)) for k, v in wolne.items() if k), key=lambda x: -x[1])[:3],
    }


def tekst_raportu(p: dict) -> str:
    if not p["ile"]:
        return "Wczoraj nikt ze mną nie gadał, więc w nocy tylko sprzątałem pamięć."
    ok = p["oceny"].get("ok", 0)
    linie = [f"Wczoraj {p['ile']} rozmów, {ok} poszło gładko"
             + (f", zwykle odpowiadałem w {str(p['mediana_s']).replace('.', ',')} s." if p["mediana_s"] else ".")]
    zle = sum(p["oceny"].get(k, 0) for k in _ZLE)
    if zle:
        linie.append(f"{zle} razy coś mi nie wyszło – przejrzałem każde.")
    for ua, ub in p["nauczone"][:3]:
        linie.append(f"Nauczyłem się: kiedy słyszę „{ua}”, chodzi o „{ub}”.")
    for k, s in p["wolne"]:
        linie.append(f"„{k}” szło za wolno ({str(round(s, 1)).replace('.', ',')} s) – pilnuję tego.")
    return "\n".join(f"• {x}" for x in linie)


async def nocna_samonaprawa(hass) -> dict:
    from . import sluch  # noqa: PLC0415
    from .rece import _save, _store  # noqa: PLC0415

    st = _store(hass)
    p = przeglad(list(st.get("dziennik_polecen") or []))
    for ua, ub in p["nauczone"]:
        sluch.zapamietaj(hass, ua, ub)
    tekst = tekst_raportu(p)
    st["noc_raport"] = {"kiedy": dt_util.now().isoformat(timespec="seconds"), "tekst": tekst,
                        "nauczone": len(p["nauczone"])}
    _save(hass)
    await hass.services.async_call(
        "persistent_notification", "create",
        {"title": "🌙 Duch – co zrobiłem w nocy", "message": tekst, "notification_id": NOTIF_ID},
    )
    return p


def na_powitanie(hass) -> str:
    """Raz, rano: krótka wzmianka o nocnej pracy do powitania (potem kasuje)."""
    try:
        from .rece import _store  # noqa: PLC0415

        r = _store(hass).pop("noc_raport", None)
    except Exception:  # noqa: BLE001
        return ""
    if not r or not r.get("nauczone"):
        return ""
    return f"w nocy nauczyłem się {r['nauczone']} nowych rzeczy z wczorajszych pomyłek (szczegóły w panelu)"
