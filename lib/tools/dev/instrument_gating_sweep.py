"""器乐识别的置信度/窗口支持率多档位扫描。"""

import argparse
import csv
import json
import os
import random
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.audio_features import read_audio  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import instrument_external_audit, train_instruments  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def _parse_levels(value):
    return [float(item) for item in value.replace(" ", ",").split(",") if item]


def _mean_probs(window_probs):
    return [sum(probs[k] for probs in window_probs) / len(window_probs)
            for k in range(len(window_probs[0]))]


def _predictions(prob_rows, class_thresholds, min_confidence, min_support, top_k=5):
    mean = _mean_probs(prob_rows)
    effective = [max(class_thresholds[k], min_confidence)
                 for k in range(len(class_thresholds))]
    items = []
    for k, threshold in enumerate(effective):
        if mean[k] < threshold:
            continue
        support = sum(1 for probs in prob_rows if probs[k] >= threshold) / float(len(prob_rows))
        if support >= min_support:
            items.append((mean[k], k))
    items.sort(key=lambda pair: (-pair[0], pair[1]))
    selected = {pair[1] for pair in items[:top_k]}
    union = set()
    for probs in prob_rows:
        window_hits = [(probs[k], k) for k, threshold in enumerate(effective)
                       if probs[k] >= threshold]
        window_hits.sort(key=lambda pair: (-pair[0], pair[1]))
        union.update(k for _value, k in window_hits[:top_k])
    return selected, union


def openmic_sweep(classes, rows, model, levels):
    train_rows = [row for row in rows if row["split"] == "train"]
    train_instruments.normalize_rows(rows, train_rows)
    val_rows = [row for row in rows if row["split"] == "val"]
    test_rows = [row for row in rows if row["split"] == "test"]
    results = []
    for level in levels:
        thresholds = [max(value, level) for value in model["thresholds"]]
        val_metrics, _ = train_instruments.evaluate(
            val_rows, model["W1"], model["b1"], model["W2"], model["b2"],
            classes, thresholds)
        test_metrics, _ = train_instruments.evaluate(
            test_rows, model["W1"], model["b1"], model["W2"], model["b2"],
            classes, thresholds)
        results.append({
            "min_confidence": level,
            "val": {key: val_metrics[key] for key in (
                "micro_f1", "micro_precision", "micro_recall", "macro_f1", "mAP")},
            "test": {key: test_metrics[key] for key in (
                "micro_f1", "micro_precision", "micro_recall", "macro_f1", "mAP")},
        })
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐置信度/窗口支持率扫描")
    parser.add_argument("--manifest", default=os.path.join(DEFAULT_DIR, "openmic_manifest.csv"))
    parser.add_argument("--features", default=os.path.join(DEFAULT_DIR, "openmic_features.jsonl"))
    parser.add_argument("--model", default=os.path.join(DEFAULT_DIR, "instrument_model.json"))
    parser.add_argument("--meta", default=instrument_external_audit.DEFAULT_META)
    parser.add_argument("--audio-dir", default=instrument_external_audit.DEFAULT_AUDIO)
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--limit", type=int, default=120)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--confidence-levels", default="0.3,0.4,0.5,0.6,0.7,0.8")
    parser.add_argument("--support-levels", default="0.3,0.5,0.7,0.8,0.9")
    args = parser.parse_args(argv)
    classes, rows = train_instruments.load_data(args.manifest, args.features)
    with open(args.model, encoding="utf-8") as handle:
        model = json.load(handle)
    confidence_levels = _parse_levels(args.confidence_levels)
    support_levels = _parse_levels(args.support_levels)
    report = {
        "version": __version__,
        "openmic": openmic_sweep(classes, rows, model, confidence_levels),
        "mtg": None,
    }
    tags = instrument_external_audit.load_tag_map(args.meta)
    audio_index = instrument_external_audit.load_audio_index(args.audio_dir)
    candidates = sorted(track_id for track_id in tags if track_id in audio_index)
    selected_tracks = sorted(random.Random(args.seed).sample(
        candidates, min(args.limit, len(candidates))))
    os.makedirs(args.out, exist_ok=True)
    cache_path = os.path.join(args.out, "instrument_gating_cache.jsonl")
    cache = {}
    if os.path.isfile(cache_path):
        with open(cache_path, encoding="utf-8") as handle:
            for line in handle:
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if item.get("seconds") == args.seconds and item.get("windows"):
                    cache[item["track_id"]] = item["windows"]
    grid = {}
    for confidence in confidence_levels:
        for support in support_levels:
            grid[(confidence, support)] = {
                "tp": 0, "fp": 0, "fn": 0, "positive_total": 0,
                "positive_hit": 0, "predicted": 0,
                "jaccard_sum": 0.0,
            }
    _log("MTG 扫描：候选=%d 选中=%d 缓存=%d" % (
        len(candidates), len(selected_tracks), len(cache)))
    for position, track_id in enumerate(selected_tracks, start=1):
        if track_id in cache:
            prob_rows = cache[track_id]
        else:
            path = audio_index[track_id]
            try:
                source = read_audio(path)
                feature_document = instrument_features.extract_file(
                    path, window_seconds=10.0, hop_seconds=5.0,
                    end=args.seconds, source=source)
                prob_rows = [instrument_model.forward(model, window["features"])
                             for window in feature_document["windows"]]
                cache[track_id] = prob_rows
                with open(cache_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps({"track_id": track_id, "seconds": args.seconds,
                                             "windows": prob_rows}, ensure_ascii=False) + "\n")
            except Exception as exc:
                _log("跳过 %s: %s" % (track_id, exc))
                continue
        expected = tags.get(track_id, set())
        expected_indices = {classes.index(name) for name in expected if name in classes}
        if not prob_rows:
            continue
        for confidence in confidence_levels:
            for support in support_levels:
                predicted, union = _predictions(
                    prob_rows, model["thresholds"], confidence, support)
                key = (confidence, support)
                bucket = grid[key]
                tp = len(predicted & expected_indices)
                fp = len(predicted - expected_indices)
                fn = len(expected_indices - predicted)
                bucket["tp"] += tp
                bucket["fp"] += fp
                bucket["fn"] += fn
                bucket["positive_total"] += len(expected_indices)
                bucket["positive_hit"] += tp
                bucket["predicted"] += len(predicted)
                bucket["jaccard_sum"] += (
                    len(predicted & union) / float(len(predicted | union))
                    if predicted | union else 1.0)
        if position % 20 == 0 or position == len(selected_tracks):
            _log("进度 %d/%d" % (position, len(selected_tracks)))
    evaluated = len([track_id for track_id in selected_tracks if track_id in cache])
    mtg_results = []
    for confidence in confidence_levels:
        for support in support_levels:
            bucket = grid[(confidence, support)]
            precision = bucket["tp"] / float(bucket["tp"] + bucket["fp"]) if bucket["tp"] + bucket["fp"] else 0.0
            recall = bucket["tp"] / float(bucket["tp"] + bucket["fn"]) if bucket["tp"] + bucket["fn"] else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            mtg_results.append({
                "min_confidence": confidence, "min_window_support": support,
                "weak_micro_precision": round(precision, 4),
                "weak_micro_recall": round(recall, 4),
                "weak_micro_f1": round(f1, 4),
                "positive_recall": round(bucket["positive_hit"] / float(bucket["positive_total"]), 4)
                if bucket["positive_total"] else 0.0,
                "mean_predicted": round(bucket["predicted"] / float(evaluated), 4),
                "mean_jaccard": round(bucket["jaccard_sum"] / float(evaluated), 4),
            })
    report["mtg"] = {"evaluated": evaluated, "grid": mtg_results}
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_gating_sweep.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐置信度 / 窗口支持率扫描", ""]
    lines.append("OpenMIC test:")
    for item in report["openmic"]:
        m = item["test"]
        lines.append("  min_conf=%.1f micro_f1=%.4f precision=%.4f recall=%.4f macro_f1=%.4f mAP=%.4f" % (
            item["min_confidence"], m["micro_f1"], m["micro_precision"],
            m["micro_recall"], m["macro_f1"], m["mAP"]))
    lines.append("MTG weak labels (%d tracks, %.0fs):" % (evaluated, args.seconds))
    for item in mtg_results:
        lines.append("  conf=%.1f support=%.1f weak_f1=%.4f precision=%.4f recall=%.4f "
                     "mean_pred=%.2f jaccard=%.4f" % (
                         item["min_confidence"], item["min_window_support"],
                         item["weak_micro_f1"], item["weak_micro_precision"],
                         item["weak_micro_recall"], item["mean_predicted"],
                         item["mean_jaccard"]))
    with open(os.path.join(args.out, "instrument_gating_sweep.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % os.path.join(args.out, "instrument_gating_sweep.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
