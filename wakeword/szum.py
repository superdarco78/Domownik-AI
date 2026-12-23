"""Pobiera tła do augmentacji (pogłos pomieszczeń, odgłosy, muzyka) – jak w notatniku microWakeWord."""
import os
from pathlib import Path

import datasets
import numpy as np
import scipy.io.wavfile

os.makedirs("mit_rirs", exist_ok=True)
for row in datasets.load_dataset("davidscripka/MIT_environmental_impulse_responses", split="train", streaming=True):
    scipy.io.wavfile.write(os.path.join("mit_rirs", row["audio"]["path"].split("/")[-1]), 16000,
                           (row["audio"]["array"] * 32767).astype(np.int16))
for src, dst, pat, ext in (("audioset/audio", "audioset_16k", "**/*.flac", ".flac"),
                           ("fma/fma_small", "fma_16k", "**/*.mp3", ".mp3")):
    os.makedirs(dst, exist_ok=True)
    pliki = [str(i) for i in Path(src).glob(pat)]
    if not pliki:
        print("brak tła:", src)
        continue
    ds = datasets.Dataset.from_dict({"audio": pliki})
    ds = ds.cast_column("audio", datasets.Audio(sampling_rate=16000))
    for row in ds:
        scipy.io.wavfile.write(os.path.join(dst, row["audio"]["path"].split("/")[-1].replace(ext, ".wav")), 16000,
                               (row["audio"]["array"] * 32767).astype(np.int16))
