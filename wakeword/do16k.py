"""Wszystkie wav-y w katalogu → 16 kHz, mono, 16 bit (microWakeWord tego wymaga)."""
import sys
from math import gcd
from pathlib import Path

import numpy as np
import scipy.io.wavfile as wf
from scipy.signal import resample_poly

for p in Path(sys.argv[1]).glob("*.wav"):
    sr, x = wf.read(p)
    if x.ndim > 1:
        x = x.mean(axis=1)
    x = x.astype(np.float32)
    if np.abs(x).max() <= 1.0:
        x *= 32767
    if sr != 16000:
        g = gcd(16000, sr)
        x = resample_poly(x, 16000 // g, sr // g)
    wf.write(p, 16000, np.clip(x, -32768, 32767).astype(np.int16))
