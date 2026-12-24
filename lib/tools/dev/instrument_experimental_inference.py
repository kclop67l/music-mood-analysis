"""器乐新思路实验版推理：v3 特征 + 钢琴证据门禁。"""

import argparse
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features_v3  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import instrument_class_gates as class_gates  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "experiments", "v3_model", "instrument_model.json")


def analyze(path, model_path=None, min_confidence=0.5, top_k=20,
            window_seconds=10.0, hop_seconds=5.0, evidence_threshold=None):
    model_path = model_path or DEFAULT_MODEL
    model = instrument_model.load(model_path)
    document = features_v3.extract_file_v3(
        path, window_seconds=window_seconds, hop_seconds=hop_seconds)
    windows = document.get("windows") or []
    if not windows:
        return {"status": "no_strong_match", "resolved": [], "families": [],
                "needs_review": [], "windows": 0}
    window_probs = [instrument_model.forward(model, window["features"]) for window in windows]
    probabilities = [sum(values[index] for values in window_probs) / len(window_probs)
                     for index in range(len(model["classes"]))]
    vector = [sum(window["features"][index] for window in windows) / len(windows)
              for index in range(len(windows[0]["features"]))]
    thresholds = model.get("thresholds") or [0.5] * len(model["classes"])
    resolved = []
    needs_review = []
    families = {}
    for index, name in enumerate(model["classes"]):
        threshold = max(float(thresholds[index]), float(min_confidence))
        if probabilities[index] < threshold:
            continue
        if name in class_gates.ENABLED:
            passed, checks = class_gates.evidence_checks(
                name, vector, threshold=evidence_threshold)
            if not passed:
                needs_review.append({
                    "candidate": name,
                    "confidence": round(probabilities[index], 4),
                    "reason": "missing_%s_evidence" % name,
                    "checks": checks,
                })
                family = class_gates.family_for(name)
                if family:
                    record = families.setdefault(family, {
                        "family": family, "members": class_gates.family_members(name),
                        "reasons": [], "source_candidates": [],
                    })
                    reason = "%s_evidence_missing" % name
                    if reason not in record["reasons"]:
                        record["reasons"].append(reason)
                    if name not in record["source_candidates"]:
                        record["source_candidates"].append(name)
                continue
        resolved.append({"name": name, "confidence": round(probabilities[index], 4)})
    resolved = resolved[:int(top_k)]
    families = list(families.values())
    if resolved:
        status = "ok"
    elif families or needs_review:
        status = "needs_review"
    else:
        status = "no_strong_match"
    return {
        "status": status,
        "model_version": model.get("version"),
        "feature_version": features_v3.FEATURE_VERSION,
        "evidence_threshold": (float(evidence_threshold) if evidence_threshold is not None
                               else "per_class"),
        "evidence_thresholds": {name: class_gates.threshold_for(name)
                                for name in class_gates.ENABLED},
        "archived_classes": list(class_gates.ARCHIVED),
        "windows": len(windows),
        "resolved": resolved,
        "families": families,
        "needs_review": needs_review,
        "oov_status": "not_calibrated",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐新思路实验版推理")
    parser.add_argument("audio")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--min-confidence", type=float, default=0.5)
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--evidence-threshold", type=float, default=None,
                        help="覆盖所有类别的证据阈值；默认使用按类别阈值")
    args = parser.parse_args(argv)
    print(json.dumps(analyze(args.audio, args.model, args.min_confidence, args.top_k,
                             evidence_threshold=args.evidence_threshold),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
