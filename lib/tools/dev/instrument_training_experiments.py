"""OpenMIC 训练策略候选实验；使用 FSD50K dev 做外部调试，不使用 benchmark v1。"""

import argparse
import csv
import json
import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import train_instruments as training  # noqa: E402

ROOT = os.path.dirname(LIB)
OPENMIC_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")
EXTERNAL_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external")
DEV_DIR = os.path.join(EXTERNAL_DIR, "calibration")
DEFAULT_MODEL = os.path.join(OPENMIC_DIR, "instrument_model.json")
DEV_FEATURES = os.path.join(DEV_DIR, "dev_window_features.json")

CONFIGS = [
    {"name": "baseline_like", "hidden": 32, "input_noise": 0.0,
     "pos_weight_power": 1.0, "l2": 1e-4, "lr": 0.005, "epochs": 20},
    {"name": "noise_power", "hidden": 32, "input_noise": 0.05,
     "pos_weight_power": 0.5, "l2": 1e-4, "lr": 0.005, "epochs": 20},
    {"name": "wide_noise_power", "hidden": 64, "input_noise": 0.05,
     "pos_weight_power": 0.5, "l2": 5e-4, "lr": 0.003, "epochs": 24},
    {"name": "strong_noise", "hidden": 32, "input_noise": 0.10,
     "pos_weight_power": 1.0, "l2": 2e-4, "lr": 0.005, "epochs": 20},
    {"name": "noise_only", "hidden": 32, "input_noise": 0.05,
     "pos_weight_power": 1.0, "l2": 1e-4, "lr": 0.005, "epochs": 20},
]


def load_dev_features(overwrite=False):
    if os.path.isfile(DEV_FEATURES) and not overwrite:
        with open(DEV_FEATURES, encoding="utf-8") as handle:
            return json.load(handle)
    manifest = os.path.join(DEV_DIR, "fsd50k_target_manifest.csv")
    items = []
    with open(manifest, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for index, row in enumerate(rows, start=1):
        audio = os.path.join(DEV_DIR, row.get("audio_expected_path") or "")
        if not os.path.isfile(audio):
            continue
        document = instrument_features.extract_file(audio)
        windows = [window["features"] for window in (document.get("windows") or [])]
        if not windows:
            continue
        expected = sorted(name for name in (row.get("benchmark_classes") or "").split("|") if name)
        items.append({"id": row["item_id"], "expected": expected, "windows": windows})
        if index % 50 == 0 or index == len(rows):
            sys.stderr.write("dev features %d/%d\n" % (index, len(rows)))
            sys.stderr.flush()
    os.makedirs(DEV_DIR, exist_ok=True)
    with open(DEV_FEATURES, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(items, handle, ensure_ascii=False)
        handle.write("\n")
    return items


def evaluate_dev(model, items):
    classes = model["classes"]
    mask = sorted({name for item in items for name in item["expected"] if name in classes})
    mask_index = [(name, classes.index(name)) for name in mask]
    per_class = {name: {"tp": 0, "fp": 0, "fn": 0, "support": 0} for name in mask}
    scores_by_class = {name: [] for name in mask}
    labels_by_class = {name: [] for name in mask}
    predicted_count = 0
    for item in items:
        expected = set(item["expected"])
        windows = item["windows"]
        window_probs = [instrument_model.forward(model, features) for features in windows]
        mean_probs = [sum(values[i] for values in window_probs) / len(window_probs)
                      for i in range(len(classes))]
        predicted = set()
        for name, index in mask_index:
            threshold = max(float(model.get("thresholds", [0.5] * len(classes))[index]), 0.5)
            if mean_probs[index] >= threshold:
                predicted.add(name)
            scores_by_class[name].append(mean_probs[index])
            labels_by_class[name].append(1 if name in expected else 0)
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
    micro_tp = sum(item["tp"] for item in per_class.values())
    micro_fp = sum(item["fp"] for item in per_class.values())
    micro_fn = sum(item["fn"] for item in per_class.values())
    precision = micro_tp / float(micro_tp + micro_fp) if micro_tp + micro_fp else 0.0
    recall = micro_tp / float(micro_tp + micro_fn) if micro_tp + micro_fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    aps = []
    per_class_out = {}
    for name in mask:
        item = per_class[name]
        p = item["tp"] / float(item["tp"] + item["fp"]) if item["tp"] + item["fp"] else 0.0
        r = item["tp"] / float(item["tp"] + item["fn"]) if item["tp"] + item["fn"] else 0.0
        f = 2 * p * r / (p + r) if p + r else 0.0
        ap = training.average_precision(scores_by_class[name], labels_by_class[name])
        if ap is not None:
            aps.append(ap)
        per_class_out[name] = {"support": item["support"], "f1": round(f, 4),
                               "precision": round(p, 4), "recall": round(r, 4),
                               "ap": round(ap, 4) if ap is not None else None}
    return {
        "samples": len(items),
        "micro_f1": round(f1, 4), "micro_precision": round(precision, 4),
        "micro_recall": round(recall, 4),
        "mAP": round(sum(aps) / len(aps), 4) if aps else 0.0,
        "mean_predicted": round(predicted_count / float(len(items)), 4) if items else 0.0,
        "per_class": per_class_out,
    }


def serialize_model(model, classes, mean, std, hidden, thresholds, config, history):
    return {
        "kind": "instrument-model", "version": __version__, "model_type": "mlp",
        "feature_version": instrument_features.FEATURE_VERSION,
        "feature_names": list(instrument_features.FEATURE_NAMES), "classes": classes,
        "hidden": hidden, "feature_mean": mean, "feature_std": std,
        "W1": model["W1"], "b1": model["b1"], "W2": model["W2"], "b2": model["b2"],
        "thresholds": thresholds, "pos_weights": model.get("pos_weights", []),
        "hyperparameters": dict(config, seed=config.get("seed", 42)),
        "history": history,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐训练策略候选实验")
    parser.add_argument("--manifest", default=os.path.join(OPENMIC_DIR, "openmic_manifest.csv"))
    parser.add_argument("--features", default=os.path.join(OPENMIC_DIR, "openmic_features.jsonl"))
    parser.add_argument("--out", default=os.path.join(OPENMIC_DIR, "experiments"))
    parser.add_argument("--config", action="append", default=None,
                        help="只运行指定配置名，可重复")
    parser.add_argument("--epochs", type=int, default=0,
                        help="覆盖所有配置的 epochs（0=使用配置值）")
    parser.add_argument("--dev-limit", type=int, default=0)
    args = parser.parse_args(argv)
    classes, rows = training.load_data(args.manifest, args.features)
    train_rows = [row for row in rows if row["split"] == "train"]
    mean, std = training.normalize_rows(rows, train_rows)
    dev_items = load_dev_features()
    if args.dev_limit:
        dev_items = dev_items[:args.dev_limit]
    configs = CONFIGS
    if args.config:
        wanted = set(args.config)
        configs = [config for config in CONFIGS if config["name"] in wanted]
    if not configs:
        raise SystemExit("没有匹配的实验配置")
    os.makedirs(args.out, exist_ok=True)
    report = {"version": __version__, "dev_samples": len(dev_items), "experiments": []}
    baseline = instrument_model.load(DEFAULT_MODEL)
    report["baseline_dev"] = evaluate_dev(baseline, dev_items)
    report["baseline_openmic"] = baseline.get("metrics", {})
    for config in configs:
        name = config["name"]
        sys.stderr.write("=== %s ===\n" % name)
        sys.stderr.flush()
        epochs = args.epochs or config["epochs"]
        W1, b1, W2, b2, thresholds, pos_weights, history, metrics = training.train(
            rows, classes, hidden=config["hidden"], epochs=epochs,
            lr=config["lr"], l2=config["l2"], seed=42,
            input_noise=config["input_noise"],
            pos_weight_power=config["pos_weight_power"],
            log=lambda message: sys.stderr.write(message + "\n"),
        )
        model = {"classes": classes, "thresholds": thresholds,
                 "W1": W1, "b1": b1, "W2": W2, "b2": b2,
                 "feature_mean": mean, "feature_std": std,
                 "pos_weights": pos_weights}
        report["experiments"].append({
            "name": name, "config": dict(config, epochs=epochs),
            "openmic": metrics, "dev": evaluate_dev(model, dev_items),
            "model": serialize_model(model, classes, mean, std, config["hidden"],
                                     thresholds, config, history),
        })
        with open(os.path.join(args.out, "candidate_%s.json" % name), "w",
                  encoding="utf-8", newline="\n") as handle:
            json.dump(report["experiments"][-1]["model"], handle,
                      ensure_ascii=False, indent=2)
            handle.write("\n")
        with open(os.path.join(args.out, "instrument_training_experiments.json"), "w",
                  encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    text = ["训练策略候选实验", "dev samples=%d" % len(dev_items)]
    text.append("baseline dev micro_f1=%.4f precision=%.4f recall=%.4f mAP=%.4f" % (
        report["baseline_dev"]["micro_f1"], report["baseline_dev"]["micro_precision"],
        report["baseline_dev"]["micro_recall"], report["baseline_dev"]["mAP"]))
    for item in report["experiments"]:
        text.append("%s val_f1=%.4f test_f1=%.4f test_mAP=%.4f dev_f1=%.4f "
                    "dev_precision=%.4f dev_recall=%.4f dev_mAP=%.4f" % (
                        item["name"], item["openmic"]["val"]["micro_f1"],
                        item["openmic"]["test"]["micro_f1"],
                        item["openmic"]["test"]["mAP"],
                        item["dev"]["micro_f1"], item["dev"]["micro_precision"],
                        item["dev"]["micro_recall"], item["dev"]["mAP"]))
    with open(os.path.join(args.out, "instrument_training_experiments.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(text) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
