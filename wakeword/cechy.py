"""Zamienia wav-y na cechy microWakeWord (ragged mmap) z augmentacją.

Użycie: python cechy.py <katalog_wav> <wyjscie_cech> <powtorzenia_trening>
"""
import os
import sys

from mmap_ninja.ragged import RaggedMmap
from microwakeword.audio.augmentation import Augmentation
from microwakeword.audio.clips import Clips
from microwakeword.audio.spectrograms import SpectrogramGeneration

wej, wyj, rep = sys.argv[1], sys.argv[2], int(sys.argv[3])
clips = Clips(input_directory=wej, file_pattern="*.wav", max_clip_duration_s=None, remove_silence=False,
              random_split_seed=10, split_count=0.1)
aug = Augmentation(
    augmentation_duration_s=3.2,
    augmentation_probabilities={"SevenBandParametricEQ": 0.1, "TanhDistortion": 0.1, "PitchShift": 0.2,
                                "BandStopFilter": 0.1, "AddColorNoise": 0.1, "AddBackgroundNoise": 0.75,
                                "Gain": 1.0, "RIR": 0.5},
    impulse_paths=["mit_rirs"], background_paths=[d for d in ("fma_16k", "audioset_16k") if os.path.isdir(d) and os.listdir(d)],
    background_min_snr_db=-5, background_max_snr_db=10, min_jitter_s=0.195, max_jitter_s=0.205)
for split, nazwa, powt, slide in (("training", "train", rep, 10), ("validation", "validation", 1, 10),
                                  ("testing", "test", 1, 1)):
    out = os.path.join(wyj, split)
    os.makedirs(out, exist_ok=True)
    sg = SpectrogramGeneration(clips=clips, augmenter=aug, slide_frames=slide, step_ms=10)
    RaggedMmap.from_generator(out_dir=os.path.join(out, "wakeword_mmap"),
                              sample_generator=sg.spectrogram_generator(split=nazwa, repeat=powt),
                              batch_size=100, verbose=True)
