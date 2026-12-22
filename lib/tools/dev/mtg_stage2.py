"""MTG 阶段 2：向量同/跨标签 AUC 与库模式门槛复现。

只读取阶段 1 的 60 秒缓存和主表，不重新分析音频，不改动任何阈值。
"""

import argparse
import collections
import csv
import itertools
import json
import math
import os
import random
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import emotion_vector, fingerprint, vectors  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools import library  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_AUDIT = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audit")
OLD_313 = os.path.join(ROOT, "data", "corpus", "audit_final.json")
THRESHOLDS = (0.85, 0.90, 0.93, 0.95)


def _atomic_json(path, payload):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _norm_path(path):
    return os.path.normcase(os.path.abspath(path))


def load_mtg_records(audit_dir):
    master_path = os.path.join(audit_dir, "master.csv")
    cache_path = os.path.join(audit_dir, "audit_60s_cache.json")
    with open(cache_path, encoding="utf-8") as handle:
        cache = json.load(handle)
    by_path = {}
    for key, value in cache.items():
        if not isinstance(value, dict) or "energy" not in value:
            continue
        inner = key.split("|", 2)[2] if key.count("|") >= 2 else key
        path = inner.rsplit("|", 4)[0] if inner.count("|") >= 4 else inner
        by_path[_norm_path(path)] = value
    records = []
    with open(master_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") != "success":
                continue
            measurement = by_path.get(_norm_path(row.get("audio_path") or ""))
            if not measurement:
                continue
            tags = [tag for tag in (row.get("all_mood_tags") or "").split("|") if tag]
            records.append({
                "track_id": row["track_id"],
                "artist_id": row.get("artist_id", ""),
                "title": row.get("title", ""),
                "audio_path": row.get("audio_path", ""),
                "duration": float(row.get("duration") or 0.0),
                "single_target": (row.get("single_target") or "").strip(),
                "tags": tags,
                "group": (row.get("single_target") or "").strip(),
                "energy": measurement.get("energy", 0.0),
                "dominant": measurement.get("dominant", ""),
                "vectors": {
                    "timbre": measurement.get("fingerprint") or {},
                    "mood": measurement.get("mood_vector") or {},
                },
            })
    records.sort(key=lambda item: item["track_id"])
    return records


def load_old_records(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    records = []
    for row in data.get("tracks") or []:
        records.append({
            "track_id": row.get("file", ""),
            "artist_id": "",
            "title": row.get("title", ""),
            "audio_path": row.get("file", ""),
            "duration": float(row.get("duration") or 0.0),
            "single_target": row.get("stratum", ""),
            "tags": [row.get("stratum", "")] if row.get("stratum") else [],
            "group": row.get("stratum", ""),
            "energy": row.get("energy", 0.0),
            "dominant": row.get("dominant", ""),
            "vectors": {
                "timbre": row.get("fingerprint") or {},
                "mood": row.get("mood_vector") or {},
            },
        })
    return records


def _sample_pairs(records, seed=42, max_between=50000):
    groups = collections.defaultdict(list)
    for index, record in enumerate(records):
        group = record.get("group") or ""
        if group:
            groups[group].append(index)
    within = []
    for indices in groups.values():
        for left, right in itertools.combinations(indices, 2):
            within.append((left, right, True))
    rng = random.Random(seed)
    between = []
    seen = set()
    attempts = 0
    total = len(records)
    while len(between) < max_between and total > 1 and attempts < max_between * 40:
        attempts += 1
        left = rng.randrange(total)
        right = rng.randrange(total)
        if left == right:
            continue
        gl = records[left].get("group") or ""
        gr = records[right].get("group") or ""
        if not gl or not gr or gl == gr:
            continue
        key = (left, right) if left < right else (right, left)
        if key in seen:
            continue
        seen.add(key)
        between.append((key[0], key[1], False))
    return within + between, len(within), len(between)


def _auc(scores):
    if not scores:
        return 0.0
    scores = sorted(scores, key=lambda item: item[0])
    positives = sum(1 for _score, same in scores if same)
    negatives = len(scores) - positives
    if not positives or not negatives:
        return 0.0
    rank_sum = 0.0
    index = 0
    while index < len(scores):
        end = index + 1
        while end < len(scores) and scores[end][0] == scores[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        positive_count = sum(1 for k in range(index, end) if scores[k][1])
        rank_sum += positive_count * average_rank
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def pair_auc(records, space="timbre", seed=42, max_between=50000):
    if space == "mood":
        dimensions = emotion_vector.DIMENSIONS
    else:
        dimensions = fingerprint.DIMENSIONS
    pairs, within_count, between_count = _sample_pairs(
        records, seed=seed, max_between=max_between)
    equal_scores = []
    per_dimension = collections.defaultdict(list)
    for left, right, same in pairs:
        lv = records[left]["vectors"].get(space) or {}
        rv = records[right]["vectors"].get(space) or {}
        score = vectors.similarity(dimensions, lv, rv)
        if score is None:
            continue
        equal_scores.append((score, same))
        for name in dimensions:
            if name in lv and name in rv:
                per_dimension[name].append((1.0 - abs(lv[name] - rv[name]), same))
    return {
        "tracks": len(records),
        "within_pairs": within_count,
        "between_pairs": between_count,
        "equal_weight_auc": round(_auc(equal_scores), 4),
        "per_dimension_auc": {
            name: round(_auc(values), 4)
            for name, values in per_dimension.items()
        },
    }


def _jaccard(left, right):
    union = left | right
    return len(left & right) / float(len(union)) if union else 0.0


def _cluster_quality_tracks(records):
    tracks = []
    for index, record in enumerate(records, start=1):
        tracks.append({
            "index": index,
            "source": record["audio_path"],
            "title": record["title"],
            "duration": record["duration"],
            "dominant": record["dominant"],
            "energy": record["energy"],
            "tags": list(record["tags"]),
            "vectors": dict(record["vectors"]),
        })
    return tracks


def cluster_quality(records, by, threshold, seed=42):
    tracks = _cluster_quality_tracks(records)
    dimensions = (emotion_vector.DIMENSIONS if by == "mood"
                  else fingerprint.DIMENSIONS)
    groups = library.cluster(tracks, threshold, dimensions, by=by)
    n = len(tracks)
    sizes = [group["size"] for group in groups]
    within = []
    for group in groups:
        centroid = group["centroid"]
        for index in group["members"]:
            value = library.vector_of(tracks[index - 1], by)
            score = vectors.similarity(dimensions, value, centroid)
            if score is not None:
                within.append(score)
    centroids = [group["centroid"] for group in groups]
    between = []
    rng = random.Random(seed)
    if len(centroids) > 1:
        for _ in range(min(20000, len(centroids) * (len(centroids) - 1) // 2)):
            left = rng.randrange(len(centroids))
            right = rng.randrange(len(centroids))
            if left == right:
                continue
            score = vectors.similarity(dimensions, centroids[left], centroids[right])
            if score is not None:
                between.append(score)
    within_mean = sum(within) / len(within) if within else 0.0
    between_mean = sum(between) / len(between) if between else 0.0
    tag_sets = [set(record["tags"]) for record in records]
    within_j = []
    for group in groups:
        members = [index - 1 for index in group["members"]]
        for left, right in itertools.combinations(members, 2):
            within_j.append(_jaccard(tag_sets[left], tag_sets[right]))
    across_j = []
    if len(groups) > 1:
        for _ in range(min(20000, n * (n - 1) // 2)):
            left_group = rng.randrange(len(groups))
            right_group = rng.randrange(len(groups))
            if left_group == right_group:
                continue
            left = rng.choice(groups[left_group]["members"]) - 1
            right = rng.choice(groups[right_group]["members"]) - 1
            across_j.append(_jaccard(tag_sets[left], tag_sets[right]))
    return {
        "threshold": threshold,
        "group_count": len(groups),
        "max_cluster_share": round(max(sizes) / float(n), 4) if sizes else 0.0,
        "singleton_share": round(sum(1 for size in sizes if size == 1) / float(n), 4),
        "average_size": round(sum(sizes) / float(len(groups)), 3) if groups else 0.0,
        "within_centroid_similarity": round(within_mean, 4),
        "between_centroid_similarity": round(between_mean, 4),
        "separation": round(within_mean - between_mean, 4),
        "tag_jaccard_within": round(sum(within_j) / len(within_j), 4) if within_j else 0.0,
        "tag_jaccard_across": round(sum(across_j) / len(across_j), 4) if across_j else 0.0,
        "tag_jaccard_lift": round(
            (sum(within_j) / len(within_j) if within_j else 0.0)
            - (sum(across_j) / len(across_j) if across_j else 0.0), 4),
    }


def _write_report(path, payload):
    lines = ["MTG 阶段 2：向量与库模式复现", ""]
    lines.append("配对 AUC（单标签目标；正例=同 tag，负例=跨 tag）")
    for name, result in payload["pair_auc"].items():
        lines.append("%s: %s" % (name, result))
    lines.append("")
    lines.append("库模式门槛复现（2609 首，标签 Jaccard 使用多标签集合，缺失标签不等于负例）")
    for by in ("timbre", "mood"):
        lines.append("[%s]" % by)
        for item in payload["library"][by]:
            lines.append(
                "threshold=%.2f groups=%d max_share=%.3f singleton=%.3f "
                "sep=%.3f tag_jaccard=%.3f/%.3f lift=%.3f" % (
                    item["threshold"], item["group_count"], item["max_cluster_share"],
                    item["singleton_share"], item["separation"],
                    item["tag_jaccard_within"], item["tag_jaccard_across"],
                    item["tag_jaccard_lift"]))
    lines.append("")
    lines.append("旧 313 首同门槛对照")
    for by in ("timbre", "mood"):
        lines.append("[old %s]" % by)
        for item in payload["library_old"][by]:
            lines.append(
                "threshold=%.2f groups=%d max_share=%.3f singleton=%.3f "
                "sep=%.3f avg_size=%.1f" % (
                    item["threshold"], item["group_count"], item["max_cluster_share"],
                    item["singleton_share"], item["separation"], item["average_size"]))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTG 阶段 2：向量 AUC 与库模式门槛复现")
    parser.add_argument("--audit", default=DEFAULT_AUDIT, help="阶段 1 审计产物目录")
    parser.add_argument("--out", default=DEFAULT_AUDIT, help="阶段 2 输出目录")
    parser.add_argument("--thresholds", default="0.85,0.90,0.93,0.95")
    parser.add_argument("--max-between", type=int, default=50000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args(argv)
    records = load_mtg_records(args.audit)
    old_records = load_old_records(OLD_313)
    mtg_single = [record for record in records if record["single_target"]]
    thresholds = [float(value) for value in args.thresholds.split(",") if value.strip()]
    payload = {
        "kind": "mtg-stage2",
        "version": __version__,
        "params": {
            "audit": os.path.abspath(args.audit),
            "thresholds": thresholds,
            "max_between": args.max_between,
            "seed": args.seed,
        },
        "pair_auc": {
            "mtg_single_label": pair_auc(
                mtg_single, "timbre", seed=args.seed, max_between=args.max_between),
            "mtg_single_label_mood": pair_auc(
                mtg_single, "mood", seed=args.seed, max_between=args.max_between),
            "old_313_timbre": pair_auc(
                old_records, "timbre", seed=args.seed, max_between=args.max_between),
            "old_313_mood": pair_auc(
                old_records, "mood", seed=args.seed, max_between=args.max_between),
        },
        "library": {"timbre": [], "mood": []},
        "library_old": {"timbre": [], "mood": []},
    }
    for by in ("timbre", "mood"):
        for threshold in thresholds:
            payload["library"][by].append(
                cluster_quality(records, by, threshold, seed=args.seed))
            payload["library_old"][by].append(
                cluster_quality(old_records, by, threshold, seed=args.seed))
    _atomic_json(os.path.join(args.out, "stage2_vectors.json"), payload)
    _write_report(os.path.join(args.out, "stage2_report.txt"), payload)
    sys.stderr.write("阶段2完成：%s\n" % os.path.join(args.out, "stage2_vectors.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
