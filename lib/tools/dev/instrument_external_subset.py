"""生成 FSD50K / Slakh2100 目标类外部评估子集清单（不下载音频）。"""

import argparse
import collections
import csv
import hashlib
import json
import os
import re
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

CURRENT_CLASSES = (
    "accordion", "banjo", "bass", "cello", "clarinet", "cymbals", "drums",
    "flute", "guitar", "mallet_percussion", "mandolin", "organ", "piano",
    "saxophone", "synthesizer", "trombone", "trumpet", "ukulele", "violin",
    "voice",
)
EXPANSION_CLASSES = (
    "harp", "viola", "doublebass", "oboe", "horn", "harmonica", "pipeorgan",
    "bongo", "electricguitar", "acousticguitar", "classicalguitar",
    "electricpiano", "drummachine",
)
TARGET_CLASSES = set(CURRENT_CLASSES) | set(EXPANSION_CLASSES)

# 把不同数据集的标签名归一到同一套 canonical class id。
LABEL_MAP = {
    # OpenMIC 已有 20 类
    "accordion": "accordion", "banjo": "banjo", "bass": "bass",
    "bass guitar": "bass", "bass drum": "drums", "cello": "cello",
    "clarinet": "clarinet", "cymbal": "cymbals", "crash cymbal": "cymbals",
    "cymbals": "cymbals", "drum": "drums", "drum kit": "drums",
    "snare drum": "drums", "drums": "drums", "flute": "flute",
    "guitar": "guitar", "acoustic guitar": "guitar",
    "electric guitar": "guitar", "classical guitar": "guitar",
    "mallet percussion": "mallet_percussion", "mandolin": "mandolin",
    "organ": "organ", "piano": "piano", "grand piano": "piano",
    "saxophone": "saxophone", "synthesizer": "synthesizer",
    "trombone": "trombone", "trumpet": "trumpet", "ukulele": "ukulele",
    "violin": "violin", "voice": "voice", "human voice": "voice",
    "singing": "voice", "male singing": "voice", "female singing": "voice",
    "vocal music": "voice",
    # 扩展候选类别
    "harp": "harp", "orchestral harp": "harp", "viola": "viola",
    "double bass": "doublebass", "contrabass": "doublebass",
    "oboe": "oboe", "horn": "horn", "french horn": "horn",
    "harmonica": "harmonica", "pipe organ": "pipeorgan",
    "bongo": "bongo", "electric piano": "electricpiano",
    "drum machine": "drummachine",
}


def normalize_label(value):
    return re.sub(r"[\s_]+", " ", str(value).strip().lower())


def map_labels(labels):
    mapped = set()
    for label in labels:
        canonical = LABEL_MAP.get(normalize_label(label))
        if canonical:
            mapped.add(canonical)
    return mapped


def read_fsd50k(eval_csv, metadata_csv=None, split="eval"):
    licenses = {}
    if metadata_csv:
        with open(metadata_csv, encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                clip_id = (row.get("fname") or row.get("clip_id") or
                           row.get("id") or "").strip()
                if clip_id:
                    licenses[clip_id] = row
    rows = []
    with open(eval_csv, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            fname = (row.get("fname") or row.get("clip_id") or "").strip()
            if not fname:
                continue
            raw_labels = [part.strip() for part in
                          re.split(r"[,;]", row.get("labels") or "") if part.strip()]
            mapped = map_labels(raw_labels)
            if not mapped:
                continue
            meta = licenses.get(fname, {})
            rows.append({
                "source": "fsd50k",
                "item_id": fname,
                "split": split,
                "download_scope": "%s_audio+metadata" % split,
                "labels_original": "|".join(raw_labels),
                "mapped_classes": "|".join(sorted(mapped)),
                "benchmark_classes": "|".join(sorted(mapped & set(CURRENT_CLASSES))),
                "expansion_classes": "|".join(sorted(mapped & set(EXPANSION_CLASSES))),
                "license": meta.get("license", ""),
                "license_url": meta.get("license_url", ""),
                "audio_expected_path": os.path.join(split, fname + ".wav"),
            })
    return rows


def read_slakh(metadata_dir, include_stems=False, include_midi=True):
    rows = []
    paths = []
    if os.path.isfile(metadata_dir):
        paths = [metadata_dir]
    else:
        for root, _dirs, files in os.walk(metadata_dir):
            for name in files:
                if name in ("metadata.yaml", "metadata.yml"):
                    paths.append(os.path.join(root, name))
    for path in sorted(paths):
        parent = os.path.basename(os.path.dirname(path))
        match = re.search(r"Track\d+", parent, re.I)
        track_id = match.group(0) if match else parent
        instruments = []
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                found = re.match(r"\s*instrument\s*:\s*(.+?)\s*$", line)
                if found:
                    instruments.append(found.group(1).strip().strip("'\""))
        mapped = map_labels(instruments)
        if not mapped:
            continue
        scope_parts = ["mix"]
        if include_stems:
            scope_parts.append("stems")
        if include_midi:
            scope_parts.append("midi")
        scope_parts.append("metadata")
        row = {
            "source": "slakh2100",
            "item_id": track_id,
            "split": "test",
            "download_scope": "+".join(scope_parts),
            "labels_original": "|".join(sorted(set(instruments))),
            "mapped_classes": "|".join(sorted(mapped)),
            "benchmark_classes": "|".join(sorted(mapped & set(CURRENT_CLASSES))),
            "expansion_classes": "|".join(sorted(mapped & set(EXPANSION_CLASSES))),
            "license": "CC BY-NC-SA 4.0",
            "license_url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
            "audio_expected_path": os.path.join("test", track_id, "mix.flac"),
            "midi_expected_dir": os.path.join("test", track_id, "midi") if include_midi else "",
            "stems_expected_dir": os.path.join("test", track_id, "stems") if include_stems else "",
            "metadata_path": path,
        }
        rows.append(row)
    return rows


def select_balanced(rows, field, max_total, max_per_class, seed=42):
    """按目标类轮转抽样，控制每类与总量，避免全量下载。"""
    if max_total <= 0:
        return list(rows)
    groups = collections.defaultdict(list)
    for row in rows:
        classes = [name for name in (row.get(field) or "").split("|") if name]
        for name in classes:
            groups[name].append(row)
    for name in groups:
        groups[name].sort(key=lambda row: hashlib.sha1(
            ("%s|%s|%s" % (seed, name, row.get("item_id"))).encode("utf-8")).hexdigest())
    selected = set()
    selected_rows = []
    class_counts = collections.Counter()
    cursors = {name: 0 for name in groups}
    while len(selected_rows) < max_total:
        progressed = False
        for name in sorted(groups):
            if class_counts[name] >= max_per_class:
                continue
            bucket = groups[name]
            while cursors[name] < len(bucket):
                row = bucket[cursors[name]]
                cursors[name] += 1
                key = (row.get("source"), row.get("item_id"))
                if key in selected:
                    continue
                selected.add(key)
                selected_rows.append(row)
                for mapped in (row.get(field) or "").split("|"):
                    if mapped:
                        class_counts[mapped] += 1
                progressed = True
                break
            if len(selected_rows) >= max_total:
                break
        if not progressed:
            break
    order = {(row.get("source"), row.get("item_id")): index
             for index, row in enumerate(rows)}
    selected_rows.sort(key=lambda row: order.get((row.get("source"), row.get("item_id")), 0))
    return selected_rows


def write_manifest(rows, path):
    if not rows:
        fieldnames = ["source", "item_id", "split", "labels_original",
                      "mapped_classes", "benchmark_classes", "expansion_classes",
                      "license", "license_url", "audio_expected_path"]
    else:
        fieldnames = list(rows[0].keys())
        for row in rows[1:]:
            for key in row:
                if key not in fieldnames:
                    fieldnames.append(key)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    counts = {}
    for row in rows:
        for name in (row.get("mapped_classes") or "").split("|"):
            if name:
                counts[name] = counts.get(name, 0) + 1
    return {
        "samples": len(rows),
        "classes": dict(sorted(counts.items())),
        "benchmark_samples": sum(1 for row in rows if row.get("benchmark_classes")),
        "expansion_samples": sum(1 for row in rows if row.get("expansion_classes")),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成器乐外部评估目标类子集清单")
    parser.add_argument("--fsd-eval-csv", default=None,
                        help="FSD50K.ground_truth/eval.csv")
    parser.add_argument("--fsd-metadata-csv", default=None,
                        help="可选的 FSD50K metadata CSV（提供 license 等字段）")
    parser.add_argument("--fsd-split", choices=("eval", "dev"), default="eval",
                        help="FSD50K split：eval（benchmark，默认）或 dev（校准集）")
    parser.add_argument("--slakh-metadata-dir", default=None,
                        help="Slakh2100 的 test/metadata.yaml 目录")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--fsd-max-total", type=int, default=1500,
                        help="FSD50K 目标 clips 总上限（默认 1500）")
    parser.add_argument("--fsd-max-per-class", type=int, default=100,
                        help="FSD50K 每类上限（默认 100）")
    parser.add_argument("--slakh-max-tracks", type=int, default=40,
                        help="Slakh2100 目标曲目总上限（默认 40）")
    parser.add_argument("--slakh-include-stems", action="store_true",
                        help="额外下载 stems（默认不下载，体积会显著增大）")
    parser.add_argument("--slakh-no-midi", action="store_true",
                        help="不下载 MIDI（默认下载 MIDI）")
    parser.add_argument("--slakh-mb-per-track", type=float, default=15.0,
                        help="仅 mix+MIDI 时的粗略体积/曲目 MB（默认 15）")
    parser.add_argument("--slakh-stems-mb-per-track", type=float, default=50.0,
                        help="含全部 stems 时的粗略体积/曲目 MB（默认 50）")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    if not args.fsd_eval_csv and not args.slakh_metadata_dir:
        parser.error("至少提供一个 --fsd-eval-csv 或 --slakh-metadata-dir")
    os.makedirs(args.out_dir, exist_ok=True)
    summary = {"version": __version__, "targets": {
        "current": list(CURRENT_CLASSES), "expansion": list(EXPANSION_CLASSES)}}
    if args.fsd_eval_csv:
        rows = read_fsd50k(args.fsd_eval_csv, args.fsd_metadata_csv,
                           split=args.fsd_split)
        all_count = len(rows)
        selected = select_balanced(rows, "mapped_classes", args.fsd_max_total,
                                   args.fsd_max_per_class, args.seed)
        write_manifest(selected, os.path.join(args.out_dir, "fsd50k_target_manifest.csv"))
        summary["fsd50k"] = summarize(selected)
        summary["fsd50k"]["available_target_samples"] = all_count
        summary["fsd50k"]["estimated_download_gb"] = round(len(selected) * 0.86 / 1024.0, 3)
    if args.slakh_metadata_dir:
        rows = read_slakh(args.slakh_metadata_dir,
                          include_stems=args.slakh_include_stems,
                          include_midi=not args.slakh_no_midi)
        all_count = len(rows)
        selected = select_balanced(rows, "mapped_classes", args.slakh_max_tracks,
                                   max(1, args.slakh_max_tracks), args.seed)
        write_manifest(selected, os.path.join(args.out_dir, "slakh_target_manifest.csv"))
        summary["slakh2100"] = summarize(selected)
        summary["slakh2100"]["available_target_tracks"] = all_count
        mb_per_track = (args.slakh_stems_mb_per_track if args.slakh_include_stems
                        else args.slakh_mb_per_track)
        summary["slakh2100"]["estimated_download_gb"] = round(
            len(selected) * mb_per_track / 1024.0, 3)
        summary["slakh2100"]["download_scope"] = (
            "mix+stems+midi+metadata" if args.slakh_include_stems else
            ("mix+midi+metadata" if not args.slakh_no_midi else "mix+metadata"))
    with open(os.path.join(args.out_dir, "target_subset_summary.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
