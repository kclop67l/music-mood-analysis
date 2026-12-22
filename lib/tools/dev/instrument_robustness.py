"""器乐模型校准、拒识与描述轴增益审计。"""

import argparse
import json
import math
import os
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import train_instruments  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def _logit(prob):
    prob = max(1e-7, min(1.0 - 1e-7, float(prob)))
    return math.log(prob / (1.0 - prob))


def _sigmoid(value):
    if value >= 0:
        return 1.0 / (1.0 + math.exp(-min(value, 40.0)))
    z = math.exp(max(value, -40.0))
    return z / (1.0 + z)


def observed_pairs(rows, probs, classes):
    pairs = []
    per_class = {name: [] for name in classes}
    for row, prob_row in zip(rows, probs):
        for index, name in enumerate(classes):
            if row["mask"][index]:
                pair = (float(prob_row[index]), int(row["y"][index]))
                pairs.append(pair)
                per_class[name].append(pair)
    return pairs, per_class


def calibration(pairs, bins=10):
    if not pairs:
        return {"n": 0, "ece": 0.0, "brier": 0.0, "avg_confidence": 0.0,
                "accuracy": 0.0}
    total = float(len(pairs))
    brier = sum((prob - label) ** 2 for prob, label in pairs) / total
    buckets = []
    for index in range(bins):
        low = index / float(bins)
        high = (index + 1) / float(bins)
        part = [(prob, label) for prob, label in pairs
                if (low <= prob < high) or (index == bins - 1 and prob >= high)]
        if part:
            avg_conf = sum(prob for prob, _label in part) / len(part)
            accuracy = sum(label for _prob, label in part) / float(len(part))
            buckets.append({
                "low": round(low, 2), "high": round(high, 2),
                "n": len(part), "avg_confidence": round(avg_conf, 4),
                "accuracy": round(accuracy, 4),
                "gap": round(abs(avg_conf - accuracy), 4),
            })
    ece = sum(item["n"] * item["gap"] for item in buckets) / total
    return {
        "n": len(pairs),
        "ece": round(ece, 4),
        "brier": round(brier, 4),
        "avg_confidence": round(sum(prob for prob, _label in pairs) / total, 4),
        "accuracy": round(sum(label for _prob, label in pairs) / total, 4),
        "bins": buckets,
    }


def fit_temperature(rows, probs, classes):
    logits = [[_logit(value) for value in prob_row] for prob_row in probs]
    positives = sum(1 for row in rows for index in range(len(classes))
                    if row["mask"][index] and row["y"][index])
    negatives = sum(1 for row in rows for index in range(len(classes))
                    if row["mask"][index] and not row["y"][index])
    if not positives or not negatives:
        return 1.0
    best_temp = 1.0
    best_loss = None
    for step in range(10, 61):
        temperature = step / 20.0
        loss = 0.0
        for row, logit_row in zip(rows, logits):
            for index in range(len(classes)):
                if not row["mask"][index]:
                    continue
                prob = _sigmoid(logit_row[index] / temperature)
                prob = max(1e-9, min(1.0 - 1e-9, prob))
                if row["y"][index]:
                    loss -= math.log(prob)
                else:
                    loss -= math.log(1.0 - prob)
        if best_loss is None or loss < best_loss:
            best_loss = loss
            best_temp = temperature
    return best_temp


def apply_temperature(probs, temperature):
    return [[_sigmoid(_logit(value) / temperature) for value in row]
            for row in probs]


def abstention(rows, probs, classes, thresholds, levels=(0.5, 0.7, 0.8, 0.9)):
    result = []
    for level in levels:
        selected = [index for index, prob_row in enumerate(probs)
                    if max(prob_row) >= level]
        tp = fp = fn = 0
        for index in selected:
            row = rows[index]
            for k in range(len(classes)):
                if not row["mask"][k]:
                    continue
                pred = 1 if probs[index][k] >= thresholds[k] else 0
                if pred and row["y"][k]:
                    tp += 1
                elif pred:
                    fp += 1
                elif row["y"][k]:
                    fn += 1
        precision = tp / float(tp + fp) if tp + fp else 0.0
        recall = tp / float(tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        result.append({
            "confidence_level": level,
            "coverage": round(len(selected) / float(len(rows)), 4),
            "samples": len(selected),
            "micro_precision": round(precision, 4),
            "micro_recall": round(recall, 4),
            "micro_f1": round(f1, 4),
        })
    return result


def augment_descriptor_rows(rows):
    augmented = []
    for row in rows:
        new_row = dict(row)
        new_row["x"] = list(row["x"]) + instrument_features.descriptor_axes_from_vector(row["x"])
        augmented.append(new_row)
    return augmented


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐模型校准/拒识/描述轴审计")
    parser.add_argument("--manifest", default=os.path.join(DEFAULT_DIR, "openmic_manifest.csv"))
    parser.add_argument("--features", default=os.path.join(DEFAULT_DIR, "openmic_features.jsonl"))
    parser.add_argument("--model", default=os.path.join(DEFAULT_DIR, "instrument_model.json"))
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--hidden", type=int, default=32)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--skip-descriptor", action="store_true")
    args = parser.parse_args(argv)
    classes, rows = train_instruments.load_data(args.manifest, args.features, args.limit)
    train_rows = [row for row in rows if row["split"] == "train"]
    val_rows = [row for row in rows if row["split"] == "val"]
    test_rows = [row for row in rows if row["split"] == "test"]
    train_instruments.normalize_rows(rows, train_rows)
    with open(args.model, encoding="utf-8") as handle:
        saved = json.load(handle)
    W1, b1, W2, b2 = saved["W1"], saved["b1"], saved["W2"], saved["b2"]
    thresholds = saved["thresholds"]
    val_metrics, val_probs = train_instruments.evaluate(
        val_rows, W1, b1, W2, b2, classes, thresholds)
    test_metrics, test_probs = train_instruments.evaluate(
        test_rows, W1, b1, W2, b2, classes, thresholds)
    val_pairs, val_per_class = observed_pairs(val_rows, val_probs, classes)
    test_pairs, test_per_class = observed_pairs(test_rows, test_probs, classes)
    calibration_report = {
        "val": calibration(val_pairs),
        "test": calibration(test_pairs),
        "val_per_class": {name: calibration(pairs) for name, pairs in val_per_class.items()},
        "test_per_class": {name: calibration(pairs) for name, pairs in test_per_class.items()},
        "calibration_method": "temperature scaling (fit on val, evaluated on test)",
    }
    temperature = fit_temperature(val_rows, val_probs, classes)
    calibrated_val_probs = apply_temperature(val_probs, temperature)
    calibrated_test_probs = apply_temperature(test_probs, temperature)
    calibration_report["temperature"] = temperature
    calibration_report["val_after_temperature"] = calibration(
        observed_pairs(val_rows, calibrated_val_probs, classes)[0])
    calibration_report["test_after_temperature"] = calibration(
        observed_pairs(test_rows, calibrated_test_probs, classes)[0])
    report = {
        "version": __version__,
        "model": args.model,
        "metrics": {"val": val_metrics, "test": test_metrics},
        "calibration": calibration_report,
        "abstention": {
            "val": abstention(val_rows, val_probs, classes, thresholds),
            "test": abstention(test_rows, test_probs, classes, thresholds),
        },
        "notes": [
            "OpenMIC 10 秒片段不支持窗口支持率/段落一致性评估；需要在长音频与外部域上另测",
            "温度缩放仅用于校准诊断，尚未改变生产阈值",
            "描述轴实验追加了 mood.descriptors 的六条音色轴（0~1）",
        ],
    }
    if not args.skip_descriptor:
        _log("开始描述轴增益实验")
        descriptor_rows = augment_descriptor_rows(rows)
        descriptor_train = [row for row in descriptor_rows if row["split"] == "train"]
        train_instruments.normalize_rows(descriptor_rows, descriptor_train)
        descriptor_result = train_instruments.train(
            descriptor_rows, classes, hidden=args.hidden, epochs=args.epochs,
            batch_size=64, lr=0.005, l2=1e-4, seed=42,
            log=lambda message: _log(message))
        descriptor_metrics = descriptor_result[-1]
        report["descriptor_experiment"] = {
            "feature_names": list(instrument_features.FEATURE_NAMES) +
                             list(instrument_features.DESCRIPTOR_AXES),
            "metrics": descriptor_metrics,
        }
    os.makedirs(args.out, exist_ok=True)
    json_path = os.path.join(args.out, "instrument_robustness.json")
    with open(json_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐模型稳健性审计", ""]
    for split in ("val", "test"):
        m = report["metrics"][split]
        c = report["calibration"][split]
        lines.append("[%s] n=%s micro_f1=%.4f macro_f1=%.4f mAP=%.4f ECE=%.4f Brier=%.4f conf=%.4f acc=%.4f" % (
            split, m["n"], m["micro_f1"], m["macro_f1"], m["mAP"],
            c["ece"], c["brier"], c["avg_confidence"], c["accuracy"]))
    lines.append("temperature=%.2f; test ECE after=%.4f Brier after=%.4f" % (
        temperature, calibration_report["test_after_temperature"]["ece"],
        calibration_report["test_after_temperature"]["brier"]))
    if "descriptor_experiment" in report:
        d = report["descriptor_experiment"]["metrics"]
        lines.append("[descriptor +6] val micro_f1=%.4f macro_f1=%.4f mAP=%.4f; "
                     "test micro_f1=%.4f macro_f1=%.4f mAP=%.4f" % (
                         d["val"]["micro_f1"], d["val"]["macro_f1"], d["val"]["mAP"],
                         d["test"]["micro_f1"], d["test"]["macro_f1"], d["test"]["mAP"]))
    with open(os.path.join(args.out, "instrument_robustness.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % json_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
