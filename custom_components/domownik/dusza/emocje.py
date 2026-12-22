"""Emocje i nastrój Domownika w przestrzeni PAD.

PAD = Przyjemność (P), Pobudzenie (A), Dominacja/pewność siebie (D), każde -1 … 1.

Pomysł (nie kod) z modelu ALMA (Gebhard 2005), użytego m.in. w robocie Nadine:
1. Zdarzenie wywołuje krótką emocję (radość, troska, ulga, duma…).
2. Emocje ciągną nastrój w swoją stronę.
3. Bez nowych zdarzeń nastrój powoli wraca do nastroju bazowego z osobowości.
Nastrój zmienia SPOSÓB mówienia (ton), nigdy decyzji o bezpieczeństwie.

Wartości PAD emocji – według tabeli z pracy o ALMA (Gebhard 2005).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .osobowosc import Osobowosc

EMOCJE: dict[str, tuple[float, float, float]] = {
    "radosc": (0.40, 0.20, 0.10),
    "troska": (-0.40, -0.20, -0.50),     # distress
    "strach": (-0.64, 0.60, -0.43),
    "ulga": (0.20, -0.30, 0.40),
    "duma": (0.40, 0.30, 0.30),
    "wdziecznosc": (0.40, 0.20, -0.30),
    "rozczarowanie": (-0.30, 0.10, -0.40),
    "nadzieja": (0.20, 0.20, -0.10),
    "sympatia": (0.40, 0.16, -0.24),     # liking
    "wyrzut": (-0.30, -0.10, 0.40),      # reproach
}

POL_ZYCIA_H = 0.5        # po 30 min emocja słabnie o połowę


@dataclass
class Emocja:
    nazwa: str
    sila: float
    kiedy: float          # godzina „ciągła” (h od startu)


class Serce:
    """Nastrój PAD z pamięcią ostatnich emocji."""

    def __init__(self, osobowosc: Osobowosc):
        self.os = osobowosc
        self.baza = osobowosc.baza_pad()
        self.p, self.a, self.d = self.baza
        self.ostatnie: list[Emocja] = []
        self._t = 0.0

    def przezyj(self, nazwa: str, sila: float, t: float) -> None:
        """Emocja 0–1; osobowość ją wzmacnia albo tłumi."""
        if nazwa not in EMOCJE:
            return
        self.uplyw(t)
        ep, ea, ed = EMOCJE[nazwa]
        s = max(0.0, min(1.0, sila * self.os.wzmocnienie(ep)))
        k = 0.5 * s                      # jak mocno emocja ciągnie nastrój
        self.p += (ep - self.p) * k
        self.a += (ea - self.a) * k
        self.d += (ed - self.d) * k
        self.ostatnie.append(Emocja(nazwa, s, t))
        del self.ostatnie[:-8]

    def uplyw(self, t: float) -> None:
        """Powrót do nastroju bazowego z czasem (zanik wykładniczy)."""
        dt = t - self._t
        if dt <= 0:
            self._t = max(self._t, t)
            return
        f = math.exp(-math.log(2) * dt / (POL_ZYCIA_H * 4))   # nastrój wolniej niż emocja
        bp, ba, bd = self.baza
        self.p = bp + (self.p - bp) * f
        self.a = ba + (self.a - ba) * f
        self.d = bd + (self.d - bd) * f
        self._t = t

    def emocja_teraz(self, t: float) -> str:
        zywe = [(e.sila * math.exp(-math.log(2) * (t - e.kiedy) / POL_ZYCIA_H), e.nazwa) for e in self.ostatnie]
        zywe = [z for z in zywe if z[0] > 0.15]
        return max(zywe)[1] if zywe else ""

    def nastroj(self) -> str:
        """Nazwa ósemki PAD (Mehrabian)."""
        p, a, d = self.p >= 0, self.a >= 0, self.d >= 0
        return {
            (True, True, True): "rozpromieniony",
            (True, False, True): "zrelaksowany",
            (True, True, False): "zależny, serdeczny",
            (True, False, False): "łagodny",
            (False, True, True): "poirytowany",
            (False, False, True): "znudzony",
            (False, True, False): "zaniepokojony",
            (False, False, False): "przygaszony",
        }[(p, a, d)]

    def ton(self, godz: float) -> str:
        noc = godz >= 22 or godz < 7
        e = self.emocja_teraz(self._t)
        if e in ("strach", "troska"):
            return "z troską, konkretnie, bez żartów"
        if noc:
            return "cicho, spokojnie, krótko"
        if e in ("radosc", "duma", "wdziecznosc"):
            return "ciepło, radośnie, może krótki żart"
        if self.p < -0.15:
            return "poważnie, rzeczowo"
        if self.a < -0.2:
            return "spokojnie, łagodnie"
        return "luźno, z humorem" if self.p > 0.3 and self.a > 0 else "ciepło, naturalnie"

    def stan(self) -> dict:
        return {"P": round(self.p, 2), "A": round(self.a, 2), "D": round(self.d, 2)}

    def wczytaj(self, d: dict | None) -> None:
        if d:
            self.p, self.a, self.d = d.get("P", self.p), d.get("A", self.a), d.get("D", self.d)
