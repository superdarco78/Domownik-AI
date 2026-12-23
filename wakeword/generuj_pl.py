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
    "okej_duchu": ["okej duchu", "okej, duchu", "okej duchu.", "okej duchu!", "okej duchu?", "okej... duchu",
                   "okéj duchu", "okej dúchu", "o kej duchu"],
    "okej_echo": ["okej echo", "okej, echo", "okej echo.", "okej echo!", "okej echo?", "okej... echo", "okéj echo",
                  "okej écho", "o kej echo"],
    # wielu mówców (angielski LibriTTS, 900+ głosów) czyta polską wymowę w przybliżeniu
    "okej_duchu_en": ["okay doohoo", "okay, doo hoo", "okey dookhoo", "okay doo-hoo"],
    "okej_echo_en": ["okay echo", "okay, echo", "okey ekho", "okay ecko"],
}
PODOBNE = {
    "okej_duchu": ["okej ducha", "okej dusza", "okej buchu", "hej duchu", "okej echo"],
    "okej_echo": ["okej ekolog", "okej echem", "echo w górach", "ech, no", "okej eko", "hej echo", "okej, ech", "okej duchu"],
}
NEG = ["okej", "duchu", "ducha", "dobrze", "okej, dzięki", "o, kurczę", "ok nabu", "okej, dobra", "duchy w filmie",
       "kochany duchu świąt", "oj, jej", "o ku ku", "okno", "w duchu", "okej, puść muzykę", "hej, chodź tu",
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
