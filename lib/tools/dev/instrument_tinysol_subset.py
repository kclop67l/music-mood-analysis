"""从 TinySOL 压缩包中抽取剩余 draft 类别对应的真实录音单音样本。"""

import argparse
import collections
import csv
import json
import os
import sys
import tarfile

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

TARGETS = {
    "accordion": ("accordion",),
    "cello": ("violoncello", "cello"),
    "clarinet": ("clarinet",),
    "flute": ("flute",),
    "saxophone": ("saxophone",),
    "trombone": ("trombone",),
    "violin": ("violin",),
}


def classify(parts):
    text = "/".join(parts).lower()
    for name, keys in TARGETS.items():
        if any(key in text for key in keys):
            return name
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="抽取 TinySOL 目标类别子集")
    parser.add_argument("--archive", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--summary", required=True)
    args = parser.parse_args(argv)
    os.makedirs(args.out_dir, exist_ok=True)
    rows = []
    counts = collections.Counter()
    with tarfile.open(args.archive, "r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.lower().endswith(".wav"):
                continue
            parts = [part for part in member.name.replace("\\", "/").split("/") if part]
            mapped = classify(parts)
            if not mapped:
                continue
            safe_parts = [part for part in parts if part not in ("..", ".")]
            target = os.path.abspath(os.path.join(args.out_dir, *safe_parts))
            root = os.path.abspath(args.out_dir)
            if not (target == root or target.startswith(root + os.sep)):
                raise ValueError("unsafe path: " + member.name)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            source = tar.extractfile(member)
            if source is None:
                continue
            with open(target, "wb") as handle:
                handle.write(source.read())
            rel = os.path.relpath(target, args.out_dir)
            rows.append({"path": rel, "instrument": mapped, "source": "tinysol"})
            counts[mapped] += 1
    os.makedirs(os.path.dirname(os.path.abspath(args.manifest)), exist_ok=True)
    with open(args.manifest, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["path", "instrument", "source"])
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "version": __version__, "clips": len(rows),
        "class_counts": dict(sorted(counts.items())),
        "license": "CC BY 4.0",
    }
    with open(args.summary, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
