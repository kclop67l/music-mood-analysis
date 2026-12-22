#!/usr/bin/env python3
"""库模式：扫描、聚类与索引导出。"""

import argparse
import csv
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import emotion_vector, fingerprint, vectors  # noqa: E402
from mood.media import MediaError, analyze_job, collect  # noqa: E402
from mood.version import __version__  # noqa: E402

# 默认相似度阈值（按校准语料聚类结构确定；语料或向量定义变更时需重新校准）
DEFAULT_THRESHOLDS = {"timbre": 0.89, "mood": 0.93}
DEFAULT_THRESHOLD = DEFAULT_THRESHOLDS["timbre"]   # 旧名字，指向音色默认值


def default_threshold(by="timbre"):
    return DEFAULT_THRESHOLDS.get(by, DEFAULT_THRESHOLDS["timbre"])


def _vector_space(by):
    """选哪一套向量：timbre = 音色指纹（七维），mood = 情绪向量（两维）。"""
    if by == "mood":
        return {
            "extract": emotion_vector.of,
            "dimensions": emotion_vector.DIMENSIONS,
            "note": "情绪向量（V/A 两维，不含音色）",
        }
    return {
        "extract": lambda report: dict(report.fingerprint),
        "dimensions": fingerprint.DIMENSIONS,
        "note": "音色指纹（七维，不含效价/唤醒）",
    }


def vector_of(track, by="timbre"):
    """取某套向量；旧索引只有 `vector` 字段时按它当时声明的空间认。"""
    vectors = track.get("vectors") or {}
    if by in vectors:
        return vectors[by] or {}
    # 旧调用/旧索引没有声明空间时，按当前请求的空间认这个 vector
    if track.get("vector") and track.get("by", by) == by:
        return track["vector"]
    return {}


def scan(paths, max_seconds=None, audio_options=None, by="timbre"):
    """分析所有输入，返回 (曲目列表, 失败列表)。曲目按路径排序、序号从 1 开始。"""
    space = _vector_space(by)
    jobs = collect(paths)
    tracks = []
    failed = []
    seen = set()
    for job in jobs:
        audio = os.path.abspath(job["audio"])
        if audio in seen:
            continue
        seen.add(audio)
        try:
            source, report = analyze_job(job, max_seconds=max_seconds, audio_options=audio_options)
        except (ValueError, OSError, RuntimeError) as exc:
            failed.append({"path": audio, "error": str(exc)})
            continue
        tracks.append({
            "source": audio,
            "title": report.title or os.path.splitext(os.path.basename(audio))[0],
            "duration": (report.audio or {}).get("duration", 0.0),
            "dominant": report.dominant,
            "energy": report.energy,
            "tags": list(report.tags),
            "vectors": {
                "timbre": fingerprint.of(report),
                "mood": emotion_vector.of(report),
            },
            "vector": space["extract"](report),
        })
    tracks.sort(key=lambda item: item["source"])
    for index, track in enumerate(tracks, start=1):
        track["index"] = index
    return tracks, failed


def _mean_vector(dimensions, tracks, members, by="timbre"):
    selected = [vector_of(tracks[index - 1], by) for index in members]
    selected = [vector for vector in selected if vector]
    if not selected:
        return {}
    shared = [name for name in dimensions if all(name in vector for vector in selected)]
    return {name: round(sum(vector[name] for vector in selected) / len(selected), 3)
            for name in shared}


def cluster(tracks, threshold=None, dimensions=fingerprint.DIMENSIONS, by=None):
    """按给定向量聚类，返回排序后的簇列表。"""
    if by is None:
        by = "mood" if tuple(dimensions) == tuple(emotion_vector.DIMENSIONS) else "timbre"
    if threshold is None:
        threshold = default_threshold(by)
    groups = []
    for track in tracks:
        target = vector_of(track, by)
        best = None
        best_score = None
        for group in groups:
            score = vectors.similarity(dimensions, target, group["centroid"])
            if score is None:
                continue
            if best_score is None or score > best_score:
                best, best_score = group, score
        if best is not None and best_score >= threshold:
            best["members"].append(track["index"])
            best["centroid"] = _mean_vector(dimensions, tracks, best["members"], by)
        else:
            groups.append({"members": [track["index"]], "centroid": dict(target)})

    for group in groups:
        group["titles"] = [tracks[index - 1]["title"] for index in group["members"]]
        group["size"] = len(group["members"])
    groups.sort(key=lambda item: (-item["size"], item["titles"][0]))
    for position, group in enumerate(groups, start=1):
        group["index"] = position
        group["label"] = "组 %d" % position
    return groups


def load_index(path):
    """从已有索引里读回曲目（含两套向量），供 `--from-index` 直接重聚类。"""
    with open(path, encoding="utf-8") as handle:
        document = json.load(handle)
    if document.get("kind") != "library":
        raise ValueError("不是库模式索引：%s" % path)
    by = document.get("by", "timbre")
    tracks = []
    for track in document.get("tracks") or []:
        item = {
            "index": track["index"],
            "source": track["source"],
            "title": track["title"],
            "duration": track.get("duration", 0.0),
            "dominant": track.get("dominant", "未判定"),
            "energy": track.get("energy", 0.0),
            "tags": list(track.get("tags") or []),
            "vectors": dict(track.get("vectors") or {}),
            "by": by,
        }
        if track.get("vector") and by not in item["vectors"]:
            item["vectors"][by] = track["vector"]
        if track.get("vector"):
            item["vector"] = track["vector"]
        tracks.append(item)
    tracks.sort(key=lambda item: item["index"])
    return tracks, by


def build_index(tracks, groups, failed, threshold, by="timbre"):
    space = _vector_space(by)
    return {
        "kind": "library",
        "version": __version__,
        "by": by,
        "threshold": round(threshold, 3),
        "dimensions": list(space["dimensions"]),
        "track_count": len(tracks),
        "cluster_count": len(groups),
        "failed": failed,
        "clusters": [
            {
                "index": group["index"],
                "label": group["label"],
                "size": group["size"],
                "titles": group["titles"],
                "members": group["members"],
                "centroid": group["centroid"],
            }
            for group in groups
        ],
        "tracks": [
            {
                "index": track["index"],
                "source": track["source"],
                "title": track["title"],
                "duration": round(track["duration"], 3),
                "dominant": track["dominant"],
                "energy": track["energy"],
                "tags": track["tags"],
                "vectors": dict(track.get("vectors") or {}),
                "vector": vector_of(track, by),
                "cluster": _cluster_of(groups, track["index"]),
            }
            for track in tracks
        ],
    }


def _cluster_of(groups, index):
    for group in groups:
        if index in group["members"]:
            return group["index"]
    return 0


def write_index(document, path):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    payload = json.dumps(document, ensure_ascii=False, indent=2)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
    return path


def write_csv(document, path):
    """索引的表格版：Excel 直接能开（UTF-8 带 BOM，避免中文乱码）。"""
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    dimensions = document["dimensions"]
    header = ["路径", "标题", "时长秒", "主导情绪", "能量", "聚类"] + list(dimensions)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for track in document["tracks"]:
            row = [
                track["source"],
                track["title"],
                "%.1f" % track["duration"],
                track["dominant"],
                "%.2f" % track["energy"],
                track["cluster"],
            ]
            row.extend("%.3f" % track["vector"].get(name, 0.0)
                       for name in dimensions)
            writer.writerow(row)
    return path


def write_playlists(document, directory):
    """每个簇一个 M3U 歌单，返回写出的文件列表。"""
    os.makedirs(directory, exist_ok=True)
    written = []
    for group in document["clusters"]:
        path = os.path.join(directory, "cluster-%02d.m3u" % group["index"])
        lines = ["#EXTM3U"]
        for index in group["members"]:
            track = document["tracks"][index - 1]
            lines.append("#EXTINF:%d,%s" % (int(round(track["duration"])), track["title"]))
            lines.append(track["source"])
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(lines) + "\n")
        written.append(path)
    return written


def _summary(document):
    threshold = document["threshold"]
    note = _vector_space(document.get("by", "timbre"))["note"]
    lines = [
        "库模式 · %d 首 / %d 组（相似度门槛 %.2f，%s）"
        % (document["track_count"], document["cluster_count"], threshold, note),
        " " + "-" * 62,
    ]
    for group in document["clusters"]:
        titles = group["titles"]
        shown = "、".join(titles[:3]) + ("…" if len(titles) > 3 else "")
        lines.append(" %s（%d 首）%s" % (group["label"], group["size"], shown))
    failed = document["failed"] or []
    if failed:
        lines.append(" " + "-" * 62)
        for item in failed[:5]:
            lines.append(" 跳过 %s：%s" % (os.path.basename(item["path"]), item["error"]))
        if len(failed) > 5:
            lines.append(" …… 另有 %d 个被跳过" % (len(failed) - 5))
    return "\n".join(lines)


def _default_out(paths):
    base = os.path.basename(os.path.abspath(paths[0]).rstrip("\\/")) or "library"
    return "%s.library.json" % base


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/library.py",
        description="库模式：批量扫描音频，按向量聚类，导出索引 / CSV / M3U 歌单。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/library.py 音乐目录/\n"
               "  python lib/tools/library.py 音乐目录/ --csv 库.csv --m3u 歌单/\n"
               "  python lib/tools/library.py 音乐目录/ --by mood --threshold 0.9 --full\n"
               "  python lib/tools/library.py --from-index 库.json --by mood\n",
    )
    parser.add_argument("paths", nargs="*", help="音频文件或目录（目录会展开）")
    parser.add_argument("--from-index", metavar="PATH", default=None,
                        help="从已有索引重聚类（不重扫音频；索引里带两套向量）")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="索引 JSON 输出路径（默认 <目录名>.library.json）")
    parser.add_argument("--csv", metavar="PATH", default=None, help="另存一份 CSV 表格")
    parser.add_argument("--m3u", metavar="DIR", default=None, help="按簇输出 M3U 歌单到这个目录")
    parser.add_argument("--by", choices=("timbre", "mood"), default=None,
                        help="用哪套向量聚类：timbre=音色指纹，mood=情绪向量；"
                             "--from-index 时默认沿用索引的 by")
    parser.add_argument("--threshold", type=float, default=None,
                        help="并簇的相似度门槛 0~1（默认音色 %.2f / 情绪 %.2f；越大越细）"
                             % (DEFAULT_THRESHOLDS["timbre"], DEFAULT_THRESHOLDS["mood"]))
    parser.add_argument("--seconds", type=float, default=None,
                        help="每首最多分析多少秒（默认 60，传 0 分析整首）")
    parser.add_argument("--full", action="store_true", help="分析整首（默认只分析前 60 秒）")
    parser.add_argument("--bpm", type=float, default=None, help="统一指定 BPM，覆盖自动检测")
    parser.add_argument("--key", default=None, metavar="KEY",
                        help="统一指定调性，覆盖自动判定（C / Am / F#m / Bb 等）")
    args = parser.parse_args(argv)

    if not args.paths and not args.from_index:
        sys.stderr.write("请给音频路径，或用 --from-index 指定已有索引。\n")
        return 2

    if args.from_index:
        try:
            tracks, index_by = load_index(args.from_index)
        except (OSError, ValueError) as exc:
            sys.stderr.write("%s\n" % exc)
            return 2
        by = args.by or index_by
        failed = []
    else:
        by = args.by or "timbre"
        audio_options = {}
        if args.full:
            audio_options["full"] = True
        if args.bpm is not None:
            audio_options["bpm"] = args.bpm
        if args.key is not None:
            audio_options["key"] = args.key
        try:
            tracks, failed = scan(args.paths, max_seconds=args.seconds,
                                  audio_options=audio_options, by=by)
        except MediaError as exc:
            sys.stderr.write("%s\n" % exc)
            return 2
    if not tracks:
        sys.stderr.write("没有可分析的音频（%d 个被跳过）。\n" % len(failed))
        return 2

    threshold = args.threshold if args.threshold is not None else default_threshold(by)
    if not 0.0 <= threshold <= 1.0:
        sys.stderr.write("--threshold 应在 0~1 之间（收到 %s）。\n" % threshold)
        return 2

    dimensions = _vector_space(by)["dimensions"]
    groups = cluster(tracks, threshold, dimensions, by=by)
    document = build_index(tracks, groups, failed, threshold, by)

    if args.out:
        out_path = args.out
    elif args.from_index:
        out_path = "%s.%s.json" % (os.path.splitext(args.from_index)[0], by)
    else:
        out_path = _default_out(args.paths)
    try:
        write_index(document, out_path)
        if args.csv:
            write_csv(document, args.csv)
        playlists = write_playlists(document, args.m3u) if args.m3u else []
    except OSError as exc:
        sys.stderr.write("写入失败：%s\n" % exc)
        return 2

    print(_summary(document))
    print(" 已写入 %s" % os.path.abspath(out_path))
    if args.csv:
        print(" 表格   %s" % os.path.abspath(args.csv))
    for path in playlists:
        print(" 歌单   %s" % os.path.abspath(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
