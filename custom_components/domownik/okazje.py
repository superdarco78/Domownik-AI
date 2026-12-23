"""Okazje i święta: Duch wie, że jutro Wigilia, i ma świąteczny nastrój (bez sztywnych reguł –
tylko podpowiedź dla modelu i ciepły ton głosu)."""

from __future__ import annotations

from datetime import date, timedelta


def _wielkanoc(rok: int) -> date:
    a, b, c = rok % 19, rok // 100, rok % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    lz = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * lz) // 451
    mies = (h + lz - 7 * m + 114) // 31
    dz = ((h + lz - 7 * m + 114) % 31) + 1
    return date(rok, mies, dz)


def _swieta(rok: int) -> dict[date, tuple[str, str]]:
    w = _wielkanoc(rok)
    return {
        date(rok, 1, 1): ("Nowy Rok", "spokojny, życzliwy, lekko leniwy"),
        date(rok, 2, 14): ("Walentynki", "ciepły, z lekkim mrugnięciem"),
        w - timedelta(days=52): ("Tłusty czwartek", "wesoły – pączki!"),
        w: ("Wielkanoc", "świąteczny, rodzinny"),
        w + timedelta(days=1): ("Lany poniedziałek", "psotny, wesoły"),
        date(rok, 5, 26): ("Dzień Matki", "ciepły, wdzięczny"),
        date(rok, 6, 1): ("Dzień Dziecka", "radosny, zwłaszcza dla dzieci"),
        date(rok, 6, 23): ("Dzień Ojca", "ciepły, z humorem"),
        date(rok, 11, 1): ("Wszystkich Świętych", "spokojny, wyciszony, z szacunkiem"),
        date(rok, 11, 11): ("Święto Niepodległości", "pogodny, odświętny"),
        date(rok, 12, 6): ("Mikołajki", "wesoły, prezentowy"),
        date(rok, 12, 24): ("Wigilia", "świąteczny, ciepły, rodzinny"),
        date(rok, 12, 25): ("Boże Narodzenie", "świąteczny, spokojny, rodzinny"),
        date(rok, 12, 26): ("drugi dzień świąt", "leniwy, świąteczny"),
        date(rok, 12, 31): ("Sylwester", "imprezowy, radosny"),
    }


def okazja(dzis: date) -> tuple[str, str, int] | None:
    """(nazwa, nastrój, za_ile_dni) – dziś (0) albo wkrótce (1–2 dni)."""
    for za in (0, 1, 2):
        d = dzis + timedelta(days=za)
        if s := _swieta(d.year).get(d):
            return s[0], s[1], za
    return None


WLACZONE = {"tak": True}


def linia(dzis: date) -> tuple[str, str | None]:
    """Linijka dla modelu i znacznik głosu na dziś."""
    if not WLACZONE["tak"]:
        return "", None
    o = okazja(dzis)
    if not o:
        return "", None
    nazwa, nastroj, za = o
    if za == 0:
        return (f"DZIŚ: {nazwa}. Twój nastrój: {nastroj}. Możesz o tym wspomnieć raz, naturalnie, "
                "jeśli pasuje – nie w każdym zdaniu."), "[warm]"
    kiedy = "jutro" if za == 1 else "pojutrze"
    return (f"{kiedy.upper()}: {nazwa}. Czujesz już klimat – czasem przypomnij coś praktycznego "
            "(zakupy, przygotowania), ale tylko gdy pasuje do rozmowy."), None
