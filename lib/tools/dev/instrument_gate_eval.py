"""统一评估器乐类别证据门禁在 dev 和 OOV 集上的效果。"""

import argparse
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import instrument_class_gates as gates  # noqa: E402

ROOT = os.path.dirname(LIB)
BASE = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "calibration")
AUDIT = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "oov_audit")
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "experiments", "v3_model", "instrument_model.json")


def _load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def _mean(item):
    return [sum(window[i] for window in item["windows"]) / float(len(item["windows"]))
            for i in range(len(item["windows"][0]))]


def _predict(item, model, min_confidence=0.5):
    classes = model["classes"]
    window_probs = [instrument_model.forward(model, window) for window in item["windows"]]
    probabilities = [sum(values[i] for values in window_probs) / len(window_probs)
                     for i in range(len(classes))]
    threshold = model.get("thresholds") or [0.5] * len(classes)
    raw = {name for index, name in enumerate(classes)
           if probabilities[index] >= max(float(threshold[index]), min_confidence)}
    vector = _mean(item)
    resolved = set()
    demoted = {}
    for name in raw:
        if name in gates.ENABLED:
            passed, checks = gates.evidence_checks(name, vector)
            if not passed:
                demoted[name] = {"checks": checks, "family": gates.family_for(name)}
                continue
        resolved.add(name)
    return raw, resolved, demoted


def _metrics(pairs):
    tp = fp = fn = 0
    for expected, predicted in pairs:
        for name in expected | predicted:
            if name in expected and name in predicted:
                tp += 1
            elif name in predicted:
                fp += 1
            elif name in expected:
                fn += 1
    precision = tp / float(tp + fp) if tp + fp else 0.0
    recall = tp / float(tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4)}


def evaluate(name, items, model):
    base_pairs = []
    gated_pairs = []
    demoted_count = 0
    raw_count = 0
    for item in items:
        expected = set(item.get("expected") or [])
        raw, resolved, demoted = _predict(item, model)
        raw_count += len(raw)
        demoted_count += len(demoted)
        base_pairs.append((expected, raw))
        gated_pairs.append((expected, resolved))
    return {
        "samples": len(items),
        "raw_predicted_labels": raw_count,
        "demoted_labels": demoted_count,
        "base": _metrics(base_pairs),
        "gated": _metrics(gated_pairs),
    }


def per_class(name, items, model):
    classes = model["classes"]
    result = {}
    for cls in gates.ENABLED:
        index = classes.index(cls)
        base_tp = base_fp = gated_tp = gated_fp = 0
        for item in items:
            expected = set(item.get("expected") or [])
            probability = [sum(instrument_model.forward(model, window)[index]
                               for window in item["windows"]) / len(item["windows"])][0]
            if probability < 0.5:
                continue
            if cls in expected:
                base_tp += 1
            else:
                base_fp += 1
            passed, _ = gates.evidence_checks(cls, _mean(item))
            if passed:
                if cls in expected:
                    gated_tp += 1
                else:
                    gated_fp += 1
        base_p = base_tp / float(base_tp + base_fp) if base_tp + base_fp else 0.0
        gated_p = gated_tp / float(gated_tp + gated_fp) if gated_tp + gated_fp else 0.0
        result[cls] = {
            "base_tp": base_tp, "base_fp": base_fp,
            "gated_tp": gated_tp, "gated_fp": gated_fp,
            "base_precision": round(base_p, 4), "gated_precision": round(gated_p, 4),
        }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="评估器乐证据门禁")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=BASE)
    args = parser.parse_args(argv)
    model = instrument_model.load(args.model)
    sets = {
        "dev_known": _load(os.path.join(BASE, "dev_window_features_v3.json")),
        "dev_oov": _load(os.path.join(BASE, "dev_oov_features_v3.json")),
        "eval_oov": _load(os.path.join(ROOT, "data", "open_datasets",
                                       "instrument_external", "eval_oov_features_v3.json")),
        "audit_oov": _load(os.path.join(AUDIT, "oov_audit_features_v3.json")),
    }
    report = {"version": __version__, "model": args.model}
    for name, items in sets.items():
        report[name] = evaluate(name, items, model)
        report[name]["per_class"] = per_class(name, items, model)
    with open(os.path.join(args.out, "instrument_gate_eval.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐证据门禁统一评估"]
    for name in sets:
        item = report[name]
        lines.append("%s samples=%d raw_labels=%d demoted=%d base_f1=%.4f gated_f1=%.4f" % (
            name, item["samples"], item["raw_predicted_labels"], item["demoted_labels"],
            item["base"]["f1"], item["gated"]["f1"]))
        for cls, value in item["per_class"].items():
            if value["base_tp"] or value["base_fp"]:
                lines.append("  %-18s base=%d/%d gated=%d/%d P=%.3f->%.3f" % (
                    cls, value["base_tp"], value["base_fp"],
                    value["gated_tp"], value["gated_fp"],
                    value["base_precision"], value["gated_precision"]))
    with open(os.path.join(args.out, "instrument_gate_eval.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
