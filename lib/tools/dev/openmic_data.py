"""OpenMIC-2018 数据治理：生成 20 类稀疏标注主表与分组切分。"""

import argparse
import collections
import csv
import hashlib
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_OPENMIC = r"D:\训练样本\器乐训练集\openmic-2018"
DEFAULT_OUT = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")
MANIFEST_FIELDS = (
    "sample_key", "audio_path", "official_split", "split", "artist_id",
    "album_id", "track_id", "artist_name", "track_title", "track_duration",
    "start_time", "license_title", "license_url", "labels_positive",
    "labels_negative", "labels_observed", "label_relevance",
)


def _hash(value, seed):
    return hashlib.sha1(("%s|%s" % (seed, value)).encode("utf-8")).hexdigest()


def _load_classes(openmic_dir):
    with open(os.path.join(openmic_dir, "class-map.json"), encoding="utf-8") as handle:
        mapping = json.load(handle)
    return [name for name, _index in sorted(mapping.items(), key=lambda item: item[1])]


def _load_metadata(openmic_dir):
    metadata = {}
    with open(os.path.join(openmic_dir, "openmic-2018-metadata.csv"),
              encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            sample_key = (row.get("sample_key") or "").strip()
            if sample_key:
                metadata[sample_key] = row
    return metadata


def _load_labels(openmic_dir, classes):
    known = set(classes)
    by_sample = collections.defaultdict(dict)
    with open(os.path.join(openmic_dir, "openmic-2018-aggregated-labels.csv"),
              encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            sample_key = (row.get("sample_key") or "").strip()
            instrument = (row.get("instrument") or "").strip()
            if not sample_key or instrument not in known:
                continue
            try:
                relevance = float(row.get("relevance") or 0.0)
            except ValueError:
                relevance = 0.0
            by_sample[sample_key][instrument] = relevance
    return by_sample


def _load_partition(path):
    keys = set()
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if row and row[0].strip():
                keys.add(row[0].strip())
    return keys


def load_openmic(openmic_dir):
    classes = _load_classes(openmic_dir)
    metadata = _load_metadata(openmic_dir)
    labels = _load_labels(openmic_dir, classes)
    train = _load_partition(os.path.join(openmic_dir, "partitions",
                                         "split01_train.csv"))
    test = _load_partition(os.path.join(openmic_dir, "partitions",
                                        "split01_test.csv"))
    return classes, metadata, labels, train, test


def make_splits(metadata, train_keys, test_keys, seed=42, val_ratio=0.15):
    """保留官方 test；从官方 train 中按 artist 分组抽出验证集。"""
    train_keys = set(train_keys)
    test_keys = set(test_keys)
    artist_tracks = collections.defaultdict(set)
    for sample_key in sorted(train_keys):
        row = metadata.get(sample_key) or {}
        artist = (row.get("artist_id") or "").strip() or ("sample:" + sample_key)
        artist_tracks[artist].add(sample_key)
    total_train = sum(len(keys) for keys in artist_tracks.values())
    target_val = int(round(total_train * val_ratio))
    ordered = sorted(artist_tracks, key=lambda artist: _hash(artist, seed))
    val_artists = set()
    val_count = 0
    for artist in ordered:
        if val_count >= target_val:
            break
        val_artists.add(artist)
        val_count += len(artist_tracks[artist])
    split_of = {}
    for sample_key in sorted(set(metadata) | train_keys | test_keys):
        if sample_key in test_keys:
            split_of[sample_key] = "test"
        elif sample_key in train_keys:
            row = metadata.get(sample_key) or {}
            artist = (row.get("artist_id") or "").strip() or ("sample:" + sample_key)
            split_of[sample_key] = "val" if artist in val_artists else "train"
        else:
            split_of[sample_key] = "unknown"
    train_artists = set()
    val_artists_final = set()
    test_artists = set()
    for sample_key, split in split_of.items():
        row = metadata.get(sample_key) or {}
        artist = (row.get("artist_id") or "").strip() or ("sample:" + sample_key)
        {"train": train_artists, "val": val_artists_final, "test": test_artists}[split].add(artist)
    return split_of, {
        "train_artists": len(train_artists),
        "val_artists": len(val_artists_final),
        "test_artists": len(test_artists),
        "train_val_artist_overlap": len(train_artists & val_artists_final),
        "train_test_artist_overlap": len(train_artists & test_artists),
        "test_val_artist_overlap": len(test_artists & val_artists_final),
    }


def prepare(openmic_dir, out_dir, seed=42, val_ratio=0.15, limit=0):
    classes, metadata, labels, train_keys, test_keys = load_openmic(openmic_dir)
    split_of, split_report = make_splits(metadata, train_keys, test_keys,
                                         seed=seed, val_ratio=val_ratio)
    sample_keys = sorted(set(metadata) | set(labels) | train_keys | test_keys)
    if limit:
        sample_keys = sample_keys[:limit]
    rows = []
    missing_audio = 0
    empty_labels = 0
    class_observed = collections.Counter()
    class_positive = collections.Counter()
    class_negative = collections.Counter()
    for sample_key in sample_keys:
        meta = metadata.get(sample_key) or {}
        audio_rel = os.path.join("audio", sample_key[:3], sample_key + ".ogg")
        audio_path = os.path.join(openmic_dir, audio_rel)
        exists = os.path.isfile(audio_path)
        if not exists:
            missing_audio += 1
        observed = labels.get(sample_key, {})
        positive = [name for name in classes if observed.get(name, -1.0) >= 0.5]
        negative = [name for name in classes
                    if name in observed and observed[name] < 0.5]
        if not observed:
            empty_labels += 1
        for name in observed:
            class_observed[name] += 1
            if observed[name] >= 0.5:
                class_positive[name] += 1
            else:
                class_negative[name] += 1
        rows.append({
            "sample_key": sample_key,
            "audio_path": audio_path,
            "official_split": "test" if sample_key in test_keys else (
                "train" if sample_key in train_keys else "unknown"),
            "split": split_of.get(sample_key, "unknown"),
            "artist_id": (meta.get("artist_id") or "").strip(),
            "album_id": (meta.get("album_id") or "").strip(),
            "track_id": (meta.get("track_id") or "").strip(),
            "artist_name": (meta.get("artist_name") or "").strip(),
            "track_title": (meta.get("track_title") or "").strip(),
            "track_duration": (meta.get("track_duration") or "").strip(),
            "start_time": (meta.get("start_time") or "").strip(),
            "license_title": (meta.get("license_title") or "").strip(),
            "license_url": (meta.get("license_url") or "").strip(),
            "labels_positive": "|".join(positive),
            "labels_negative": "|".join(negative),
            "labels_observed": "|".join(name for name in classes if name in observed),
            "label_relevance": json.dumps(observed, ensure_ascii=False, sort_keys=True),
        })
    os.makedirs(out_dir, exist_ok=True)
    manifest_path = os.path.join(out_dir, "openmic_manifest.csv")
    with open(manifest_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    with open(os.path.join(out_dir, "openmic_classes.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump({
            "classes": classes,
            "positive_threshold": 0.5,
            "note": "observed labels use relevance>=0.5 positive; absent instruments are unobserved, not negatives",
        }, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    summary = {
        "version": __version__,
        "openmic_dir": os.path.abspath(openmic_dir),
        "samples": len(rows),
        "splits": dict(collections.Counter(row["split"] for row in rows)),
        "official_splits": dict(collections.Counter(row["official_split"] for row in rows)),
        "artists": len({row["artist_id"] for row in rows if row["artist_id"]}),
        "classes": classes,
        "label_policy": {
            "positive": "observed relevance >= 0.5",
            "negative": "observed relevance < 0.5",
            "unobserved": "missing from aggregated-labels; must not be treated as negative",
        },
        "class_counts": {
            name: {
                "observed": class_observed[name],
                "positive": class_positive[name],
                "negative": class_negative[name],
            } for name in classes
        },
        "missing_audio": missing_audio,
        "empty_label_samples": empty_labels,
        "split_artists": split_report,
        "val_ratio": val_ratio,
        "seed": seed,
    }
    with open(os.path.join(out_dir, "openmic_summary.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return summary, manifest_path


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenMIC-2018 数据清单与分组切分")
    parser.add_argument("--openmic-dir", default=DEFAULT_OPENMIC)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--val-ratio", type=float, default=0.15)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    summary, manifest_path = prepare(
        args.openmic_dir, args.out, seed=args.seed,
        val_ratio=args.val_ratio, limit=args.limit)
    sys.stderr.write("OpenMIC 清单：%d 首，%s -> %s\n" % (
        summary["samples"], summary["splits"], manifest_path))
    sys.stderr.write("缺失音频=%d 空标签=%d 类别=%d\n" % (
        summary["missing_audio"], summary["empty_label_samples"],
        len(summary["classes"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
