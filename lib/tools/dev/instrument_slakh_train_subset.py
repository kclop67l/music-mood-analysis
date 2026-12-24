"""从 Slakh2100-FLAC-Redux-Reduced 的 train 中按 MIDI 类别选外部正例子集。"""

import argparse
import collections
import csv
import hashlib
import json
import os
import sys
import tempfile
import urllib.request

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import instrument_external_benchmark as benchmark  # noqa: E402

REPO = "DreamyWanderer/Slakh2100-FLAC-Redux-Reduced"
DEFAULT_LABELS = (
    "accordion", "banjo", "cello", "clarinet", "flute", "mandolin",
    "saxophone", "synthesizer", "trombone", "ukulele", "violin",
)


def _read_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "music-mood-analysis-ci"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def _download(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "music-mood-analysis-ci"})
    with urllib.request.urlopen(request, timeout=60) as response, open(path, "wb") as handle:
        handle.write(response.read())


def list_train_tracks(host):
    url = "%s/api/datasets/%s/tree/main/data/train?limit=1000" % (host, REPO)
    items = _read_json(url)
    tracks = sorted(item["path"].split("/")[-1] for item in items
                    if item.get("type") == "directory"
                    and item["path"].split("/")[-1].startswith("Track"))
    return tracks


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成 Slakh train 外部正例子集")
    parser.add_argument("--host", default="https://huggingface.co")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--labels", default=",".join(DEFAULT_LABELS))
    parser.add_argument("--scan-tracks", type=int, default=300)
    parser.add_argument("--per-class", type=int, default=4)
    parser.add_argument("--max-tracks", type=int, default=48)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    host = args.host.rstrip("/")
    wanted = {name.strip() for name in args.labels.split(",") if name.strip()}
    tracks = list_train_tracks(host)
    tracks = sorted(tracks, key=lambda track: hashlib.sha1(
        ("%s|%s|%s" % (args.seed, track, REPO)).encode("utf-8")).hexdigest())[:args.scan_tracks]
    grouped = collections.defaultdict(list)
    labels_by_track = {}
    with tempfile.TemporaryDirectory() as tmp:
        for index, track in enumerate(tracks, start=1):
            midi_url = "%s/datasets/%s/resolve/main/data/train/%s/all_src.mid" % (host, REPO, track)
            path = os.path.join(tmp, track + ".mid")
            try:
                _download(midi_url, path)
                mapped = benchmark.map_midi_programs(benchmark.midi_programs(path))
            except Exception:
                continue
            labels_by_track[track] = sorted(mapped)
            for label in mapped & wanted:
                grouped[label].append(track)
    selected = []
    seen = set()
    counts = collections.Counter()
    while len(selected) < args.max_tracks:
        progressed = False
        for label in sorted(wanted):
            if len(selected) >= args.max_tracks:
                break
            bucket = grouped[label]
            while bucket and bucket[0] in seen:
                bucket.pop(0)
            if not bucket:
                continue
            track = bucket.pop(0)
            if counts[label] >= args.per_class:
                continue
            seen.add(track)
            selected.append(track)
            counts[label] += 1
            progressed = True
        if not progressed:
            break
    os.makedirs(args.out_dir, exist_ok=True)
    manifest_path = os.path.join(args.out_dir, "slakh_train_manifest.csv")
    rows = []
    for track in selected:
        base = "%s/datasets/%s/resolve/main/data/train/%s" % (host, REPO, track)
        rows.append({"url": base + "/mix.flac", "path": "train/%s/mix.flac" % track,
                     "mapped_classes": "|".join(labels_by_track[track])})
        rows.append({"url": base + "/all_src.mid", "path": "train/%s/midi/all_src.mid" % track,
                     "mapped_classes": "|".join(labels_by_track[track])})
    with open(manifest_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["url", "path", "mapped_classes"])
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "version": __version__, "scanned_tracks": len(tracks), "tracks": len(selected),
        "files": len(rows), "class_counts": dict(sorted(counts.items())),
        "labels": sorted(wanted), "estimated_download_gb": round(len(selected) * 15 / 1024.0, 3),
    }
    with open(os.path.join(args.out_dir, "slakh_train_subset_summary.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
