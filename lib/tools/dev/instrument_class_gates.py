"""器乐类别证据门禁 v0：钢琴 + 键盘/槌击簇内初步规则。"""

import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features_v3  # noqa: E402
from tools.dev import instrument_piano_gate as piano_gate  # noqa: E402

ENABLED = ("piano", "organ", "mallet_percussion", "guitar", "bass", "cymbals",
           "trumpet", "drums", "voice")
DRAFT_ONLY = ("accordion",)
FAMILIES = {
    "keyboard_mallet": ("piano", "organ", "accordion", "mallet_percussion"),
    "plucked_strings": ("guitar", "banjo", "mandolin", "ukulele"),
    "brass": ("trumpet", "trombone"),
    "percussion": ("drums", "cymbals"),
}


def _lookup(vector):
    return {name: value for name, value in zip(features_v3.FEATURE_NAMES, vector)}


def evidence_checks(name, vector):
    features = _lookup(vector)
    if name == "piano":
        passed, checks, _ = piano_gate.piano_evidence(vector)
        return passed, checks
    if name == "organ":
        checks = {
            "attack_ms": features.get("attack_ms", 0.0) >= 40.0,
            "dynamic_db": features.get("dynamic_db", 0.0) <= 10.0,
            "noise_high_ratio": features.get("noise_high_ratio", 0.0) <= 0.15,
            "high_ratio": features.get("high_ratio", 0.0) <= 0.30,
            "zcr": features.get("zcr", 0.0) <= 1500.0,
        }
        return all(checks.values()), checks
    if name == "mallet_percussion":
        checks = {
            "attack_ms": features.get("attack_ms", 0.0) <= 30.0,
            "silence_ratio": features.get("silence_ratio", 0.0) >= 0.10,
            "harmonic_ratio": features.get("harmonic_ratio", 0.0) >= 0.60,
            "partial_entropy": features.get("partial_entropy", 1.0) <= 0.30,
        }
        return all(checks.values()), checks
    if name == "guitar":
        checks = {
            "low_ratio": features.get("low_ratio", 0.0) >= 0.35,
            "centroid_hz": features.get("centroid_hz", 1e9) <= 500.0,
            "zcr": features.get("zcr", 1e9) <= 800.0,
            "harmonic_ratio": features.get("harmonic_ratio", 0.0) >= 0.65,
        }
        return all(checks.values()), checks
    if name == "bass":
        checks = {
            "low_ratio": features.get("low_ratio", 0.0) >= 0.45,
            "centroid_hz": features.get("centroid_hz", 1e9) <= 450.0,
            "noise_low_ratio": features.get("noise_low_ratio", 0.0) >= 0.5,
        }
        return all(checks.values()), checks
    if name == "cymbals":
        checks = {
            "noise_high_ratio": features.get("noise_high_ratio", 0.0) >= 0.35,
            "harmonic_ratio": features.get("harmonic_ratio", 1.0) <= 0.35,
            "noise_residual_ratio": features.get("noise_residual_ratio", 0.0) >= 0.6,
            "zcr": features.get("zcr", 0.0) >= 1500.0,
        }
        return all(checks.values()), checks
    if name == "trumpet":
        checks = {
            "attack_ms": features.get("attack_ms", 0.0) >= 40.0,
            "decay_s": features.get("decay_s", 0.0) >= 0.2,
            "high_ratio": features.get("high_ratio", 0.0) >= 0.35,
            "low_ratio": features.get("low_ratio", 1.0) <= 0.08,
        }
        return all(checks.values()), checks
    if name == "drums":
        checks = {
            "low_ratio": features.get("low_ratio", 0.0) >= 0.15,
            "silence_ratio": features.get("silence_ratio", 0.0) >= 0.05,
            "zcr": features.get("zcr", 1e9) <= 1000.0,
        }
        return all(checks.values()), checks
    if name == "voice":
        checks = {
            "harmonic_ratio": features.get("harmonic_ratio", 1.0) <= 0.45,
            "zcr": features.get("zcr", 0.0) >= 1300.0,
            "harmonicity": features.get("harmonicity", 1.0) <= 0.40,
        }
        return all(checks.values()), checks
    if name in DRAFT_ONLY:
        return True, {"draft_only": True}
    return True, {}


def family_for(name):
    for family, members in FAMILIES.items():
        if name in members:
            return family
    return None


def family_members(name):
    family = family_for(name)
    return list(FAMILIES.get(family, ()))


__all__ = ["ENABLED", "DRAFT_ONLY", "FAMILIES", "evidence_checks",
           "family_for", "family_members"]
