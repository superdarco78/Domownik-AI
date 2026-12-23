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
