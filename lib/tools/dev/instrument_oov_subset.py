"""生成 FSD50K 覆盖外（OOV）审计子集清单，不下载音频。"""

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
from tools.dev import instrument_external_subset as subset  # noqa: E402

DEFAULT_LABELS = (
    "Harp", "Harmonica", "Speech", "Bird", "Dog", "Rain", "Vehicle",
    "Bell", "Clapping", "Computer_keyboard", "Door", "Telephone",
)


def read_oov_rows(eval_csv, labels, max_per_class, seed=42):
    wanted = set(labels)
    grouped = collections.defaultdict(list)
    with open(eval_csv, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            fname = (row.get("fname") or "").strip()
            if not fname:
                continue
            raw = [part.strip() for part in re.split(r"[,;]", row.get("labels") or "") if part.strip()]
            mapped = subset.map_labels(raw) & set(subset.CURRENT_CLASSES)
            if mapped:
                continue
            matched = [label for label in raw if label in wanted]
            for label in matched:
                grouped[label].append({
                    "source": "fsd50k",
                    "item_id": fname,
                    "split": "eval",
                    "download_scope": "oov_eval_audio",
                    "labels_original": "|".join(raw),
                    "oov_classes": label,
                    "audio_expected_path": os.path.join("eval", fname + ".wav"),
                })
    for label in grouped:
        grouped[label].sort(key=lambda row: hashlib.sha1(
            ("%s|%s|%s" % (seed, label, row["item_id"])).encode("utf-8")).hexdigest())
    selected = []
    seen = set()
    for label in sorted(grouped):
        for row in grouped[label][:max_per_class]:
            key = row["item_id"]
            if key in seen:
                continue
            seen.add(key)
            selected.append(row)
    return selected


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 FSD50K OOV 审计子集清单")
    parser.add_argument("--fsd-eval-csv", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--labels", default=",".join(DEFAULT_LABELS))
    parser.add_argument("--max-per-class", type=int, default=8)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    labels = [label.strip() for label in args.labels.split(",") if label.strip()]
    rows = read_oov_rows(args.fsd_eval_csv, labels, args.max_per_class, args.seed)
    os.makedirs(args.out_dir, exist_ok=True)
    manifest = os.path.join(args.out_dir, "oov_target_manifest.csv")
    with open(manifest, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "source", "item_id", "split", "download_scope", "labels_original",
            "oov_classes", "audio_expected_path"])
        writer.writeheader()
        writer.writerows(rows)
    counts = collections.Counter(row["oov_classes"] for row in rows)
    summary = {
        "version": __version__, "samples": len(rows),
        "labels": labels, "class_counts": dict(sorted(counts.items())),
        "estimated_download_gb": round(len(rows) * 0.86 / 1024.0, 3),
    }
    with open(os.path.join(args.out_dir, "oov_subset_summary.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
