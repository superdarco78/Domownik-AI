"""Próbki „Okej Duchu” (i podobnych słów jako negatywy) z polskich głosów Piper.

Użycie: python generuj_pl.py <katalog_glosow> <wyjscie_poz> <wyjscie_neg> <ile_poz> <ile_neg> <slowo>
Każda próbka: inna prędkość, intonacja, barwa (przesunięcie wysokości = dziecko/kobieta/mężczyzna).
"""
import random
import sys
import wave
from pathlib import Path

import numpy as np
from piper import PiperVoice, SynthesisConfig
from scipy.signal import resample_poly

SLOWA = {
    "okej_duchu": [
        "okej duchu",
        "okej, duchu",
        "okej duchu.",
        "okej duchu!",
        "okej duchu?",
        "okej... duchu",
        "okéj duchu",
        "okej dúchu",
        "o kej duchu"
    ],
    "okej_echo": [
        "okej echo",
        "okej, echo",
        "okej echo.",
        "okej echo!",
        "okej echo?",
        "okej... echo",
        "okéj echo",
        "okej écho",
        "o kej echo"
    ],
    "hej_duchu": [
        "hej duchu",
        "hej, duchu",
        "hej duchu.",
        "hej duchu!",
        "hej duchu?",
        "hej... duchu",
        "hejj duchu"
    ],
    "halo_duchu": [
        "halo duchu",
        "halo, duchu",
        "halo duchu.",
        "halo duchu!",
        "halo duchu?",
        "halo... duchu",
        "haloo duchu"
    ],
    "halo_echo": [
        "halo echo",
        "halo, echo",
        "halo echo.",
        "halo echo!",
        "halo echo?",
        "halo... echo",
        "haloo echo"
    ],
    "hej_echo": [
        "hej echo",
        "hej, echo",
        "hej echo.",
        "hej echo!",
        "hej echo?",
        "hej... echo",
        "hejj echo"
    ],
    "sluchaj_duchu": [
        "słuchaj duchu",
        "słuchaj, duchu",
        "słuchaj duchu.",
        "słuchaj duchu!",
        "słuchaj duchu?",
        "słuchaj... duchu",
        "słuchajj duchu"
    ],
    "okej_duchu_en": [
        "okay doohoo",
        "okay, doo hoo",
        "okey dookhoo",
        "okay doo-hoo"
    ],
    "okej_echo_en": [
        "okay echo",
        "okay, echo",
        "okey ekho",
        "okay ecko"
    ],
    "halo_duchu_en": [
        "hallo doohoo",
        "hallo, doohoo",
        "hallo doohoo-o"
    ],
    "halo_echo_en": [
        "hallo echo",
        "hallo, echo",
        "hallo echo-o"
    ],
    "hej_echo_en": [
        "hey echo",
        "hey, echo",
        "hey echo-o"
    ],
    "sluchaj_duchu_en": [
        "swoohai doohoo",
        "swoohai, doohoo",
        "swoohai doohoo-o"
    ],
    "hej_duchu_en": [
        "hey doohoo",
        "hey, doohoo",
        "hey doohoo-o"
    ],
    "okej_domku": [
        "okej domku",
        "okej, domku",
        "okej domku.",
        "okej domku!",
        "okej domku?",
        "okej... domku",
        "okejj domku"
    ],
    "okej_domku_en": [
        "okay domkoo",
        "okay, domkoo",
        "okay domkoo-o"
    ],
    "okej_duszku": [
        "okej duszku",
        "okej, duszku",
        "okej duszku.",
        "okej duszku!",
        "okej duszku?",
        "okej... duszku",
        "okejj duszku"
    ],
    "okej_duszku_en": [
        "okay dooshkoo",
        "okay, dooshkoo",
        "okay dooshkoo-o"
    ],
    "hej_domku": [
        "hej domku",
        "hej, domku",
        "hej domku.",
        "hej domku!",
        "hej domku?",
        "hej... domku",
        "hejj domku"
    ],
    "hej_domku_en": [
        "hey domkoo",
        "hey, domkoo",
        "hey domkoo-o"
    ],
    "hej_duszku": [
        "hej duszku",
        "hej, duszku",
        "hej duszku.",
        "hej duszku!",
        "hej duszku?",
        "hej... duszku",
        "hejj duszku"
    ],
    "hej_duszku_en": [
        "hey dooshkoo",
        "hey, dooshkoo",
        "hey dooshkoo-o"
    ],
    "halo_domku": [
        "halo domku",
        "halo, domku",
        "halo domku.",
        "halo domku!",
        "halo domku?",
        "halo... domku",
        "haloo domku"
    ],
    "halo_domku_en": [
        "hallo domkoo",
        "hallo, domkoo",
        "hallo domkoo-o"
    ],
    "halo_duszku": [
        "halo duszku",
        "halo, duszku",
        "halo duszku.",
        "halo duszku!",
        "halo duszku?",
        "halo... duszku",
        "haloo duszku"
    ],
    "halo_duszku_en": [
        "hallo dooshkoo",
        "hallo, dooshkoo",
        "hallo dooshkoo-o"
    ],
    "sluchaj_echo": [
        "słuchaj echo",
        "słuchaj, echo",
        "słuchaj echo.",
        "słuchaj echo!",
        "słuchaj echo?",
        "słuchaj... echo",
        "słuchajj echo"
    ],
    "sluchaj_echo_en": [
        "swoohai echo",
        "swoohai, echo",
        "swoohai echo-o"
    ],
    "sluchaj_domku": [
        "słuchaj domku",
        "słuchaj, domku",
        "słuchaj domku.",
        "słuchaj domku!",
        "słuchaj domku?",
        "słuchaj... domku",
        "słuchajj domku"
    ],
    "sluchaj_domku_en": [
        "swoohai domkoo",
        "swoohai, domkoo",
        "swoohai domkoo-o"
    ],
    "sluchaj_duszku": [
        "słuchaj duszku",
        "słuchaj, duszku",
        "słuchaj duszku.",
        "słuchaj duszku!",
        "słuchaj duszku?",
        "słuchaj... duszku",
        "słuchajj duszku"
    ],
    "sluchaj_duszku_en": [
        "swoohai dooshkoo",
        "swoohai, dooshkoo",
        "swoohai dooshkoo-o"
    ]
}
PODOBNE = {
    "okej_duchu": [
        "okej ducha",
        "okej dusza",
        "okej buchu",
        "hej duchu",
        "okej echo"
    ],
    "halo_duchu": [
        "halo ducha",
        "halo dusza",
        "halo buchu",
        "halo, słychać",
        "halo, mamo",
        "halo echo",
        "halo domku",
        "halo duszku"
    ],
    "halo_echo": [
        "halo echem",
        "halo eko",
        "halo ech, no",
        "halo, słychać",
        "halo, mamo",
        "halo duchu",
        "halo domku",
        "halo duszku"
    ],
    "hej_echo": [
        "hej echem",
        "hej eko",
        "hej ech, no",
        "hej, cześć",
        "hej ty",
        "hej duchu",
        "hej domku",
        "hej duszku"
    ],
    "sluchaj_duchu": [
        "słuchaj ducha",
        "słuchaj dusza",
        "słuchaj buchu",
        "słuchaj",
        "słuchaj, mamo",
        "słuchawki",
        "słuchaj echo",
        "słuchaj domku",
        "słuchaj duszku"
    ],
    "hej_duchu": [
        "hej ducha",
        "hej dusza",
        "hej buchu",
        "hej, cześć",
        "hej ty",
        "hej echo",
        "hej domku",
        "hej duszku"
    ],
    "okej_echo": [
        "okej ekolog",
        "okej echem",
        "echo w górach",
        "ech, no",
        "okej eko",
        "hej echo",
        "okej, ech",
        "okej duchu"
    ],
    "okej_domku": [
        "okej domek",
        "okej w domku",
        "okej kotku",
        "okej dołku",
        "okej, dobra",
        "okej, dzięki",
        "okej duchu",
        "okej echo",
        "okej duszku"
    ],
    "okej_duszku": [
        "okej duszek",
        "okej duszno",
        "okej maluszku",
        "okej brzuszku",
        "okej, dobra",
        "okej, dzięki",
        "okej duchu",
        "okej echo",
        "okej domku"
    ],
    "hej_domku": [
        "hej domek",
        "hej w domku",
        "hej kotku",
        "hej dołku",
        "hej, cześć",
        "hej ty",
        "hej duchu",
        "hej echo",
        "hej duszku"
    ],
    "hej_duszku": [
        "hej duszek",
        "hej duszno",
        "hej maluszku",
        "hej brzuszku",
        "hej, cześć",
        "hej ty",
        "hej duchu",
        "hej echo",
        "hej domku"
    ],
    "halo_domku": [
        "halo domek",
        "halo w domku",
        "halo kotku",
        "halo dołku",
        "halo, słychać",
        "halo, mamo",
        "halo duchu",
        "halo echo",
        "halo duszku"
    ],
    "halo_duszku": [
        "halo duszek",
        "halo duszno",
        "halo maluszku",
        "halo brzuszku",
        "halo, słychać",
        "halo, mamo",
        "halo duchu",
        "halo echo",
        "halo domku"
    ],
    "sluchaj_echo": [
        "słuchaj echem",
        "słuchaj eko",
        "słuchaj ech, no",
        "słuchaj",
        "słuchaj, mamo",
        "słuchawki",
        "słuchaj duchu",
        "słuchaj domku",
        "słuchaj duszku"
    ],
    "sluchaj_domku": [
        "słuchaj domek",
        "słuchaj w domku",
        "słuchaj kotku",
        "słuchaj dołku",
        "słuchaj",
        "słuchaj, mamo",
        "słuchawki",
        "słuchaj duchu",
        "słuchaj echo",
        "słuchaj duszku"
    ],
    "sluchaj_duszku": [
        "słuchaj duszek",
        "słuchaj duszno",
        "słuchaj maluszku",
        "słuchaj brzuszku",
        "słuchaj",
        "słuchaj, mamo",
        "słuchawki",
        "słuchaj duchu",
        "słuchaj echo",
        "słuchaj domku"
    ]
}
NEG = ["okej", "duchu", "ducha", "dobrze", "okej, dzięki", "o, kurczę", "ok nabu", "okej, dobra", "duchy w filmie",
       "kochany duchu świąt", "oj, jej", "o ku ku", "okno", "w duchu", "okej, puść muzykę", "chodź tu",
       "proszę cię", "już idę", "dobranoc", "gdzie jest pilot", "włącz światło w kuchni", "co dziś na obiad",
       "dzień dobry", "Kuba, chodź na kolację", "duży kubek", "okulary", "o której", "kocham cię", "duchota",
       "dukat", "eko", "echa", "doktor", "ochota", "o kurde", "kej", "mucha", "ucho", "buchu", "ruchu", "duszno"]


# Zwykła polska mowa jak z telewizora (wiadomości, pogoda, sport, reklamy, seriale).
# Model uczył się wcześniej „cudzej mowy” tylko z angielskiego – polska mowa z TV była dla niego nowa
# i potrafiła go obudzić. Te zdania uczą go, że zwykła polska rozmowa to NIE słowo budzenia.
_KTO = ["rząd", "premier", "prezydent", "minister zdrowia", "policja", "straż pożarna", "nasz reporter",
        "prezes klubu", "trener reprezentacji", "mieszkańcy Krakowa", "lekarze", "naukowcy z Poznania",
        "kierowcy", "rolnicy", "uczniowie", "sąd okręgowy", "synoptycy", "sklep internetowy", "bank centralny",
        "pani Anna", "pan Marek", "nasi goście", "dziennikarze", "sąsiedzi", "burmistrz", "piłkarze Legii"]
_CO = ["zapowiedział zmiany", "ostrzega przed oblodzeniem", "poinformował o wypadku", "przedstawił nowy plan",
       "zdobyli dwa gole", "obniżył stopy procentowe", "apelują o ostrożność", "otworzyli nową drogę",
       "przegrali po dogrywce", "zaprasza na promocję", "szukają świadków", "podnieśli ceny paliwa",
       "przygotowali niespodziankę", "rozmawiali o budżecie", "zebrali pieniądze na szpital",
       "opowiedział o swojej podróży", "nie zgadza się z decyzją", "wprowadza nowe przepisy"]
_GDZIE = ["w Warszawie", "na Mazowszu", "nad morzem", "w górach", "na autostradzie A2", "w Sejmie",
          "na stadionie", "w szkole", "w centrum miasta", "za granicą", "w całym kraju", "na Śląsku",
          "w studiu", "w szpitalu", "na dworcu", "w Gdańsku", "we Wrocławiu", "pod Łodzią"]
_KIEDY = ["dzisiaj rano", "wczoraj wieczorem", "w przyszłym tygodniu", "od poniedziałku", "jeszcze w tym roku",
          "przed świętami", "po południu", "w nocy", "o godzinie ósmej", "w weekend", "za kilka dni"]
_WTRACENIA = ["Szanowni państwo,", "Dobry wieczór,", "Witamy po przerwie.", "Uwaga, ważna wiadomość.",
              "Prognoza pogody.", "Wiadomości sportowe.", "A teraz reklama.", "Zostańcie z nami.",
              "Co o tym myślisz?", "No i widzisz,", "Słuchaj, Kasia,", "Mamo, gdzie są klucze?",
              "Przepraszam bardzo,", "Halo, słyszysz mnie?", "Nie wierzę!", "To niemożliwe.", "Tak, oczywiście."]
_POGODA = ["Temperatura od minus dwóch do pięciu stopni.", "Na zachodzie przelotne opady deszczu.",
           "Wiatr słaby i umiarkowany.", "Ciśnienie spada.", "Jutro więcej słońca.", "W nocy możliwe przymrozki."]
_LICZBY = ["dwadzieścia procent", "trzy miliony złotych", "piętnaście osób", "czterdzieści kilometrów",
           "sto dwadzieścia tysięcy", "dziewięćdziesiąt minut", "pięć lat", "siedem goli", "dwa tysiące dwadzieścia sześć"]


def mowa_tv(ile: int, ziarno: int = 7) -> list[str]:
    """Losowe polskie zdania w stylu telewizji (bez słów budzenia)."""
    rng = random.Random(ziarno)
    zakazane = ("duch", "echo", "domk", "duszk", "nabu")
    wynik = []
    while len(wynik) < ile:
        r = rng.random()
        if r < 0.45:
            z = f"{rng.choice(_KTO).capitalize()} {rng.choice(_CO)} {rng.choice(_GDZIE)} {rng.choice(_KIEDY)}."
        elif r < 0.6:
            z = f"{rng.choice(_POGODA)} {rng.choice(_POGODA)}"
        elif r < 0.8:
            z = f"{rng.choice(_WTRACENIA)} {rng.choice(_KTO)} {rng.choice(_CO)}, to aż {rng.choice(_LICZBY)}."
        else:
            z = f"{rng.choice(_WTRACENIA)} {rng.choice(_WTRACENIA)} {rng.choice(_KIEDY).capitalize()} {rng.choice(_GDZIE)}."
        if not any(k in z.lower() for k in zakazane):
            wynik.append(z)
    return wynik


def _zapisz(sciezka: Path, pcm: np.ndarray, sr: int, przesun: float) -> None:
    x = pcm.astype(np.float32)
    if przesun != 1.0:  # zmiana wysokości i barwy przez resampling (jak szybciej/wolniej puszczona taśma)
        x = resample_poly(x, 1000, int(1000 * przesun))
    x = resample_poly(x, 16000, sr)
    x = np.clip(x, -32768, 32767).astype(np.int16)
    with wave.open(str(sciezka), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(x.tobytes())


def generuj(glosy, teksty, cel: Path, ile: int, ziarno: int) -> None:  # noqa: D103
    rng = random.Random(ziarno)
    cel.mkdir(parents=True, exist_ok=True)
    for i in range(ile):
        v = rng.choice(glosy)
        cfg = SynthesisConfig(length_scale=rng.uniform(0.75, 1.35), noise_scale=rng.uniform(0.3, 1.0),
                              noise_w_scale=rng.uniform(0.4, 1.3),
                              speaker_id=rng.randrange(v.config.num_speakers) if v.config.num_speakers > 1 else None)
        kawalki = [c.audio_int16_array for c in v.synthesize(rng.choice(teksty), syn_config=cfg)]
        if not kawalki:
            continue
        pcm = np.concatenate(kawalki)
        przesun = rng.choice([1.0, 1.0, rng.uniform(0.82, 0.95), rng.uniform(1.05, 1.35)])
        _zapisz(cel / f"pl_{ziarno}_{i}.wav", pcm, v.config.sample_rate, przesun)


if __name__ == "__main__":
    kat, poz, neg, ile_p, ile_n, slowo = sys.argv[1:7]
    POZ = SLOWA[slowo]
    NEG = NEG + PODOBNE.get(slowo, [])
    glosy = [PiperVoice.load(str(p)) for p in sorted(Path(kat).glob("*.onnx"))]
    print("głosy:", len(glosy))
    generuj(glosy, POZ, Path(poz), int(ile_p), 1)
    generuj(glosy, NEG, Path(neg), int(ile_n), 2)
    if len(sys.argv) > 8:  # polska mowa „z telewizora” jako dodatkowe negatywy
        generuj(glosy, mowa_tv(3000), Path(sys.argv[7]), int(sys.argv[8]), 3)
