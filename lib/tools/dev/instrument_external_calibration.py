"""在 FSD50K dev 校准集上拟合温度缩放和每类阈值。"""

import argparse
import csv
import json
import math
import os
import sys
from collections import Counter

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external")
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "instrument_model.json")


def _log(message):
    sys.stderr.write("[%s]\n" % message)
    sys.stderr.flush()


def logit(probability):
    value = max(1e-6, min(1.0 - 1e-6, float(probability)))
    return math.log(value / (1.0 - value))


def sigmoid(value):
    if value >= 0:
        z = math.exp(-min(value, 40.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -40.0))
    return z / (1.0 + z)


def calibrate_probability(probability, temperature):
    return sigmoid(logit(probability) / float(temperature))


def load_dev_manifest(path, audio_root, include_oov=False):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            clip_id = (row.get("item_id") or "").strip()
            if not clip_id:
                continue
            expected = {name for name in (row.get("benchmark_classes") or "").split("|") if name}
            if not include_oov and not expected:
                continue
            audio = os.path.join(audio_root, row.get("audio_expected_path") or "")
            if not os.path.isfile(audio):
                continue
            rows.append({"id": clip_id, "expected": expected, "audio": audio})
    return rows


def build_probability_cache(rows, model, cache_path, overwrite=False):
    if os.path.isfile(cache_path) and not overwrite:
        with open(cache_path, encoding="utf-8") as handle:
            cached = json.load(handle)
        if len(cached.get("items", [])) == len(rows):
            return cached
    items = []
    for index, row in enumerate(rows, start=1):
        document = instrument_features.extract_file(row["audio"])
        windows = document.get("windows") or []
        if not windows:
            probs = [0.0] * len(model["classes"])
        else:
            window_probs = [instrument_model.forward(model, window["features"]) for window in windows]
            probs = [sum(values[i] for values in window_probs) / len(window_probs)
                     for i in range(len(model["classes"]))]
        items.append({"id": row["id"], "expected": sorted(row["expected"]),
                      "probs": [round(value, 6) for value in probs]})
        if index % 50 == 0 or index == len(rows):
            _log("dev 概率 %d/%d" % (index, len(rows)))
    document = {"items": items}
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    with open(cache_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return document


def masked_bce(items, classes, mask_classes, temperature):
    mask = set(mask_classes)
    total = 0.0
    count = 0
    for item in items:
        expected = set(item["expected"]) & mask
        for name in mask:
            index = classes.index(name)
            probability = calibrate_probability(item["probs"][index], temperature)
            target = 1.0 if name in expected else 0.0
            total += -(target * math.log(max(1e-9, probability)) +
                       (1.0 - target) * math.log(max(1e-9, 1.0 - probability)))
            count += 1
    return total / count if count else 0.0


def choose_threshold(items, classes, name, temperature, minimum=0.5, maximum=0.95, step=0.01):
    index = classes.index(name)
    best = None
    for step_index in range(int(round((maximum - minimum) / step)) + 1):
        threshold = minimum + step_index * step
        tp = fp = fn = 0
        for item in items:
            target = name in set(item["expected"])
            probability = calibrate_probability(item["probs"][index], temperature)
            guess = probability >= threshold
            if target and guess:
                tp += 1
            elif guess:
                fp += 1
            elif target:
                fn += 1
        precision = tp / float(tp + fp) if tp + fp else 0.0
        recall = tp / float(tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        candidate = (f1, precision, threshold, recall)
        if best is None or candidate > best:
            best = candidate
    return {
        "threshold": round(best[2], 3),
        "dev_f1": round(best[0], 4),
        "dev_precision": round(best[1], 4),
        "dev_recall": round(best[3], 4),
    }


def score_items(items, classes, mask_classes, thresholds, temperature):
    mask = set(mask_classes)
    per_class = {name: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for name in mask}
    status_counts = Counter()
    predicted_count = 0
    for item in items:
        expected = set(item["expected"]) & mask
        predicted = set()
        for name in mask:
            index = classes.index(name)
            probability = calibrate_probability(item["probs"][index], temperature)
            threshold = thresholds.get(name, 0.5)
            if probability >= threshold:
                predicted.add(name)
        predicted_count += len(predicted)
        for name in mask:
            target = name in expected
            guess = name in predicted
            if target:
                per_class[name]["support"] += 1
            if target and guess:
                per_class[name]["tp"] += 1
            elif guess:
                per_class[name]["fp"] += 1
            elif target:
                per_class[name]["fn"] += 1
    tp = sum(item["tp"] for item in per_class.values())
    fp = sum(item["fp"] for item in per_class.values())
    fn = sum(item["fn"] for item in per_class.values())
    precision = tp / float(tp + fp) if tp + fp else 0.0
    recall = tp / float(tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    rows = {}
    f1s = []
    for name, item in sorted(per_class.items()):
        precision_c = item["tp"] / float(item["tp"] + item["fp"]) if item["tp"] + item["fp"] else 0.0
        recall_c = item["tp"] / float(item["tp"] + item["fn"]) if item["tp"] + item["fn"] else 0.0
        f1_c = 2 * precision_c * recall_c / (precision_c + recall_c) if precision_c + recall_c else 0.0
        if item["support"]:
            f1s.append(f1_c)
        rows[name] = {
            "support": item["support"], "tp": item["tp"], "fp": item["fp"], "fn": item["fn"],
            "precision": round(precision_c, 4), "recall": round(recall_c, 4), "f1": round(f1_c, 4),
        }
    return {
        "micro_precision": round(precision, 4), "micro_recall": round(recall, 4),
        "micro_f1": round(f1, 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "mean_predicted": round(predicted_count / float(len(items)), 4) if items else 0.0,
        "status_counts": dict(status_counts),
        "per_class": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="FSD50K dev 外部校准")
    parser.add_argument("--manifest", default=os.path.join(
        DEFAULT_DIR, "calibration", "fsd50k_target_manifest.csv"))
    parser.add_argument("--audio-root", default=os.path.join(DEFAULT_DIR, "calibration"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=os.path.join(DEFAULT_DIR, "calibration"))
    parser.add_argument("--overwrite-cache", action="store_true")
    parser.add_argument("--include-oov", action="store_true",
                        help="保留覆盖外 dev 样本作为全负样本（旧口径）")
    args = parser.parse_args(argv)
    model = instrument_model.load(args.model)
    classes = model["classes"]
    rows = load_dev_manifest(args.manifest, args.audio_root, include_oov=args.include_oov)
    if not rows:
        raise SystemExit("dev manifest 没有可用音频")
    mask_classes = sorted({name for row in rows for name in row["expected"] if name in classes})
    cache_path = os.path.join(args.out, "dev_probability_cache.json")
    cache = build_probability_cache(rows, model, cache_path, overwrite=args.overwrite_cache)
    items = cache["items"]
    temperatures = [round(0.5 + index * 0.05, 2) for index in range(91)]
    bce_scores = [(masked_bce(items, classes, mask_classes, temperature), temperature)
                  for temperature in temperatures]
    best_bce, temperature = min(bce_scores)
    thresholds = {}
    threshold_details = {}
    for name in mask_classes:
        detail = choose_threshold(items, classes, name, temperature)
        thresholds[name] = detail["threshold"]
        threshold_details[name] = detail
    base_thresholds = {name: max(float(model.get("thresholds", [0.5] * len(classes))[classes.index(name)]),
                                0.5) for name in mask_classes}
    report = {
        "version": __version__,
        "model": args.model,
        "samples": len(items),
        "classes": classes,
        "mask_classes": mask_classes,
        "temperature": temperature,
        "temperature_grid_bce": round(best_bce, 6),
        "thresholds": thresholds,
        "base_thresholds": base_thresholds,
        "threshold_details": threshold_details,
        "dev_baseline": score_items(items, classes, mask_classes, base_thresholds, 1.0),
        "dev_calibrated": score_items(items, classes, mask_classes, thresholds, temperature),
        "notes": [
            "温度与阈值仅在 FSD50K dev 上拟合；benchmark v1 (eval) 保持冻结",
            "FSD dev 仅覆盖当前 20 类中的可映射类别；其他类别保持原阈值",
            "Slakh/Slakh2100 不参与本次温度与阈值拟合",
        ],
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "calibration_v1.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    text = [
        "FSD50K dev 外部校准",
        "samples=%d classes=%d temperature=%.2f mask=%s" % (
            len(items), len(classes), temperature, ",".join(mask_classes)),
        "baseline dev micro_f1=%.4f precision=%.4f recall=%.4f mean_predicted=%.2f" % (
            report["dev_baseline"]["micro_f1"], report["dev_baseline"]["micro_precision"],
            report["dev_baseline"]["micro_recall"], report["dev_baseline"]["mean_predicted"]),
        "calibrated dev micro_f1=%.4f precision=%.4f recall=%.4f mean_predicted=%.2f" % (
            report["dev_calibrated"]["micro_f1"], report["dev_calibrated"]["micro_precision"],
            report["dev_calibrated"]["micro_recall"], report["dev_calibrated"]["mean_predicted"]),
        "",
        "thresholds:",
    ]
    for name in mask_classes:
        detail = threshold_details[name]
        text.append("  %-18s threshold=%.3f dev_f1=%.3f precision=%.3f recall=%.3f" % (
            name, detail["threshold"], detail["dev_f1"], detail["dev_precision"], detail["dev_recall"]))
    with open(os.path.join(args.out, "calibration_v1.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(text) + "\n")
    _log("写入 %s" % os.path.join(args.out, "calibration_v1.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
