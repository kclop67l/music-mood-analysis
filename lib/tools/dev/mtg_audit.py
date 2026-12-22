"""MTG-Jamendo 数据治理与 60 秒分布审计。

阶段 0：合并单标签/多标签 manifest，生成含失败项、来源和基础质量标记的主表。
阶段 1：沿用项目分析口径对成功音频取 60 秒特征，输出总体分布、单/多标签分组统计，
并与旧语料审计基线对照；本工具不改动任何阈值。
"""

import argparse
import collections
import csv
import hashlib
import json
import math
import os
import statistics
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import audio_features, audio_mood, descriptors, emotion_vector  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import audit_runner  # noqa: E402
from tools.dev.corpus_audit import (  # noqa: E402
    ENERGY_BINS,
    RISE_MIN_GAIN_DB,
    RISE_MIN_SECONDS,
)

ROOT = os.path.dirname(LIB)
DEFAULT_OUT = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audit")
OLD_AUDIT_FINAL = os.path.join(ROOT, "data", "corpus", "audit_final.json")
OLD_AUDIT_60S = os.path.join(ROOT, "data", "corpus", "audit.json")

MASTER_FIELDS = (
    "track_id", "status", "sources", "single_status", "multi_status",
    "single_target", "all_mood_tags", "artist_id", "album_id", "title",
    "artist", "audio_path", "duration", "license", "license_url",
    "audio_md5", "duplicate_md5", "short_lt_60", "long_gt_600",
)


def _stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (_stamp(), message))
    sys.stderr.flush()


def _atomic_json(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _read_manifest(path, source):
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            track_id = (row.get("track_id") or "").strip()
            if not track_id:
                continue
            status = (row.get("status") or "").strip()
            if source == "single":
                tags = [row.get("target_tag") or ""]
                target = tags[0].strip()
            else:
                target = (row.get("target_tag") or "").strip()
                tags = (row.get("tags") or "").split("|")
            tags = [tag.strip() for tag in tags if tag.strip()]
            rows.append({
                "track_id": track_id,
                "status": status,
                "tags": tags,
                "target": target,
                "artist_id": (row.get("artist_id") or "").strip(),
                "album_id": (row.get("album_id") or "").strip(),
                "title": (row.get("title") or "").strip(),
                "artist": (row.get("artist") or "").strip(),
                "audio_path": (row.get("audio_path") or "").strip(),
                "duration": (row.get("duration") or "").strip(),
                "license": (row.get("license") or "").strip(),
                "license_url": (row.get("license_url") or "").strip(),
            })
    return rows


def _safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_master(data_dir, out_dir, hash_audio=True, limit=0):
    single_path = os.path.join(data_dir, "manifest.csv")
    multi_path = os.path.join(data_dir, "manifest_multilabel.csv")
    single_rows = _read_manifest(single_path, "single")
    multi_rows = _read_manifest(multi_path, "multi")
    merged = {}
    for source, rows in (("single", single_rows), ("multi", multi_rows)):
        for row in rows:
            item = merged.setdefault(row["track_id"], {
                "track_id": row["track_id"],
                "sources": [],
                "single_status": "",
                "multi_status": "",
                "single_target": "",
                "tags": set(),
                "artist_id": row["artist_id"],
                "album_id": row["album_id"],
                "title": row["title"],
                "artist": row["artist"],
                "audio_path": row["audio_path"],
                "duration": _safe_float(row["duration"]),
                "license": row["license"],
                "license_url": row["license_url"],
            })
            item["sources"].append(source)
            if source == "single":
                item["single_status"] = row["status"]
                item["single_target"] = row["target"]
            else:
                item["multi_status"] = row["status"]
            item["tags"].update(row["tags"])
            if not item["audio_path"] and row["audio_path"]:
                item["audio_path"] = row["audio_path"]

    master = []
    for track_id in sorted(merged):
        item = merged[track_id]
        statuses = [item["single_status"], item["multi_status"]]
        ok = any(status in ("downloaded", "exists") for status in statuses)
        audio_path = item["audio_path"]
        if audio_path and not os.path.isabs(audio_path):
            audio_path = os.path.join(data_dir, audio_path)
        if not audio_path or not os.path.isfile(audio_path):
            ok = False
        duration = item["duration"]
        master.append({
            "track_id": track_id,
            "status": "success" if ok else "failed",
            "sources": "|".join(item["sources"]),
            "single_status": item["single_status"],
            "multi_status": item["multi_status"],
            "single_target": item["single_target"],
            "all_mood_tags": "|".join(sorted(item["tags"])),
            "artist_id": item["artist_id"],
            "album_id": item["album_id"],
            "title": item["title"],
            "artist": item["artist"],
            "audio_path": audio_path,
            "duration": duration,
            "license": item["license"],
            "license_url": item["license_url"],
            "audio_md5": "",
            "duplicate_md5": "",
            "short_lt_60": "1" if 0 < duration < 60 else "0",
            "long_gt_600": "1" if duration > 600 else "0",
        })
        if limit and len(master) >= limit:
            break

    md5_groups = collections.defaultdict(list)
    if hash_audio:
        for index, row in enumerate(master):
            if row["status"] != "success":
                continue
            try:
                row["audio_md5"] = _md5(row["audio_path"])
                md5_groups[row["audio_md5"]].append(row["track_id"])
            except OSError as exc:
                _log("哈希失败 %s: %s" % (row["track_id"], exc))
            if (index + 1) % 250 == 0:
                _log("音频哈希 %d/%d" % (index + 1, len(master)))
    duplicates = {digest: ids for digest, ids in md5_groups.items() if len(ids) > 1}
    duplicate_ids = set()
    for ids in duplicates.values():
        duplicate_ids.update(ids)
    for row in master:
        row["duplicate_md5"] = row["audio_md5"] if row["audio_md5"] in duplicates else ""

    os.makedirs(out_dir, exist_ok=True)
    master_path = os.path.join(out_dir, "master.csv")
    with open(master_path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MASTER_FIELDS)
        writer.writeheader()
        for row in master:
            out = dict(row)
            out["all_mood_tags"] = row["all_mood_tags"]
            writer.writerow(out)
    success = [row for row in master if row["status"] == "success"]
    failed = [row for row in master if row["status"] != "success"]
    status_counts = collections.Counter()
    for row in master:
        status_counts[row["single_status"] or "none"] += 1
        status_counts["multi:" + (row["multi_status"] or "none")] += 1
    summary = {
        "version": __version__,
        "data_dir": os.path.abspath(data_dir),
        "selected_tracks": len(master),
        "success_tracks": len(success),
        "failed_tracks": len(failed),
        "overlap_tracks": sum(1 for row in master if "|" in row["sources"]),
        "artist_count": len({row["artist_id"] for row in master if row["artist_id"]}),
        "duration": {
            "min": round(min((row["duration"] for row in master), default=0.0), 2),
            "max": round(max((row["duration"] for row in master), default=0.0), 2),
            "short_lt_60": sum(1 for row in master if row["short_lt_60"] == "1"),
            "long_gt_600": sum(1 for row in master if row["long_gt_600"] == "1"),
        },
        "license_missing_success": sum(1 for row in success if not row["license"]),
        "duplicate_md5_groups": len(duplicates),
        "duplicate_md5_tracks": len(duplicate_ids),
        "duplicates": {digest: ids for digest, ids in duplicates.items()},
        "source_status": dict(status_counts),
        "failed_ids": [row["track_id"] for row in failed],
        "short_ids": [row["track_id"] for row in master if row["short_lt_60"] == "1"],
        "long_ids": [row["track_id"] for row in master if row["long_gt_600"] == "1"],
    }
    _atomic_json(os.path.join(out_dir, "master_summary.json"), summary)
    _log("阶段0 完成：selected=%d success=%d failed=%d overlap=%d md5_duplicates=%d" % (
        len(master), len(success), len(failed), summary["overlap_tracks"],
        summary["duplicate_md5_groups"]))
    return master, summary, master_path


def measure(path, title, max_seconds=60.0, full=False):
    features = audio_features.extract(
        path, max_seconds=None if full else max_seconds, full=full)
    report = audio_mood.analyze_features(title, features)
    return {
        "energy": round(report.energy, 4),
        "arousal": round(report.arousal, 4),
        "valence": round(report.valence, 4),
        "dominant": report.dominant,
        "tempo_bpm": round(features.tempo_bpm, 2),
        "centroid_hz": round(features.centroid_hz, 1),
        "low_ratio": round(features.low_ratio, 3),
        "dynamic_db": round(features.dynamic_db, 2),
        "trend_slope": round(features.trend_slope, 3),
        "rise_seconds": round(features.rise_seconds, 2),
        "rise_gain_db": round(features.rise_gain_db, 2),
        "rise": bool(features.rise_seconds >= RISE_MIN_SECONDS
                     and features.rise_gain_db >= RISE_MIN_GAIN_DB),
        "duration": round(features.duration, 2),
        "analyzed_seconds": round(features.analyzed_seconds, 2),
        "rms_db": round(features.rms_db, 2),
        "silence_ratio": round(features.silence_ratio, 4),
        "windows": features.windows,
        "tension": round(descriptors.tension(features), 3),
        "brightness": round(descriptors.timbre_axes(features).get("明亮度", 0.0), 3),
        "harmonicity": round(features.harmonicity, 4),
        "flatness": round(features.flatness, 4),
        "zcr": round(features.zcr, 4),
        "fingerprint": dict(report.fingerprint),
        "mood_vector": emotion_vector.of(report),
    }


def _percentile(values, ratio):
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * ratio
    lower = int(math.floor(position))
    upper = int(math.ceil(position))
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def _stats(values):
    values = [float(value) for value in values]
    if not values:
        return {"n": 0, "min": 0.0, "p10": 0.0, "p50": 0.0, "p90": 0.0, "max": 0.0}
    return {
        "n": len(values),
        "min": round(min(values), 4),
        "p10": round(_percentile(values, 0.10), 4),
        "p50": round(_percentile(values, 0.50), 4),
        "p90": round(_percentile(values, 0.90), 4),
        "max": round(max(values), 4),
    }


def _energy_histogram(values):
    counts = [0] * (len(ENERGY_BINS) - 1)
    for value in values:
        counts[min(len(counts) - 1, max(0, int(value * 10)))] += 1
    return {
        "%.1f-%.1f" % (ENERGY_BINS[i], ENERGY_BINS[i + 1]): counts[i]
        for i in range(len(counts))
    }


def _energy_coarse(values):
    total = float(len(values)) or 1.0
    bins = [
        ("0.0-0.2", sum(1 for v in values if v < 0.2)),
        ("0.2-0.4", sum(1 for v in values if 0.2 <= v < 0.4)),
        ("0.4-0.6", sum(1 for v in values if 0.4 <= v < 0.6)),
        ("0.6-0.8", sum(1 for v in values if 0.6 <= v < 0.8)),
        ("0.8-1.0", sum(1 for v in values if v >= 0.8)),
    ]
    return {label: round(count / total, 4) for label, count in bins}


def _band_shares(values, bands):
    total = float(len(values)) or 1.0
    counts = collections.Counter()
    for value in values:
        label = bands[-1][1]
        for limit, name in bands:
            if limit is None or value < limit:
                label = name
                break
        counts[label] += 1
    return {label: round(counts.get(label, 0) / total, 4)
            for _limit, label in bands}


def summarize_tracks(tracks):
    tracks = [track for track in tracks if track and "error" not in track]
    if not tracks:
        return {"n": 0}
    energies = [t["energy"] for t in tracks]
    dynamic = [t["dynamic_db"] for t in tracks]
    trends = [t["trend_slope"] for t in tracks]
    return {
        "n": len(tracks),
        "energy": _stats(energies),
        "energy_histogram": _energy_histogram(energies),
        "energy_coarse": _energy_coarse(energies),
        "dynamic_db": _stats(dynamic),
        "dynamic_bands": _band_shares(dynamic, descriptors.TRACK_DYNAMIC_BANDS),
        "rise_share": round(sum(1 for t in tracks if t.get("rise")) / float(len(tracks)), 4),
        "trend_slope": _stats(trends),
        "tempo_bpm": _stats([t["tempo_bpm"] for t in tracks]),
        "centroid_hz": _stats([t["centroid_hz"] for t in tracks]),
        "low_ratio": _stats([t["low_ratio"] for t in tracks]),
        "tension": _stats([t.get("tension", 0.0) for t in tracks]),
        "valence": _stats([t["valence"] for t in tracks]),
        "arousal": _stats([t["arousal"] for t in tracks]),
        "short_lt_60": sum(1 for t in tracks if float(t.get("duration", 0.0)) < 60.0),
        "analysed_lt_60": sum(1 for t in tracks if float(t.get("analyzed_seconds", 0.0)) < 60.0),
    }


def _load_old_audit(path, label):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    tracks = data.get("tracks") or []
    return {
        "label": label,
        "path": os.path.relpath(path, ROOT),
        "version": data.get("version"),
        "params": data.get("params"),
        "summary": summarize_tracks(tracks),
    }


def _tag_summary(rows, key):
    grouped = collections.defaultdict(list)
    for row in rows:
        tags = row.get(key) or []
        if isinstance(tags, str):
            tags = [tag for tag in tags.split("|") if tag]
        for tag in tags:
            grouped[tag].append(row)
    out = {}
    for tag in sorted(grouped):
        items = grouped[tag]
        out[tag] = {
            "count": len(items),
            "energy_coarse": _energy_coarse([item["energy"] for item in items]),
            "energy": _stats([item["energy"] for item in items]),
            "dynamic_bands": _band_shares(
                [item["dynamic_db"] for item in items], descriptors.TRACK_DYNAMIC_BANDS),
            "rise_share": round(sum(1 for item in items if item.get("rise")) / len(items), 4),
            "tempo_bpm": _stats([item["tempo_bpm"] for item in items]),
            "centroid_hz": _stats([item["centroid_hz"] for item in items]),
            "low_ratio": _stats([item["low_ratio"] for item in items]),
            "tension": _stats([item.get("tension", 0.0) for item in items]),
        }
    return out


def run_audit(master, out_dir, seconds=60.0, jobs=4, chunk_size=100):
    success = [row for row in master if row["status"] == "success"]
    tasks = [(row["audio_path"], row["track_id"], float(seconds), False)
             for row in success if row["audio_path"]]
    cache_path = os.path.join(out_dir, "audit_%gs_cache.json" % float(seconds))
    _log("阶段1 开始：%d 首，窗口 %.0fs，jobs=%d" % (len(tasks), seconds, jobs))
    results = []
    done = 0
    for start in range(0, len(tasks), max(1, chunk_size)):
        chunk = tasks[start:start + chunk_size]
        results.extend(audit_runner.run_measures(
            chunk, measure, jobs=jobs, cache_path=cache_path,
            worker_spec="tools.dev.mtg_audit:measure"))
        done += len(chunk)
        _log("审计进度 %d/%d" % (done, len(tasks)))
    by_id = {}
    for (path, track_id, _seconds, _full), result in zip(tasks, results):
        if isinstance(result, dict) and "error" not in result:
            by_id[track_id] = result
        else:
            _log("审计失败 %s: %s" % (track_id, result))
    tracks = []
    for row in success:
        result = by_id.get(row["track_id"])
        if not result:
            continue
        item = dict(row)
        item.update(result)
        item["tags_list"] = [tag for tag in row["all_mood_tags"].split("|") if tag]
        item["single_target"] = row["single_target"]
        tracks.append(item)

    single_rows = [t for t in tracks if t.get("single_target")]
    multi_rows = [t for t in tracks if t.get("tags_list")]
    document = {
        "kind": "mtg-corpus-audit",
        "version": __version__,
        "params": {
            "seconds": seconds, "full": False, "jobs": jobs,
            "chunk_size": chunk_size, "feature_policy": "production-60s",
        },
        "master": {
            "selected_tracks": len(master),
            "success_tracks": len(success),
            "audit_tracks": len(tracks),
        },
        "overall": summarize_tracks(tracks),
        "by_single_tag": _tag_summary(single_rows, "single_target"),
        "by_multi_tag": _tag_summary(multi_rows, "tags_list"),
        "label_note": "multi-label tags are positive-only annotations; absent tag is not a reliable negative",
        "baselines": {
            "old_313": _load_old_audit(OLD_AUDIT_FINAL, "old_audit_final"),
            "old_303_60s": _load_old_audit(OLD_AUDIT_60S, "old_audit_60s"),
        },
    }
    _atomic_json(os.path.join(out_dir, "audit_60s.json"), document)
    _write_audit_report(os.path.join(out_dir, "audit_60s_report.txt"), document)
    _log("阶段1 完成：成功审计 %d，产物 %s" % (
        len(tracks), os.path.join(out_dir, "audit_60s.json")))
    return document


def _write_audit_report(path, document):
    lines = []
    overall = document["overall"]
    lines.append("MTG-Jamendo 60 秒分布审计")
    lines.append("曲目：%s；分析：%s" % (
        document["master"]["success_tracks"], document["master"]["audit_tracks"]))
    lines.append("")
    lines.append("总体分布")
    lines.append("energy p10/p50/p90: %.3f / %.3f / %.3f" % (
        overall["energy"]["p10"], overall["energy"]["p50"], overall["energy"]["p90"]))
    lines.append("energy 粗分档: %s" % overall["energy_coarse"])
    lines.append("dynamic bands: %s" % overall["dynamic_bands"])
    lines.append("rise_share: %.3f" % overall["rise_share"])
    lines.append("trend_slope p50/p90: %.3f / %.3f" % (
        overall["trend_slope"]["p50"], overall["trend_slope"]["p90"]))
    lines.append("tempo p10/p50/p90: %.1f / %.1f / %.1f" % (
        overall["tempo_bpm"]["p10"], overall["tempo_bpm"]["p50"],
        overall["tempo_bpm"]["p90"]))
    lines.append("centroid p10/p50/p90: %.1f / %.1f / %.1f" % (
        overall["centroid_hz"]["p10"], overall["centroid_hz"]["p50"],
        overall["centroid_hz"]["p90"]))
    lines.append("low_ratio p10/p50/p90: %.3f / %.3f / %.3f" % (
        overall["low_ratio"]["p10"], overall["low_ratio"]["p50"],
        overall["low_ratio"]["p90"]))
    lines.append("tension p10/p50/p90: %.3f / %.3f / %.3f" % (
        overall["tension"]["p10"], overall["tension"]["p50"],
        overall["tension"]["p90"]))
    lines.append("duration <60s / analyzed<60s: %d / %d" % (
        overall["short_lt_60"], overall["analysed_lt_60"]))
    lines.append("")
    lines.append("基线与分档对照")
    for name, baseline in document["baselines"].items():
        if not baseline:
            continue
        summary = baseline["summary"]
        lines.append("%s: n=%s params=%s" % (
            name, summary.get("n"), baseline.get("params")))
        lines.append("  能量粗分档 %s" % summary.get("energy_coarse"))
        lines.append("  动态 %s；走向 %.3f" % (
            summary.get("dynamic_bands"), summary.get("rise_share", 0.0)))
    lines.append("")
    lines.append("按单标签（仅用于有明确目标的分布对照）")
    by_tag = document["by_single_tag"]
    for tag in sorted(by_tag):
        item = by_tag[tag]
        short = tag.split("---", 1)[-1]
        lines.append("%-18s n=%-3d energy_p50=%.3f %s dynamic=%s rise=%.2f" % (
            short, item["count"], item["energy"]["p50"], item["energy_coarse"],
            item["dynamic_bands"], item["rise_share"]))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTG-Jamendo 主表整理与 60 秒分布审计")
    parser.add_argument("--data-dir", default=r"D:\训练样本\MTG训练集")
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--seconds", type=float, default=60.0)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--chunk-size", type=int, default=100)
    parser.add_argument("--skip-audio-hash", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="调试用，只取前 N 首")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--audit-only", action="store_true")
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    master_path = os.path.join(args.out, "master.csv")
    if args.audit_only and os.path.isfile(master_path):
        with open(master_path, encoding="utf-8-sig", newline="") as handle:
            master = list(csv.DictReader(handle))
        for row in master:
            row["duration"] = _safe_float(row.get("duration"))
            row["short_lt_60"] = row.get("short_lt_60") == "1" or (
                0 < row["duration"] < 60)
            row["long_gt_600"] = row.get("long_gt_600") == "1" or row["duration"] > 600
    else:
        master, _summary, _master_path = build_master(
            args.data_dir, args.out, hash_audio=not args.skip_audio_hash, limit=args.limit)
    if args.prepare_only:
        return 0
    run_audit(master, args.out, seconds=args.seconds, jobs=args.jobs,
              chunk_size=args.chunk_size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
