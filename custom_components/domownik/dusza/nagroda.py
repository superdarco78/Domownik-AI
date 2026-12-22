"""Uczenie przez wzmocnienie: Domownik uczy się, co domownikom pasuje.

Pomysł (nie kod) z pracy o generowaniu charakteru robota (arXiv 2503.15518)
i z robotów-towarzyszy: każda reakcja ludzi to „nagroda” albo „kara”.

Dla każdej pary (rodzaj zdarzenia, sposób reakcji) silnik trzyma wartość Q.
Q = Q + alfa * (nagroda - Q). Ujemne Q = „tego nie lubią”, więc następnym
razem silnik wybierze cichszy sposób (np. zbierze to do wiadomości zbiorczej).
Bezpieczeństwa to nie dotyczy: pożar czy zalanie zawsze mówi.
"""
from __future__ import annotations

NAGRODY = {
    "tak": 1.0,
    "dzieki": 0.6,
    "zignorowane": -0.15,
    "nie": -0.8,
    "nie_zawracaj": -1.0,
}
ALFA = 0.25


class Nagroda:
    def __init__(self):
        self.q: dict[str, float] = {}
        self.licznik: dict[str, int] = {}

    @staticmethod
    def _k(rodzaj: str, sposob: str) -> str:
        return f"{rodzaj}|{sposob}"

    def wartosc(self, rodzaj: str, sposob: str) -> float:
        return self.q.get(self._k(rodzaj, sposob), 0.0)

    def ucz(self, rodzaj: str, sposob: str, reakcja: str) -> float:
        k = self._k(rodzaj, sposob)
        r = NAGRODY.get(reakcja, 0.0)
        q = self.q.get(k, 0.0)
        self.q[k] = round(q + ALFA * (r - q), 3)
        self.licznik[k] = self.licznik.get(k, 0) + 1
        return self.q[k]

    def nie_lubia(self, rodzaj: str, sposob: str) -> bool:
        return self.wartosc(rodzaj, sposob) <= -0.35

    def stan(self) -> dict:
        return {"q": self.q, "n": self.licznik}

    def wczytaj(self, d: dict | None) -> None:
        if d:
            self.q.update(d.get("q", {}))
            self.licznik.update(d.get("n", {}))
