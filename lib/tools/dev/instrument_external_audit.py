"""器乐模型外部域（MTG 弱标签）与长音频窗口一致性审计。"""

import argparse
import csv
import json
import os
import random
import re
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import inference as instrument_inference  # noqa: E402
from mood.audio_features import read_audio  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_META = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_meta",
                            "raw_30s_cleantags_50artists.tsv")
DEFAULT_AUDIO = r"D:\训练样本\MTG训练集"
DEFAULT_OUT = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")
TAG_MAP = {
    "piano": "piano", "synthesizer": "synthesizer", "drums": "drums",
    "bass": "bass", "guitar": "guitar", "electricguitar": "guitar",
    "acousticguitar": "guitar", "classicalguitar": "guitar",
    "violin": "violin", "cello": "cello", "voice": "voice",
    "flute": "flute", "trumpet": "trumpet", "saxophone": "saxophone",
    "trombone": "trombone", "clarinet": "clarinet", "accordion": "accordion",
    "ukulele": "ukulele", "organ": "organ", "pipeorgan": "organ",
}


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def load_tag_map(meta_path):
    tags = {}
    with open(meta_path, encoding="utf-8", newline="") as handle:
        reader = csv.reader(handle, delimiter="\t")
        for row in reader:
            if not row or row[0] == "TRACK_ID":
                continue
            mapped = set()
            for cell in row[5:]:
                for tag in cell.split(","):
                    if tag.startswith("instrument---"):
                        mapped_tag = TAG_MAP.get(tag.split("---")[-1])
                        if mapped_tag:
                            mapped.add(mapped_tag)
            if mapped:
                tags[row[0]] = mapped
    return tags


def load_audio_index(audio_dir):
    index = {}
    for name in os.listdir(audio_dir):
        if not name.lower().endswith(".mp3"):
            continue
        match = re.search(r"\[(track_\d+)\]", name)
        if match:
            index[match.group(1)] = os.path.join(audio_dir, name)
    return index


def _set_metrics(predicted, expected):
    tp = len(predicted & expected)
    fp = len(predicted - expected)
    fn = len(expected - predicted)
    precision = tp / float(tp + fp) if tp + fp else 0.0
    recall = tp / float(tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐外部域与长音频一致性审计")
    parser.add_argument("--meta", default=DEFAULT_META)
    parser.add_argument("--audio-dir", default=DEFAULT_AUDIO)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=120)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--min-confidence", type=float, default=0.5)
    parser.add_argument("--min-window-support", type=float, default=0.5)
    args = parser.parse_args(argv)
    tags = load_tag_map(args.meta)
    audio_index = load_audio_index(args.audio_dir)
    candidates = sorted(track_id for track_id in tags if track_id in audio_index)
    rng = random.Random(args.seed)
    selected = sorted(rng.sample(candidates, min(args.limit, len(candidates))))
    _log("外部域候选=%d，选取=%d" % (len(candidates), len(selected)))
    detail = []
    positive_total = positive_hit = 0
    weak_tp = weak_fp = weak_fn = 0
    jaccards = []
    global_ratios = []
    union_ratios = []
    predicted_count = []
    window_counts = []
    for position, track_id in enumerate(selected, start=1):
        path = audio_index[track_id]
        try:
            source = read_audio(path)
            result = instrument_inference.analyze_audio(
                path, end=args.seconds, aggregate="mean",
                min_confidence=args.min_confidence, top_k=5,
                include_windows=True, source=source,
                window_seconds=10.0, hop_seconds=5.0,
                min_window_support=args.min_window_support)
        except Exception as exc:
            _log("跳过 %s: %s" % (track_id, exc))
            continue
        predicted = {item["name"] for item in result.get("instruments", [])}
        expected = tags.get(track_id, set())
        positive_total += len(expected)
        positive_hit += len(predicted & expected)
        is_inter = predicted & expected
        weak_tp += len(is_inter)
        weak_fp += len(predicted - expected)
        weak_fn += len(expected - predicted)
        windows = result.get("windows") or []
        window_sets = [{item["name"] for item in window.get("instruments", [])}
                       for window in windows]
        union = set().union(*window_sets) if window_sets else set()
        jaccard = len(predicted & union) / float(len(predicted | union)) if predicted | union else 1.0
        global_ratio = len(predicted & union) / float(len(predicted)) if predicted else 1.0
        union_ratio = len(predicted & union) / float(len(union)) if union else 1.0
        jaccards.append(jaccard)
        global_ratios.append(global_ratio)
        union_ratios.append(union_ratio)
        predicted_count.append(len(predicted))
        window_counts.append(len(windows))
        detail.append({
            "track_id": track_id, "path": path,
            "weak_positive_tags": sorted(expected),
            "predicted": sorted(predicted),
            "status": result.get("status"),
            "uncertain": [item.get("name") for item in result.get("uncertain", [])],
            "positive_hit": len(is_inter),
            "window_count": len(windows),
            "global_vs_window_jaccard": round(jaccard, 4),
            "global_in_windows": round(global_ratio, 4),
        })
        if position % 10 == 0 or position == len(selected):
            _log("进度 %d/%d" % (position, len(selected)))
    evaluated = len(detail)
    if not evaluated:
        _log("没有可用外部样本")
        return 2
    weak_precision = weak_tp / float(weak_tp + weak_fp) if weak_tp + weak_fp else 0.0
    weak_recall = weak_tp / float(weak_tp + weak_fn) if weak_tp + weak_fn else 0.0
    weak_f1 = (2 * weak_precision * weak_recall / (weak_precision + weak_recall)
               if weak_precision + weak_recall else 0.0)
    status_counts = {}
    for item in detail:
        status = item.get("status") or "unknown"
        status_counts[status] = status_counts.get(status, 0) + 1
    report = {
        "version": __version__,
        "dataset": "MTG-Jamendo local audio subset with uploader instrument tags",
        "label_warning": "MTG instrument tags are weak uploader labels; absent tags are treated as weak negatives for this diagnostic only",
        "evaluated": evaluated,
        "seconds_per_track": args.seconds,
        "min_window_support": args.min_window_support,
        "status_counts": status_counts,
        "tag_map": TAG_MAP,
        "external": {
            "tagged_positive_total": positive_total,
            "tagged_positive_hit": positive_hit,
            "positive_recall": round(positive_hit / float(positive_total), 4) if positive_total else 0.0,
            "weak_micro_precision": round(weak_precision, 4),
            "weak_micro_recall": round(weak_recall, 4),
            "weak_micro_f1": round(weak_f1, 4),
            "mean_predicted_instruments": round(sum(predicted_count) / float(evaluated), 4),
        },
        "consistency": {
            "mean_global_vs_windows_jaccard": round(sum(jaccards) / evaluated, 4),
            "mean_global_in_windows": round(sum(global_ratios) / evaluated, 4),
            "mean_windows_in_global": round(sum(union_ratios) / evaluated, 4),
            "mean_window_count": round(sum(window_counts) / float(evaluated), 4),
        },
        "details": detail,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_external_audit.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐外部域与长音频一致性审计", ""]
    lines.append("dataset=MTG weak instrument tags; evaluated=%d; seconds=%.1f" % (
        evaluated, args.seconds))
    lines.append("weak labels: positive_recall=%.4f weak_micro_precision=%.4f "
                 "weak_micro_recall=%.4f weak_micro_f1=%.4f mean_predicted=%.2f" % (
                     report["external"]["positive_recall"],
                     report["external"]["weak_micro_precision"],
                     report["external"]["weak_micro_recall"],
                     report["external"]["weak_micro_f1"],
                     report["external"]["mean_predicted_instruments"]))
    lines.append("consistency: global_vs_windows_jaccard=%.4f global_in_windows=%.4f "
                 "windows_in_global=%.4f" % (
                     report["consistency"]["mean_global_vs_windows_jaccard"],
                     report["consistency"]["mean_global_in_windows"],
                     report["consistency"]["mean_windows_in_global"]))
    with open(os.path.join(args.out, "instrument_external_audit.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % os.path.join(args.out, "instrument_external_audit.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
