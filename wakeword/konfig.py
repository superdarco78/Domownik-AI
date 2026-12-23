"""Ustawienia treningu: pozytywy (EN wielu mówców + PL), negatywy gotowe + polskie trudne słowa."""
import sys

import yaml

neg = lambda d, w, s="random": {"features_dir": d, "sampling_weight": w, "penalty_weight": 1.0,  # noqa: E731
                                "truth": False, "truncation_strategy": s, "type": "mmap"}
c = {
    "window_step_ms": 10,
    "train_dir": f"trained_models/{sys.argv[1]}",
    "features": [
        {"features_dir": "cechy_poz_pl", "sampling_weight": 2.0, "penalty_weight": 1.0, "truth": True,
         "truncation_strategy": "truncate_start", "type": "mmap"},
        {"features_dir": "cechy_poz_en", "sampling_weight": 1.0, "penalty_weight": 1.0, "truth": True,
         "truncation_strategy": "truncate_start", "type": "mmap"},
        neg("cechy_neg_pl", 4.0),
        neg("cechy_neg_tv", 8.0),  # polska mowa jak z telewizora
        neg("negative_datasets/speech", 10.0),
        neg("negative_datasets/dinner_party", 10.0),
        neg("negative_datasets/no_speech", 5.0),
        neg("negative_datasets/dinner_party_eval", 0.0, "split"),
    ],
    "training_steps": [15000],
    "positive_class_weight": [1],
    "negative_class_weight": [20],
    "learning_rates": [0.001],
    "batch_size": 128,
    "time_mask_max_size": [0], "time_mask_count": [0], "freq_mask_max_size": [0], "freq_mask_count": [0],
    "eval_step_interval": 500,
    "clip_duration_ms": 1500,
    # najpierw jak najmniej fałszywych budzeń na godzinę, dopiero potem czułość
    "target_minimization": 0.3,
    "minimization_metric": "ambient_false_positives_per_hour",
    "maximization_metric": "average_viable_recall",
}
yaml.dump(c, open("training_parameters.yaml", "w"))
