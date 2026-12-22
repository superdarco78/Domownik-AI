"""Symulowany dzień: silnik Dusza podejmuje decyzje na prawdziwych zdarzeniach."""
import json, random, sys
sys.path.insert(0, "../custom_components/domownik")
from dusza import Dusza, Zdarzenie

random.seed(7)
d = Dusza()
# 14 dni historii: ręczne opuszczanie rolet w sypialni ok. 22:30 (z rozrzutem)
for dzien in range(14):
    if dzien in (3, 9):
        continue                                  # dwa dni wyjazdu
    d.przezyj(Zdarzenie(22.5 + random.uniform(-0.2, 0.2), "reczna_akcja", {"dzien": dzien, "co": "roleta sypialnia w dół"}))
d.pamiec.zapisz("Darek lubi wieczorem w salonie 21 stopni", 0.7, -48)
d.pamiec.zapisz("Kuba w piątki ma piłkę do 20", 0.6, -100)

dzien = [
 (7.25, Zdarzenie(7.25, "pralka_koniec", {"urzadzenie": "zmywarka", "stan": "skończyła"}), {}),
 (14.0, Zdarzenie(14.0, "pusty_dom", {"swiatla": "kuchnia, łazienka", "mozna": "swiatlo:zgaś kuchnia, łazienka"}), {"ktos_w_domu": False}),
 (16.5, Zdarzenie(16.5, "prad_anomalia", {"urzadzenie": "lodówka", "pobor": "o 30% więcej niż zwykle od nocy"}), {"ktos_w_domu": False}),
 (17.4, Zdarzenie(17.4, "powrot", {"kto": "Darek", "salon_temp": 19.0}), {}),
 (17.41, Zdarzenie(17.41, "zimno", {"pokoj": "salon", "temp": 19.0, "cel": 21.0, "mozna": "ogrzewanie:salon 21"}), {}),
 (17.5, Zdarzenie(17.5, "rozmowa", {"tekst": "ale dzień… zimno tu jak w psiarni", "akcje": []}), {}),
 (18.1, Zdarzenie(18.1, "pralka_koniec", {"urzadzenie": "pralka", "stan": "skończyła"}), {"ktos_zajety": True}),
 (18.2, Zdarzenie(18.2, "rozmowa", {"tekst": "zapamiętaj, że w czwartki Ola wraca po dziewiątej", "zapamietaj": "W czwartki Ola wraca po 21"}), {}),
 (19.3, Zdarzenie(19.3, "deszcz", {"otwarte_okna": "łazienka (uchylone)", "mozna": "roleta:łazienka w dół"}), {"ktos_zajety": True}),
 (19.35, Zdarzenie(19.35, "rozmowa", {"tekst": "dobra, opuść, potem domknę", "odpowiedz_na_propozycje": ("roleta", True), "akcje": ["roleta: łazienka w dół"]}), {}),
 (20.9, Zdarzenie(20.9, "drzwi_dzwonek", {"kamera": "kurier z paczką", "mozna": "drzwi:otwórz"}), {}),
 (21.6, Zdarzenie(21.6, "rozmowa", {"tekst": "haha, dobry jesteś, nawet rozśmieszyłeś Olę", "zart": True}), {}),
 (23.1, Zdarzenie(23.1, "powrot", {"kto": "Kuba", "skad": "od kolegi"}), {}),
]
for _, z, kw in dzien:
    if z.godz > 22.3 and not getattr(d, '_np', 0):
        d._np = 1; d.zaproponuj_nawyki(22.3)
    d.przezyj(z, **kw)
nawyki = d.nawyki()
out = {"decyzje": [z.__dict__ for z in d.dziennik if z.godz >= 0 and not z.powod.startswith("uczę")],
       "nawyki": nawyki, "zaufanie_na_koniec": d.zaufanie, "budzet_uwagi_zostal": round(d.budzet, 2)}
json.dump(out, open("dzien_wynik.json", "w"), ensure_ascii=False, indent=1)
for z in out["decyzje"]:
    h = int(z["godz"]); m = round((z["godz"] - h) * 60)
    print(f'{h:02d}:{m:02d} {z["tryb"]:15} pil={z["pilnosc"]:.2f} ton={z["ton"]!r} | {z["powod"]}')
    print("        treść:", z["tresc"], "akcje:", z["akcje"])
print("NAWYKI:", nawyki); print("ZAUFANIE:", d.zaufanie, "BUDŻET:", out["budzet_uwagi_zostal"])
