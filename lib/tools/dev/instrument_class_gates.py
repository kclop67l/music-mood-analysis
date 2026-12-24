"""器乐类别证据门禁 v0：钢琴 + 键盘/槌击簇内初步规则。"""

import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features_v3  # noqa: E402
from tools.dev import instrument_piano_gate as piano_gate  # noqa: E402

ENABLED = ("piano", "organ", "mallet_percussion")
DRAFT_ONLY = ("accordion",)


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
    if name == "accordion":
        return True, {"draft_only": True}
    return True, {}


def family_for(name):
    return "keyboard_mallet" if name in ("piano", "organ", "mallet_percussion", "accordion") else None


__all__ = ["ENABLED", "DRAFT_ONLY", "evidence_checks", "family_for"]
