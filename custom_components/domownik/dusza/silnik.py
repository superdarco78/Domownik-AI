"""Silnik „Dusza”: nastrój, pamięć, cele, ocena zdarzeń, decyzja, nauka.

Własne pomysły projektu:
- Budżet uwagi: Domownik ma ograniczoną „cierpliwość” domowników na dzień.
  Każda wypowiedź ją zużywa; drobiazgi czekają i łączą się w jedną wiadomość.
- Ocena zdarzenia według celów domu (komfort, bezpieczeństwo, oszczędność,
  spokój), a nie według listy reguł „jeśli X to powiedz Y”.
- Nastrój silnika (energia, humor) zmienia sposób mówienia, nie decyzje
  o bezpieczeństwie.
- Pewność: robi sam tylko to, co ma zaufanie i jest odwracalne; resztę
  proponuje. Zaufanie rośnie, gdy domownicy mówią „tak”, spada przy „nie”.
- Nawyk wykryty w historii jest najpierw sprawdzany wstecz (czy by się
  sprawdził), dopiero potem proponowany.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from .emocje import Serce
from .nagroda import Nagroda
from .osobowosc import dla

CELE = {"bezpieczenstwo": 1.0, "komfort": 0.6, "oszczednosc": 0.4, "spokoj": 0.5}

# Jaką emocję budzi zdarzenie w Domowniku (nazwa, siła 0–1).
EMOCJA_ZDARZENIA = {
    "deszcz": ("troska", 0.5),
    "okno_zimno": ("troska", 0.3),
    "pusty_dom": ("troska", 0.2),
    "zimno": ("troska", 0.3),
    "drzwi_dzwonek": ("nadzieja", 0.4),
    "pralka_koniec": ("radosc", 0.3),
    "powrot": ("radosc", 0.6),
    "prad_anomalia": ("strach", 0.4),
    "alarm_czujnik": ("strach", 0.9),
    "garaz_otwarty": ("troska", 0.5),
    "wilgoc": ("troska", 0.3),
    "smog": ("troska", 0.3),
    "bateria": ("troska", 0.1),
    "poranek": ("radosc", 0.4),
}
NIEODWRACALNE = {"zamek", "brama", "alarm", "drzwi"}


@dataclass
class Zdarzenie:
    godz: float                      # np. 17.5 = 17:30
    rodzaj: str                      # np. "deszcz", "powrot", "reczna_akcja"
    dane: dict = field(default_factory=dict)


@dataclass
class Zamiar:
    """To, co silnik postanowił. Model AI zamienia to w zdanie."""
    godz: float
    tryb: str                        # milcz | zrob | zrob_i_powiedz | zapytaj | zaproponuj | odpowiedz
    pilnosc: float
    tresc: list[str]                 # fakty do przekazania
    akcje: list[str]
    ton: str                         # z nastroju
    powod: str                       # dlaczego taka decyzja (do podglądu)


@dataclass
class Fakt:
    tekst: str
    waga: float
    kiedy: float
    slowa: set[str]


class Pamiec:
    def __init__(self):
        self.fakty: list[Fakt] = []

    @staticmethod
    def _rdzen(t: str) -> set[str]:
        return {w[:5] for w in "".join(c if c.isalnum() else " " for c in t.lower()).split() if len(w) > 3}

    def zapisz(self, tekst: str, waga: float, kiedy: float):
        self.fakty.append(Fakt(tekst, waga, kiedy, self._rdzen(tekst)))

    def przypomnij(self, o_czym: str, teraz: float, ile: int = 3) -> list[str]:
        q = self._rdzen(o_czym)
        def ocena(f: Fakt):
            trafnosc = len(q & f.slowa) / (len(q) or 1)
            swiezosc = math.exp(-(teraz - f.kiedy) / 72)   # godziny
            return 0.5 * trafnosc + 0.3 * f.waga + 0.2 * swiezosc
        lista = sorted(self.fakty, key=ocena, reverse=True)
        return [f.tekst for f in lista[:ile] if q & f.slowa]


@dataclass
class Nastroj:
    energia: float = 0.7     # 0 zmęczony … 1 rześki
    humor: float = 0.6       # 0 poważny … 1 rozbawiony

    def po(self, wplyw: float):
        self.humor = min(1, max(0, self.humor + wplyw))

    def ton(self, godz: float) -> str:
        e = self.energia * (0.6 if godz >= 22 or godz < 7 else 1)
        if self.humor < 0.35:
            return "poważnie, rzeczowo"
        if e < 0.5:
            return "cicho, spokojnie, krótko"
        return "luźno, z humorem" if self.humor > 0.65 else "ciepło, naturalnie"


class Dusza:
    def __init__(self, cisza=(22.5, 7.0), budzet_dnia: float | None = None, persona: str = "kumpel", zegar=None):
        self.pamiec = Pamiec()
        self.osobowosc = dla(persona)
        self.serce = Serce(self.osobowosc)
        self.nastroj = self.serce          # zgodność: .ton(godz)
        self.nagroda = Nagroda()
        self.zegar = zegar or (lambda: time.time() / 3600)
        if budzet_dnia is None:
            budzet_dnia = self.osobowosc.gadatliwosc()
        self.budzet_dnia = budzet_dnia
        self.zaufanie: dict[str, float] = {"swiatlo": 0.8, "ogrzewanie": 0.7, "roleta": 0.5, "tv": 0.6}
        self.budzet = budzet_dnia
        self.cisza = cisza
        self.czeka: list[str] = []          # drobiazgi do zebrania
        self.reczne: list[tuple[int, float, str]] = []   # (dzień, godz, co)
        self.dziennik: list[Zamiar] = []

    # ---------- ocena ----------
    @staticmethod
    def ocen(z: Zdarzenie) -> tuple[float, dict]:
        """Ile zdarzenie zagraża celom domu (0–1) i którym."""
        d, w = z.dane, {}
        if z.rodzaj == "deszcz" and d.get("otwarte_okna"):
            w = {"komfort": 0.6, "bezpieczenstwo": 0.5}
        elif z.rodzaj == "okno_zimno":
            w = {"oszczednosc": 0.6, "komfort": 0.4}
        elif z.rodzaj == "pusty_dom" and d.get("swiatla"):
            w = {"oszczednosc": 0.6}
        elif z.rodzaj == "zimno":
            w = {"komfort": min(1, (d["cel"] - d["temp"]) / 2.5)}
        elif z.rodzaj == "drzwi_dzwonek":
            w = {"bezpieczenstwo": 0.7}
        elif z.rodzaj == "pralka_koniec":
            w = {"spokoj": 0.25}
        elif z.rodzaj == "powrot":
            w = {"spokoj": 0.75}
        elif z.rodzaj == "prad_anomalia":
            w = {"oszczednosc": 0.4, "bezpieczenstwo": 0.3}
        elif z.rodzaj == "alarm_czujnik":
            w = {"bezpieczenstwo": 1.0}
        elif z.rodzaj == "garaz_otwarty":
            w = {"bezpieczenstwo": 0.55}
        elif z.rodzaj == "wilgoc":
            w = {"komfort": 0.35, "oszczednosc": 0.2}
        elif z.rodzaj == "smog":
            w = {"komfort": 0.5}
        elif z.rodzaj == "bateria":
            w = {"spokoj": 0.2}
        elif z.rodzaj == "poranek":
            w = {"spokoj": 0.8}
        pil = max((CELE[k] * v for k, v in w.items()), default=0)
        return pil, w

    def nowy_dzien(self, budzet: float | None = None):
        self.budzet = budzet if budzet is not None else self.budzet_dnia

    def stan(self) -> dict:
        return {"zaufanie": self.zaufanie, "pad": self.serce.stan(), "nagroda": self.nagroda.stan()}

    def wczytaj(self, d: dict | None):
        if d:
            self.zaufanie.update(d.get("zaufanie", {}))
            self.serce.wczytaj(d.get("pad"))
            self.nagroda.wczytaj(d.get("nagroda"))

    # ---------- emocje i reakcje ludzi ----------
    def poczuj(self, nazwa: str, sila: float) -> None:
        self.serce.przezyj(nazwa, sila, self.zegar())

    def opis_nastroju(self) -> str:
        t = self.zegar()
        self.serce.uplyw(t)
        e = self.serce.emocja_teraz(t)
        txt = f"jesteś {self.serce.nastroj()}"
        if e:
            txt += f", przed chwilą czułeś: {e}"
        return txt

    def reakcja(self, rodzaj: str, sposob: str, reakcja: str) -> None:
        """Ludzie zareagowali (tak / nie / dzieki / nie_zawracaj / zignorowane)."""
        self.nagroda.ucz(rodzaj, sposob, reakcja)
        if reakcja in ("tak", "dzieki"):
            self.poczuj("duma" if reakcja == "tak" else "wdziecznosc", 0.5)
        elif reakcja in ("nie", "nie_zawracaj"):
            self.poczuj("rozczarowanie", 0.4)

    def _w_ciszy(self, g):
        a, b = self.cisza
        return g >= a or g < b

    # ---------- decyzja ----------
    def przezyj(self, z: Zdarzenie, ktos_w_domu=True, ktos_zajety=False) -> Zamiar:
        if z.rodzaj == "reczna_akcja":
            self.reczne.append((z.dane["dzien"], z.godz, z.dane["co"]))
            return self._zapisz(Zamiar(z.godz, "milcz", 0, [], [], "", "uczę się: zapisuję ręczną akcję"))
        if z.rodzaj == "rozmowa":
            return self._rozmowa(z)

        pil, cele = self.ocen(z)
        if z.rodzaj in EMOCJA_ZDARZENIA:
            self.poczuj(*EMOCJA_ZDARZENIA[z.rodzaj])
        ton = self.nastroj.ton(z.godz)
        fakty = [f"{k}: {v}" for k, v in z.dane.items()]
        wspomnienia = self.pamiec.przypomnij(z.rodzaj + " " + " ".join(map(str, z.dane.values())), z.godz)
        akcja = z.dane.get("mozna")          # co silnik umie zrobić sam
        rodzaj_akcji = akcja.split(":")[0] if akcja else None

        if pil < 0.3 and akcja and rodzaj_akcji not in NIEODWRACALNE and self.zaufanie.get(rodzaj_akcji, 0) >= 0.7:
            self.czeka.append("sam zrobiłem: " + akcja.split(":", 1)[1])
            return self._zapisz(Zamiar(z.godz, "zrob", pil, fakty, [akcja], ton, "drobiazg, ale umiem i mam zaufanie – robię po cichu, powiem przy okazji"))
        if "bezpieczenstwo" not in cele and self.nagroda.nie_lubia(z.rodzaj, "mow"):
            self.czeka.append(" ".join(fakty))
            return self._zapisz(Zamiar(z.godz, "milcz", pil, fakty, [], ton, "nauczyłem się, że o tym wolą nie słyszeć od razu – zbieram"))
        if pil < 0.3:                         # drobiazg: nie zawracaj głowy, zbierz
            self.czeka.append(" ".join(fakty))
            return self._zapisz(Zamiar(z.godz, "milcz", pil, fakty, [], ton, "drobiazg – odłożony do zebranej wiadomości"))
        if self._w_ciszy(z.godz) and pil < 0.6:
            self.czeka.append(" ".join(fakty))
            return self._zapisz(Zamiar(z.godz, "milcz", pil, fakty, [], ton, "godziny ciszy, sprawa nie jest pilna"))
        if rodzaj_akcji in NIEODWRACALNE:
            return self._mow(Zamiar(z.godz, "zapytaj", pil, fakty + wspomnienia, [], ton, "nieodwracalne – zawsze pytam"))
        if akcja and self.zaufanie.get(rodzaj_akcji, 0) >= 0.7:
            tryb = "zrob_i_powiedz" if pil >= 0.45 and ktos_w_domu else "zrob"
            zam = Zamiar(z.godz, tryb, pil, fakty + wspomnienia, [akcja], ton,
                         f"mam zaufanie {self.zaufanie[rodzaj_akcji]:.1f} do „{rodzaj_akcji}”, akcja odwracalna")
            return self._mow(zam) if tryb != "zrob" else self._zapisz(zam)
        tryb = "zaproponuj" if akcja else "zapytaj"
        if not ktos_w_domu:
            tryb = "powiadom_telefon"
        zam = Zamiar(z.godz, tryb, pil, fakty + wspomnienia, [akcja] if akcja else [], ton,
                     "za małe zaufanie, żeby zrobić samemu" if akcja else "nie mam czym tego załatwić")
        if ktos_zajety and "bezpieczenstwo" not in cele and pil < 0.55:
            self.czeka.append(" ".join(fakty))
            zam.tryb, zam.powod = "milcz", "domownik zajęty (film/rozmowa), poczeka"
            return self._zapisz(zam)
        return self._mow(zam)

    def _mow(self, zam: Zamiar) -> Zamiar:
        koszt = 1.0 - 0.5 * zam.pilnosc
        if self.budzet - koszt < 0 and zam.pilnosc < 0.6:
            zam.tryb, zam.powod = "milcz", "wyczerpany budżet uwagi na dziś"
            return self._zapisz(zam)
        self.budzet -= koszt
        if self.czeka and zam.tryb != "milcz":
            zam.tresc.append("przy okazji: " + "; ".join(self.czeka))
            self.czeka.clear()
        return self._zapisz(zam)

    def _zapisz(self, zam: Zamiar) -> Zamiar:
        self.dziennik.append(zam)
        return zam

    def _rozmowa(self, z: Zdarzenie) -> Zamiar:
        tekst = z.dane["tekst"]
        if z.dane.get("zapamietaj"):
            self.pamiec.zapisz(z.dane["zapamietaj"], 0.8, z.godz)
        if z.dane.get("odpowiedz_na_propozycje") is not None:
            co, tak = z.dane["odpowiedz_na_propozycje"]
            self.zaufanie[co] = min(1, max(0, self.zaufanie.get(co, 0.5) + (0.2 if tak else -0.25)))
            self.poczuj("duma" if tak else "rozczarowanie", 0.4)
        if z.dane.get("zart"):
            self.poczuj("radosc", 0.4)
        wsp = self.pamiec.przypomnij(tekst, z.godz)
        zam = Zamiar(z.godz, "odpowiedz", 0.5, [f"domownik mówi: {tekst}"] + wsp,
                     z.dane.get("akcje", []), self.nastroj.ton(z.godz), "odpowiedź w rozmowie")
        if self.czeka:
            zam.tresc.append("przy okazji: " + "; ".join(self.czeka))
            self.czeka.clear()
        return self._zapisz(zam)

    # ---------- nauka ----------
    def nawyki(self, min_dni=5, okno=0.34) -> list[dict]:
        """Szuka powtarzalnych ręcznych akcji i sprawdza je wstecz."""
        wynik = []
        for co in {c for _, _, c in self.reczne}:
            godz = sorted(g for _, g, c in self.reczne if c == co)
            dni = {d for d, _, c in self.reczne if c == co}
            if len(dni) < min_dni:
                continue
            srodek = sorted(godz)[len(godz) // 2]
            trafione = sum(1 for g in godz if abs(g - srodek) <= okno)
            skutecznosc = trafione / len(godz)
            if skutecznosc >= 0.7:
                wynik.append({"co": co, "godz": round(srodek * 4) / 4, "dni": len(dni),
                              "test_wstecz": f"{trafione}/{len(godz)} razy by trafił"})
        return wynik

    def zaproponuj_nawyki(self, godz: float) -> list[Zamiar]:
        """Wieczorem: zaproponuj nawyki, które przeszły test wsteczny."""
        out = []
        for n in self.nawyki():
            if abs(n["godz"] - godz) <= 0.5:
                h = int(n["godz"]); m = round((n["godz"] - h) * 60)
                out.append(self._mow(Zamiar(godz, "zaproponuj", 0.45,
                    [f"nawyk: {n['co']} ok. {h}:{m:02d}", f"widziałem to {n['dni']} dni", f"test wstecz: {n['test_wstecz']}"],
                    [f"automatyzacja: {n['co']} codziennie {h}:{m:02d}"], self.nastroj.ton(godz),
                    "nawyk wykryty i sprawdzony wstecz – proponuję, nie włączam sam")))
        return out
