"""器乐开放集拒识原型：覆盖内 dev vs 覆盖外 dev 的未知分数比较。"""

import argparse
import csv
import json
import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features_v3  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import train_instruments as training  # noqa: E402

ROOT = os.path.dirname(LIB)
EXTERNAL = os.path.join(ROOT, "data", "open_datasets", "instrument_external")
DEV_DIR = os.path.join(EXTERNAL, "calibration")
DEV_MANIFEST = os.path.join(DEV_DIR, "fsd50k_target_manifest.csv")
DEV_KNOWN_CACHE = os.path.join(DEV_DIR, "dev_window_features_v3.json")
DEV_OOV_CACHE = os.path.join(DEV_DIR, "dev_oov_features_v3.json")
EVAL_MANIFEST = os.path.join(EXTERNAL, "fsd50k_target_manifest.csv")
EVAL_OOV_CACHE = os.path.join(EXTERNAL, "eval_oov_features_v3.json")
OPENMIC_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")
V3_MODEL = os.path.join(OPENMIC_DIR, "experiments", "v3_model", "instrument_model.json")


def _log(message):
    sys.stderr.write("[%s]\n" % message)
    sys.stderr.flush()


def extract_oov_features(manifest_path, audio_root, prefix, cache_path):
    if os.path.isfile(cache_path):
        with open(cache_path, encoding="utf-8") as handle:
            return json.load(handle)
    rows = list(csv.DictReader(open(manifest_path, encoding="utf-8-sig", newline="")))
    items = []
    for index, row in enumerate(rows, start=1):
        if row.get("benchmark_classes"):
            continue
        clip_id = row["item_id"]
        audio = os.path.join(audio_root, prefix, clip_id + ".wav")
        if not os.path.isfile(audio):
            continue
        document = features_v3.extract_file_v3(audio)
        windows = [window["features"] for window in (document.get("windows") or [])]
        if windows:
            items.append({"id": clip_id, "expected": [], "windows": windows})
        if index % 25 == 0:
            _log("OOV 特征 %s %d/%d" % (prefix, index, len(rows)))
    with open(cache_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(items, handle, ensure_ascii=False)
        handle.write("\n")
    return items


def mean_vector(item):
    windows = item["windows"]
    return [sum(window[i] for window in windows) / float(len(windows))
            for i in range(len(windows[0]))]


def auc(scores, labels):
    pairs = sorted(zip(scores, labels))
    n1 = sum(labels)
    n0 = len(labels) - n1
    rank_sum = 0.0
    index = 0
    while index < len(pairs):
        end = index
        while end < len(pairs) and pairs[end][0] == pairs[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        for k in range(index, end):
            rank_sum += average_rank * pairs[k][1]
        index = end
    return ((rank_sum - n1 * (n1 + 1) / 2.0) / float(n1 * n0)) if n1 and n0 else 0.5


def build_scores(items, model, train_reference, means, stds):
    classes = model["classes"]
    reference = train_reference["samples"]
    centroids = train_reference["centroids"]
    result = []
    for item in items:
        raw = mean_vector(item)
        vector = [max(-8.0, min(8.0, (raw[i] - means[i]) / stds[i]))
                  for i in range(len(raw))]
        windows = item["windows"]
        window_probs = [instrument_model.forward(model, window) for window in windows]
        probs = [sum(values[i] for values in window_probs) / len(window_probs)
                 for i in range(len(classes))]
        top = sorted(probs, reverse=True)
        entropy = -sum(p * math.log(max(1e-12, p)) for p in probs) / math.log(len(probs))
        nn = min(math.sqrt(sum((vector[j] - sample[j]) ** 2 for j in range(len(vector))))
                 for sample in reference)
        centroid = min(math.sqrt(sum((vector[j] - center[j]) ** 2 for j in range(len(vector))))
                       for center in centroids)
        result.append({
            "id": item["id"], "oov": not bool(item.get("expected")),
            "max_prob": round(top[0], 4),
            "entropy": round(entropy, 4),
            "margin": round(top[0] - top[1], 4),
            "nn_distance": round(nn, 4),
            "centroid_distance": round(centroid, 4),
        })
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐开放集拒识原型")
    parser.add_argument("--model", default=V3_MODEL)
    parser.add_argument("--out", default=DEV_DIR)
    parser.add_argument("--reference-size", type=int, default=1200)
    args = parser.parse_args(argv)
    model = instrument_model.load(args.model)
    known = json.load(open(DEV_KNOWN_CACHE, encoding="utf-8"))
    oov = extract_oov_features(DEV_MANIFEST, DEV_DIR, "dev", DEV_OOV_CACHE)
    classes, rows = training.load_data(
        os.path.join(OPENMIC_DIR, "openmic_manifest.csv"),
        os.path.join(OPENMIC_DIR, "openmic_features_v3.jsonl"),
        feature_names=features_v3.FEATURE_NAMES)
    train_rows = [row for row in rows if row["split"] == "train"]
    means, stds = training.normalize_rows(rows, train_rows)
    train_norm = train_rows
    step = max(1, len(train_norm) // max(1, args.reference_size))
    samples = [row["xn"] for row in train_norm[::step]][:args.reference_size]
    centroids = []
    for index in range(len(classes)):
        positives = [row["xn"] for row in train_norm if row["mask"][index] and row["y"][index]]
        if positives:
            centroids.append([sum(vector[j] for vector in positives) / len(positives)
                              for j in range(len(positives[0]))])
    scores = build_scores(known + oov, model, {"samples": samples, "centroids": centroids},
                          means, stds)
    scored_known = [item for item in scores if not item["oov"]]
    scored_oov = [item for item in scores if item["oov"]]
    report = {
        "version": __version__, "model": args.model,
        "known": len(scored_known), "oov": len(scored_oov),
        "auc": {},
        "thresholds": {},
    }
    for field in ("max_prob", "entropy", "margin", "nn_distance", "centroid_distance"):
        all_scores = [item[field] for item in scores]
        all_labels = [1 if item["oov"] else 0 for item in scores]
        report["auc"][field] = round(auc(all_scores, all_labels), 4)
        known_values = sorted(item[field] for item in scored_known)
        cutoff = known_values[int(0.95 * (len(known_values) - 1))]
        rejected_known = sum(1 for value in known_values if value >= cutoff) / len(known_values)
        rejected_oov = sum(1 for item in scored_oov if item[field] >= cutoff) / len(scored_oov)
        report["thresholds"][field] = {
            "cutoff": round(cutoff, 4), "known_reject_rate": round(rejected_known, 4),
            "oov_reject_rate": round(rejected_oov, 4),
        }
    with open(os.path.join(args.out, "instrument_rejection_v0.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    text = ["器乐开放集拒识原型 v0",
            "known=%d oov=%d" % (len(scored_known), len(scored_oov))]
    for field in report["auc"]:
        text.append("%-18s AUC=%.3f" % (field, report["auc"][field]))
    with open(os.path.join(args.out, "instrument_rejection_v0.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(text) + "\n")
    print("\n".join(text))
    return 0


if __name__ == "__main__":
    sys.exit(main())
