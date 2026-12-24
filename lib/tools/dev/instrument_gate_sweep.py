"""扫描证据门禁阈值，寻找覆盖内指标与 OOV 降级之间的平衡点。"""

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
from tools.dev import instrument_gate_eval as gate_eval  # noqa: E402

ROOT = os.path.dirname(LIB)
BASE = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "calibration")
AUDIT = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "oov_audit")
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "experiments", "v3_model", "instrument_model.json")


def profile(items, model):
    classes = model["classes"]
    rows = []
    for item in items:
        window_probs = [instrument_model.forward(model, window) for window in item["windows"]]
        probabilities = [sum(values[i] for values in window_probs) / len(window_probs)
                         for i in range(len(classes))]
        threshold = model.get("thresholds") or [0.5] * len(classes)
        raw = {name for index, name in enumerate(classes)
               if probabilities[index] >= max(float(threshold[index]), 0.5)}
        vector = gate_eval._mean(item)
        scores = {name: gates.evidence_score(name, vector)[0]
                  for name in raw if name in gates.ENABLED}
        rows.append({"expected": set(item.get("expected") or []), "raw": raw,
                     "scores": scores})
    return rows


def evaluate(rows, threshold):
    pairs = []
    demoted = 0
    review_items = 0
    for row in rows:
        resolved = set()
        row_demoted = 0
        for name in row["raw"]:
            if name in row["scores"] and row["scores"][name] < threshold:
                demoted += 1
                row_demoted += 1
                continue
            resolved.add(name)
        if row_demoted:
            review_items += 1
        pairs.append((row["expected"], resolved))
    return gate_eval._metrics(pairs), demoted, review_items


def main(argv=None):
    parser = argparse.ArgumentParser(description="扫描证据门禁阈值")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=BASE)
    parser.add_argument("--thresholds", default="0.0,0.5,0.6,0.67,0.75,0.8,0.9,1.0")
    args = parser.parse_args(argv)
    model = instrument_model.load(args.model)
    sets = {
        "dev_known": gate_eval._load(os.path.join(BASE, "dev_window_features_v3.json")),
        "dev_oov": gate_eval._load(os.path.join(BASE, "dev_oov_features_v3.json")),
        "eval_oov": gate_eval._load(os.path.join(ROOT, "data", "open_datasets",
                                                 "instrument_external", "eval_oov_features_v3.json")),
        "audit_oov": gate_eval._load(os.path.join(AUDIT, "oov_audit_features_v3.json")),
    }
    profiles = {name: profile(items, model) for name, items in sets.items()}
    thresholds = [float(value) for value in args.thresholds.split(",") if value.strip()]
    report = {"version": __version__, "thresholds": thresholds, "results": {}}
    lines = ["证据门禁阈值扫描", "threshold  known_F1 known_P known_R known_review  "
             "dev_oov_kept eval_oov_kept audit_oov_kept"]
    for threshold in thresholds:
        row = {"threshold": threshold}
        for name, rows in profiles.items():
            metrics, demoted, review = evaluate(rows, threshold)
            row[name] = dict(metrics, demoted=demoted, review_items=review,
                             raw_labels=sum(len(item["raw"]) for item in rows),
                             kept_labels=sum(len(item["raw"]) - sum(
                                 1 for label in item["raw"]
                                 if label in item["scores"] and item["scores"][label] < threshold)
                                 for item in rows))
        report["results"][str(threshold)] = row
        lines.append("%-9.2f %.4f %.4f %.4f %4d %4d %4d %4d" % (
            threshold, row["dev_known"]["f1"], row["dev_known"]["precision"],
            row["dev_known"]["recall"], row["dev_known"]["review_items"],
            row["dev_oov"]["kept_labels"], row["eval_oov"]["kept_labels"],
            row["audit_oov"]["kept_labels"]))
    with open(os.path.join(args.out, "instrument_gate_sweep.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with open(os.path.join(args.out, "instrument_gate_sweep.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
