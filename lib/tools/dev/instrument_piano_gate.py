"""钢琴证据门禁原型：泛音集中度 + 噪声残差 + 起音噪声。"""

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

ROOT = os.path.dirname(LIB)
BASE = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "calibration")
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "experiments", "v3_model", "instrument_model.json")
DEFAULT_THRESHOLDS = {
    "harmonic_ratio_min": 0.68,
    "partial_entropy_max": 0.32,
    "noise_residual_ratio_max": 0.30,
    "noise_start_ratio_min": 1.8,
}


def piano_evidence(vector, thresholds=None):
    thresholds = dict(DEFAULT_THRESHOLDS, **(thresholds or {}))
    lookup = {name: value for name, value in zip(features_v3.FEATURE_NAMES, vector)}
    checks = {
        "harmonic_ratio": lookup.get("harmonic_ratio", 0.0) >= thresholds["harmonic_ratio_min"],
        "partial_entropy": lookup.get("partial_entropy", 1.0) <= thresholds["partial_entropy_max"],
        "noise_residual_ratio": (lookup.get("noise_residual_ratio", 1.0)
                                 <= thresholds["noise_residual_ratio_max"]),
        "noise_start_ratio": lookup.get("noise_start_ratio", 0.0) >= thresholds["noise_start_ratio_min"],
    }
    return all(checks.values()), checks, lookup


def apply_gate(probabilities, vector, thresholds=None, min_confidence=0.5,
               piano_index=0):
    probability = probabilities[piano_index]
    passed, checks, lookup = piano_evidence(vector, thresholds)
    keep = probability >= min_confidence and passed
    return keep, probability, passed, checks, lookup


def _load_items(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _mean(vector_windows):
    if not vector_windows:
        return [0.0] * len(features_v3.FEATURE_NAMES)
    return [sum(window[index] for window in vector_windows) / float(len(vector_windows))
            for index in range(len(vector_windows[0]))]


def main(argv=None):
    parser = argparse.ArgumentParser(description="钢琴证据门禁原型")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--known", default=os.path.join(BASE, "dev_window_features_v3.json"))
    parser.add_argument("--oov", default=os.path.join(BASE, "dev_oov_features_v3.json"))
    parser.add_argument("--out", default=BASE)
    parser.add_argument("--min-confidence", type=float, default=0.5)
    parser.add_argument("--harmonic-ratio-min", type=float, default=DEFAULT_THRESHOLDS["harmonic_ratio_min"])
    parser.add_argument("--partial-entropy-max", type=float, default=DEFAULT_THRESHOLDS["partial_entropy_max"])
    parser.add_argument("--noise-residual-ratio-max", type=float,
                        default=DEFAULT_THRESHOLDS["noise_residual_ratio_max"])
    parser.add_argument("--noise-start-ratio-min", type=float,
                        default=DEFAULT_THRESHOLDS["noise_start_ratio_min"])
    args = parser.parse_args(argv)
    model = instrument_model.load(args.model)
    classes = model["classes"]
    if "piano" not in classes:
        raise SystemExit("模型类别中没有 piano")
    piano_index = classes.index("piano")
    thresholds = {
        "harmonic_ratio_min": args.harmonic_ratio_min,
        "partial_entropy_max": args.partial_entropy_max,
        "noise_residual_ratio_max": args.noise_residual_ratio_max,
        "noise_start_ratio_min": args.noise_start_ratio_min,
    }
    known = _load_items(args.known)
    oov = _load_items(args.oov) if os.path.isfile(args.oov) else []
    report = {
        "version": __version__, "model": args.model, "thresholds": thresholds,
        "known": {}, "oov": {},
    }
    for label, items in (("known", known), ("oov", oov)):
        tp = fp = fn = 0
        kept = rejected = 0
        checks_pass = 0
        piano_candidates = 0
        demoted_true = 0
        demoted_false = 0
        for item in items:
            vector = _mean(item["windows"])
            window_probs = [instrument_model.forward(model, window) for window in item["windows"]]
            probabilities = [sum(values[i] for values in window_probs) / len(window_probs)
                             for i in range(len(classes))]
            keep, probability, passed, checks, _lookup = apply_gate(
                probabilities, vector, thresholds, args.min_confidence, piano_index)
            target = "piano" in (item.get("expected") or [])
            if probability >= args.min_confidence:
                piano_candidates += 1
            if passed:
                checks_pass += 1
            if keep:
                kept += 1
                if target:
                    tp += 1
                else:
                    fp += 1
            else:
                rejected += 1
                if target:
                    fn += 1
                    demoted_true += 1
                elif probability >= args.min_confidence:
                    demoted_false += 1
        precision = tp / float(tp + fp) if tp + fp else 0.0
        recall = tp / float(tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        report[label] = {
            "samples": len(items), "piano_candidates": piano_candidates,
            "tp": tp, "fp": fp, "fn": fn,
            "kept": kept, "rejected": rejected, "evidence_pass": checks_pass,
            "demoted_true_piano": demoted_true,
            "demoted_false_piano": demoted_false,
            "demotion": "keyboard_mallet + needs_review (not silent deletion)",
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4),
        }
    with open(os.path.join(args.out, "instrument_piano_gate_v0.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    text = ["钢琴证据门禁原型 v0",
            "thresholds=%s" % json.dumps(thresholds, ensure_ascii=False),
            "known=%s" % json.dumps(report["known"], ensure_ascii=False),
            "oov=%s" % json.dumps(report["oov"], ensure_ascii=False)]
    with open(os.path.join(args.out, "instrument_piano_gate_v0.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(text) + "\n")
    print("\n".join(text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
