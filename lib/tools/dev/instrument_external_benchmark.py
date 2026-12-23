"""FSD50K / Slakh2100 外部 benchmark 评估。"""

import argparse
import collections
import csv
import io
import json
import os
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import inference as instrument_inference  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import instrument_external_subset as subset  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external")
FSD_CLASSES = None  # populated from labels
SLAAKH_CLASSES = (
    "piano", "mallet_percussion", "organ", "accordion", "guitar", "bass",
    "violin", "viola", "cello", "doublebass", "harp", "voice", "trumpet",
    "trombone", "saxophone", "oboe", "clarinet", "flute", "synthesizer",
    "banjo", "drums", "cymbals", "mandolin", "ukulele",
)


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def _read_vlq(data, pos):
    value = 0
    while pos < len(data):
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            break
    return value, pos


def midi_programs(path):
    """读取 SMF 中每个有音符通道的 program number。"""
    with open(path, "rb") as handle:
        data = handle.read()
    if data[:4] != b"MThd":
        return {}
    pos = 4
    if pos + 4 > len(data):
        return {}
    header_length = int.from_bytes(data[pos:pos + 4], "big")
    pos += 4 + header_length
    program_sets = collections.defaultdict(set)
    notes = set()
    while pos + 8 <= len(data):
        if data[pos:pos + 4] != b"MTrk":
            pos += 1
            continue
        length = int.from_bytes(data[pos + 4:pos + 8], "big")
        start = pos + 8
        end = min(len(data), start + length)
        index = start
        last_status = None
        while index < end:
            _delta, index = _read_vlq(data, index)
            if index >= end:
                break
            byte = data[index]
            if byte < 0x80:
                if last_status is None:
                    break
                event_status = last_status
            else:
                event_status = byte
                index += 1
                if byte != 0xFF:
                    last_status = byte
            if event_status == 0xFF:
                if index >= end:
                    break
                index += 1
                length2, index = _read_vlq(data, index)
                index += length2
                continue
            if event_status in (0xF0, 0xF7):
                length2, index = _read_vlq(data, index)
                index += length2
                continue
            high = event_status & 0xF0
            channel = event_status & 0x0F
            if high in (0xC0, 0xD0):
                if index >= end:
                    break
                value = data[index]
                index += 1
                if high == 0xC0:
                    program_sets[channel].add(value)
            elif high in (0x80, 0x90, 0xA0, 0xB0, 0xE0):
                if index + 1 >= end:
                    break
                note = data[index]
                velocity = data[index + 1]
                index += 2
                if high == 0x90 and velocity > 0:
                    notes.add(channel)
            else:
                index += 1
        pos = end
    return {channel: (program_sets.get(channel) or {0})
            for channel in notes}


def map_midi_programs(programs):
    mapped = set()
    for channel, values in programs.items():
        if channel == 9:
            mapped.add("drums")
            continue
        for program in values:
            _map_one_program(program, mapped)
    return mapped


def _map_one_program(program, mapped):
    if 0 <= program <= 7:
        mapped.add("piano")
    elif 8 <= program <= 15:
        mapped.add("mallet_percussion")
    elif 16 <= program <= 20:
        mapped.add("organ")
    elif 21 <= program <= 23:
        mapped.add("accordion")
    elif 24 <= program <= 31:
        mapped.add("guitar")
    elif 32 <= program <= 39:
        mapped.add("bass")
    elif program == 40:
        mapped.add("violin")
    elif program == 41:
        mapped.add("viola")
    elif program == 42:
        mapped.add("cello")
    elif program == 43:
        mapped.add("doublebass")
    elif program == 46:
        mapped.add("harp")
    elif 52 <= program <= 54:
        mapped.add("voice")
    elif program in (56, 59):
        mapped.add("trumpet")
    elif program in (57, 58):
        mapped.add("trombone")
    elif 60 <= program <= 63:
        mapped.add("horn")
    elif 64 <= program <= 67:
        mapped.add("saxophone")
    elif 68 <= program <= 69:
        mapped.add("oboe")
    elif program == 71:
        mapped.add("clarinet")
    elif 72 <= program <= 75:
        mapped.add("flute")
    elif 80 <= program <= 103:
        mapped.add("synthesizer")
    elif program == 105:
        mapped.add("banjo")
    elif program == 110:
        mapped.add("violin")
    elif 112 <= program <= 118:
        mapped.add("drums")
    elif program == 119:
        mapped.add("cymbals")


def load_fsd_labels(path):
    by_id = {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            key = (row.get("fname") or "").strip()
            labels = [part.strip() for part in (row.get("labels") or "").split(",") if part.strip()]
            by_id[key] = subset.map_labels(labels)
    return by_id


def load_slakh_expected(base_dir):
    by_track = {}
    for root, _dirs, files in os.walk(os.path.join(base_dir, "test")):
        for name in files:
            if name != "all_src.mid":
                continue
            track = os.path.basename(os.path.dirname(root))
            by_track[track] = map_midi_programs(midi_programs(os.path.join(root, name)))
    return by_track


def evaluate(rows, classes, mask_classes):
    mask = set(mask_classes)
    per_class = {name: {"tp": 0, "fp": 0, "fn": 0, "support": 0}
                 for name in classes if name in mask}
    micro_tp = micro_fp = micro_fn = 0
    status_counts = collections.Counter()
    predicted_count = 0
    for row in rows:
        expected = set(row["expected"]) & mask
        predicted = set(row["predicted"]) & mask
        status_counts[row.get("status") or "unknown"] += 1
        predicted_count += len(predicted)
        for name in mask:
            target = name in expected
            guess = name in predicted
            if target:
                per_class[name]["support"] += 1
            if target and guess:
                per_class[name]["tp"] += 1
                micro_tp += 1
            elif guess:
                per_class[name]["fp"] += 1
                micro_fp += 1
            elif target:
                per_class[name]["fn"] += 1
                micro_fn += 1
    micro_precision = micro_tp / float(micro_tp + micro_fp) if micro_tp + micro_fp else 0.0
    micro_recall = micro_tp / float(micro_tp + micro_fn) if micro_tp + micro_fn else 0.0
    micro_f1 = (2 * micro_precision * micro_recall / (micro_precision + micro_recall)
                if micro_precision + micro_recall else 0.0)
    f1s = []
    per_class_out = {}
    for name, item in per_class.items():
        precision = item["tp"] / float(item["tp"] + item["fp"]) if item["tp"] + item["fp"] else 0.0
        recall = item["tp"] / float(item["tp"] + item["fn"]) if item["tp"] + item["fn"] else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if item["support"]:
            f1s.append(f1)
        per_class_out[name] = {
            "support": item["support"],
            "tp": item["tp"], "fp": item["fp"], "fn": item["fn"],
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4),
            "supported": item["support"] >= 20,
        }
    return {
        "samples": len(rows),
        "micro_precision": round(micro_precision, 4),
        "micro_recall": round(micro_recall, 4),
        "micro_f1": round(micro_f1, 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "mean_predicted": round(predicted_count / float(len(rows)), 4) if rows else 0.0,
        "status_counts": dict(status_counts),
        "per_class": per_class_out,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="FSD50K / Slakh 外部 benchmark")
    parser.add_argument("--fsd-dir", default=os.path.join(DEFAULT_DIR, "fsd50k"))
    parser.add_argument("--fsd-labels", default=os.path.join(DEFAULT_DIR, "fsd50k_eval.csv"))
    parser.add_argument("--slakh-dir", default=os.path.join(DEFAULT_DIR, "slakh2100"))
    parser.add_argument("--model", default=os.path.join(ROOT, "data", "open_datasets",
                                                        "openmic_2018", "instrument_model.json"))
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--slakh-seconds", type=float, default=60.0)
    parser.add_argument("--fsd-limit", type=int, default=0)
    parser.add_argument("--slakh-limit", type=int, default=0)
    parser.add_argument("--include-oov", action="store_true",
                        help="保留当前模型类别之外（OOV）的样本作为全负样本（旧口径）")
    args = parser.parse_args(argv)
    classes = instrument_inference.instrument_model.load(args.model)["classes"]
    class_set = set(classes)
    report = {"version": __version__, "model": args.model}
    # FSD50K eval clips
    fsd_labels = load_fsd_labels(args.fsd_labels)
    fsd_rows = []
    fsd_excluded_oov = []
    fsd_audio_dir = os.path.join(args.fsd_dir, "eval")
    files = sorted(name for name in os.listdir(fsd_audio_dir) if name.endswith(".wav"))
    if args.fsd_limit:
        files = files[:args.fsd_limit]
    _log("FSD50K: %d 个音频" % len(files))
    for index, name in enumerate(files, start=1):
        clip_id = os.path.splitext(name)[0]
        if clip_id not in fsd_labels:
            continue
        if not args.include_oov and not (fsd_labels[clip_id] & class_set):
            fsd_excluded_oov.append(clip_id)
            continue
        result = instrument_inference.analyze_audio(
            os.path.join(fsd_audio_dir, name), model_path=args.model,
            min_confidence=0.5, top_k=len(classes), min_window_support=0.5)
        fsd_rows.append({
            "id": clip_id,
            "expected": sorted(fsd_labels[clip_id]),
            "predicted": sorted({item["name"] for item in result.get("instruments", [])}),
            "predicted_items": [
                {"name": item["name"], "confidence": item.get("confidence")}
                for item in result.get("instruments", [])
            ],
            "uncertain": [item.get("name") for item in result.get("uncertain", [])],
            "status": result.get("status"),
        })
        if index % 100 == 0 or index == len(files):
            _log("FSD50K 进度 %d/%d" % (index, len(files)))
    fsd_eval_classes = set()
    for labels in fsd_labels.values():
        fsd_eval_classes.update(labels)
    fsd_eval_classes = {name for name in fsd_eval_classes if name in classes}
    report["fsd50k"] = {
        "mask_classes": sorted(fsd_eval_classes),
        "metrics": evaluate(fsd_rows, classes, fsd_eval_classes),
        "details": fsd_rows,
        "excluded_oov": fsd_excluded_oov,
        "label_note": ("FSD50K eval smeared labels; OOV-only samples excluded from current-class "
                       "metrics" if not args.include_oov else
                       "FSD50K eval smeared labels; legacy OOV-inclusive evaluation"),
    }
    # Slakh2100 test subset
    slakh_audio_dir = os.path.join(args.slakh_dir, "test")
    slakh_expected = load_slakh_expected(args.slakh_dir)
    all_tracks = sorted(track for track in slakh_expected
                        if os.path.isfile(os.path.join(slakh_audio_dir, track, "mix.flac")))
    tracks = [track for track in all_tracks if slakh_expected[track]]
    skipped_midi = [track for track in all_tracks if not slakh_expected[track]]
    skipped_oov = [track for track in tracks
                   if not args.include_oov and not (slakh_expected[track] & class_set)]
    if skipped_oov:
        tracks = [track for track in tracks if track not in set(skipped_oov)]
    if args.slakh_limit:
        tracks = tracks[:args.slakh_limit]
    _log("Slakh2100: %d 个 track（跳过无可用 MIDI 标签=%d）" % (
        len(tracks), len(skipped_midi)))
    slakh_rows = []
    for index, track in enumerate(tracks, start=1):
        result = instrument_inference.analyze_audio(
            os.path.join(slakh_audio_dir, track, "mix.flac"), model_path=args.model,
            end=args.slakh_seconds, min_confidence=0.5, top_k=len(classes),
            min_window_support=0.5)
        slakh_rows.append({
            "id": track,
            "expected": sorted(slakh_expected[track]),
            "predicted": sorted({item["name"] for item in result.get("instruments", [])}),
            "predicted_items": [
                {"name": item["name"], "confidence": item.get("confidence")}
                for item in result.get("instruments", [])
            ],
            "uncertain": [item.get("name") for item in result.get("uncertain", [])],
            "status": result.get("status"),
        })
        if index % 10 == 0 or index == len(tracks):
            _log("Slakh 进度 %d/%d" % (index, len(tracks)))
    slakh_classes = {name for name in SLAAKH_CLASSES if name in classes}
    report["slakh2100"] = {
        "mask_classes": sorted(slakh_classes),
        "metrics": evaluate(slakh_rows, classes, slakh_classes),
        "details": slakh_rows,
        "skipped_no_midi": skipped_midi,
        "excluded_oov": skipped_oov,
        "label_note": "Slakh labels derived from all_src.mid MIDI programs; first %.1fs mix" % args.slakh_seconds,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_external_benchmark.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["FSD50K / Slakh2100 外部 benchmark", ""]
    for name in ("fsd50k", "slakh2100"):
        item = report[name]["metrics"]
        lines.append("[%s] samples=%d micro_f1=%.4f precision=%.4f recall=%.4f "
                     "macro_f1=%.4f mean_predicted=%.2f" % (
                         name, item["samples"], item["micro_f1"], item["micro_precision"],
                         item["micro_recall"], item["macro_f1"], item["mean_predicted"]))
        for cls, metrics in sorted(item["per_class"].items()):
            if metrics["support"]:
                lines.append("  %-18s support=%d P=%.3f R=%.3f F1=%.3f supported=%s" % (
                    cls, metrics["support"], metrics["precision"], metrics["recall"],
                    metrics["f1"], metrics["supported"]))
    with open(os.path.join(args.out, "instrument_external_benchmark.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % os.path.join(args.out, "instrument_external_benchmark.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
