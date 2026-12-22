#!/usr/bin/env python3
"""语料审计。"""

import argparse
import csv
import difflib
import json
import math
import os
import re
import sys
import unicodedata

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import descriptors, emotion_vector, fingerprint, vectors  # noqa: E402
from mood.audio_features import (  # noqa: E402
    RISE_MIN_GAIN_DB,
    RISE_MIN_SECONDS,
    extract,
)
from mood.audio_mood import analyze_features  # noqa: E402
from mood.audiofile import AUDIO_EXTENSIONS  # noqa: E402
from mood.report import pad  # noqa: E402
from mood.version import __version__  # noqa: E402
try:
    from tools.dev.audit_runner import run_measures
except ImportError:  # pragma: no cover - 直接以脚本运行时
    from audit_runner import run_measures

DEFAULT_MATCH = 0.55
ENERGY_BINS = [round(0.1 * i, 1) for i in range(11)]
PAIR_THRESHOLDS = (0.75, 0.8, 0.85, 0.9)

STAT_KEYS = ("energy", "arousal", "valence", "tempo_bpm", "centroid_hz",
             "low_ratio", "dynamic_db", "trend_slope", "rise_gain_db")
PHYSICAL_KEYS = ("flatness", "harmonicity", "peak_count", "floor_flatness", "chroma_entropy",
                 "clipping_ratio", "peak_dbfs", "dc_offset", "silence_ratio")
# (描述名, 测量字段, 档位表, 是否取绝对值)
PHYSICAL_BANDS = (
    ("频谱平坦度", "flatness", descriptors.FLATNESS_BANDS, False),
    ("谐波性", "harmonicity", descriptors.HARMONIC_BANDS, False),
    ("谱峰密度", "peak_count", descriptors.PEAK_DENSITY_BANDS, False),
    ("音级分散", "chroma_entropy", descriptors.CHROMA_SPREAD_BANDS, False),
    ("安静帧平坦度", "floor_flatness", descriptors.QUIET_FLATNESS_BANDS, False),
    ("削波", "clipping_ratio", descriptors.CLIPPING_BANDS, False),
    ("峰值", "peak_dbfs", descriptors.PEAK_BANDS, False),
    ("直流偏移", "dc_offset", descriptors.DC_BANDS, True),
    ("静音比例", "silence_ratio", descriptors.SILENCE_BANDS, False),
)


def _norm(text):
    """返回仅含字母数字与 CJK 字符的归一化文本。"""
    text = unicodedata.normalize("NFC", text or "")
    text = text.lower().replace("_", "/").replace("&", " and ")
    text = re.sub(r"[^0-9a-z\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]+", " ", text)
    return " ".join(text.split())


def _score_prepared(haystack, title, artist, candidates):
    """已归一化的评分：包含关系 -> 长度/quick_ratio 预筛 -> ratio。"""
    if not haystack or not title:
        return 0.0
    if title in haystack:
        return 0.98 if artist and artist in haystack else 0.9
    hlen = len(haystack)
    best = 0.0
    for candidate in candidates:
        if haystack == candidate:
            return 1.0
        clen = len(candidate)
        if abs(hlen - clen) > 0.7 * max(hlen, clen):
            continue
        matcher = difflib.SequenceMatcher(None, haystack, candidate)
        if matcher.quick_ratio() < 0.5:
            continue
        best = max(best, matcher.ratio())
    return round(best, 4)


def _score(stem, row):
    haystack = _norm(stem)
    title = _norm(row["query"])
    artist = _norm(row["artist"])
    return _score_prepared(
        haystack, title, artist,
        ("%s %s" % (artist, title), "%s %s" % (title, artist)),
    )


def load_rows(paths):
    rows = []
    for path in paths:
        with open(path, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if not row.get("query") or not row.get("artist"):
                    continue
                rows.append({
                    "stratum": row.get("stratum", "").strip(),
                    "query": row["query"].strip(),
                    "artist": row["artist"].strip(),
                    "note": row.get("note", "").strip(),
                })
    return rows


def scan_files(root):
    files = []
    for base, _dirs, names in os.walk(root):
        for name in sorted(names):
            if os.path.splitext(name)[1].lower() in AUDIO_EXTENSIONS:
                files.append(os.path.join(base, name))
    return sorted(files)


def load_aliases(path):
    """加载别名表：{file: 语料行}。"""
    aliases = []
    if not path:
        return aliases
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if not row.get("file"):
                continue
            aliases.append({
                "file": row["file"].strip(),
                "stratum": row.get("stratum", "").strip(),
                "query": row.get("query", "").strip(),
                "artist": row.get("artist", "").strip(),
                "note": row.get("note", "").strip(),
            })
    return aliases


def _alias_for(stem, aliases):
    haystack = _norm(stem)
    best = None
    for alias in aliases:
        key = _norm(alias["file"])
        if not key:
            continue
        if key == haystack or (len(key) >= 4 and key in haystack):
            if best is None or len(key) > len(_norm(best["file"])):
                best = alias
    return best


def match(files, rows, threshold=DEFAULT_MATCH, aliases=None):
    """贪心一对一匹配；评分矩阵只算一遍，贪心与歧义检查复用。"""
    aliases = aliases or []
    aliased = []
    used_files = set()
    for path in files:
        stem = os.path.splitext(os.path.basename(path))[0]
        alias = _alias_for(stem, aliases)
        if alias is None:
            continue
        used_files.add(path)
        aliased.append({"file": path, "row": alias, "score": 1.0, "alias": True})

    remaining = [path for path in files if path not in used_files]
    prepared_rows = []
    for row in rows:
        title = _norm(row["query"])
        artist = _norm(row["artist"])
        prepared_rows.append((
            title, artist,
            ("%s %s" % (artist, title), "%s %s" % (title, artist)),
            frozenset(("%s %s" % (artist, title)).split()),
        ))

    haystacks = [_norm(os.path.splitext(os.path.basename(path))[0]) for path in remaining]
    file_tokens = [frozenset(haystack.split()) for haystack in haystacks]
    scores = []
    for haystack, tokens in zip(haystacks, file_tokens):
        row_scores = []
        for title, artist, candidates, row_tokens in prepared_rows:
            if not (tokens & row_tokens) and title not in haystack:
                row_scores.append(0.0)
                continue
            row_scores.append(_score_prepared(haystack, title, artist, candidates))
        scores.append(row_scores)

    scored = []
    for file_index, path in enumerate(remaining):
        row_scores = scores[file_index]
        for row_index, score in enumerate(row_scores):
            if score >= threshold:
                scored.append((score, path, row_index))
    scored.sort(key=lambda item: (-item[0], item[1]))

    pairs = list(aliased)
    used_rows = set()
    for score, path, index in scored:
        if path in used_files or index in used_rows:
            continue
        used_files.add(path)
        used_rows.add(index)
        pairs.append({"file": path, "row": rows[index], "score": score})

    # 别名命中的语料行也算已用，避免被误报为缺失
    by_key = {(row["query"], row["artist"]): index for index, row in enumerate(rows)}
    for pair in aliased:
        index = by_key.get((pair["row"]["query"], pair["row"]["artist"]))
        if index is not None:
            used_rows.add(index)

    file_index_of = {path: index for index, path in enumerate(remaining)}
    ambiguous = []
    for pair in pairs:
        if pair.get("alias"):
            continue
        file_index = file_index_of.get(pair["file"])
        if file_index is None:
            continue
        row_scores = scores[file_index]
        alternatives = [
            (row_scores[index], index) for index, row in enumerate(rows)
            if row is not pair["row"] and row_scores[index] >= pair["score"] - 0.05
        ]
        if alternatives:
            ambiguous.append({
                "file": pair["file"],
                "chosen": "%s - %s" % (pair["row"]["query"], pair["row"]["artist"]),
                "score": pair["score"],
                "rivals": ["%s - %s" % (rows[index]["query"], rows[index]["artist"])
                           for _score_value, index in alternatives],
            })

    unmatched_files = [path for path in files if path not in used_files]
    missing_rows = [row for index, row in enumerate(rows) if index not in used_rows]
    return pairs, unmatched_files, missing_rows, ambiguous


def _percentile(values, ratio):
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * ratio
    low = int(math.floor(position))
    high = min(len(ordered) - 1, low + 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _stats(values):
    if not values:
        return {}
    return {
        "n": len(values),
        "min": round(min(values), 4),
        "p10": round(_percentile(values, 0.10), 4),
        "p50": round(_percentile(values, 0.50), 4),
        "p90": round(_percentile(values, 0.90), 4),
        "max": round(max(values), 4),
    }


def measure(path, title, max_seconds=60.0, full=False):
    features = extract(path, max_seconds=None if full else max_seconds, full=full)
    report = analyze_features(title, features)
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
        "flatness": round(features.flatness, 4),
        "harmonicity": round(features.harmonicity, 4),
        "peak_count": round(features.peak_count, 1),
        "floor_flatness": round(features.floor_flatness, 4),
        "chroma_entropy": round(features.chroma_entropy, 3),
        "clipping_ratio": round(features.clipping_ratio, 5),
        "peak_dbfs": round(features.peak_dbfs, 2),
        "dc_offset": round(features.dc_offset, 5),
        "silence_ratio": round(features.silence_ratio, 4),
        "fingerprint": dict(report.fingerprint),
        "mood_vector": emotion_vector.of(report),
    }


def _energy_histogram(values):
    counts = [0] * (len(ENERGY_BINS) - 1)
    for value in values:
        index = min(len(counts) - 1, max(0, int(value * 10)))
        counts[index] += 1
    return {
        "%.1f-%.1f" % (ENERGY_BINS[i], ENERGY_BINS[i + 1]): counts[i]
        for i in range(len(counts))
    }


def _pair_stats(tracks, dimensions, key):
    within, between = [], []
    items = [(track["stratum"], track[key]) for track in tracks if track.get(key)]
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            left_stratum, left = items[i]
            right_stratum, right = items[j]
            score = vectors.similarity(dimensions, left, right)
            if score is None:
                continue
            (within if left_stratum == right_stratum else between).append(score)

    def hit_rate(values, threshold):
        return round(sum(1 for v in values if v >= threshold) / float(len(values)), 3) \
            if values else 0.0

    return {
        "within": _stats(within),
        "between": _stats(between),
        "hit_rates": {
            "within_%s" % threshold: hit_rate(within, threshold)
            for threshold in PAIR_THRESHOLDS
        },
        "hit_rates_between": {
            "between_%s" % threshold: hit_rate(between, threshold)
            for threshold in PAIR_THRESHOLDS
        },
    }


def _stratum_summary(tracks):
    grouped = {}
    for track in tracks:
        grouped.setdefault(track["stratum"], []).append(track)
    summary = []
    for name in sorted(grouped):
        items = grouped[name]
        row = {"stratum": name, "count": len(items),
               "rise_share": round(sum(1 for t in items if t["rise"]) / float(len(items)), 3)}
        for key in STAT_KEYS:
            row[key] = _stats([t[key] for t in items])
        summary.append(row)
    return summary


def _band_label(value, bands):
    for limit, label in bands:
        if limit is None or value < limit:
            return label
    return bands[-1][1]


def _band_shares(values, bands):
    total = float(len(values)) or 1.0
    counts = {label: 0 for _limit, label in bands}
    for value in values:
        counts[_band_label(value, bands)] += 1
    return {label: round(count / total, 3) for label, count in counts.items()}


def _physical_summary(tracks):
    stats = {}
    bands = {}
    for name, key, table, use_abs in PHYSICAL_BANDS:
        values = [abs(track[key]) if use_abs else track[key] for track in tracks]
        stats[key] = _stats(values)
        bands[name] = _band_shares(values, table)
    return {"stats": stats, "bands": bands}


def render_text(document):
    corpus = document["corpus"]
    lines = [
        "语料审计 · %d 首（匹配 %d，未匹配文件 %d，缺失语料 %d）"
        % (corpus["rows"], corpus["matched"], len(corpus["unmatched_files"]),
           len(corpus["missing_rows"])),
        " " + "-" * 78,
        " %s %s %s %s %s %s" % (
            pad("stratum", 18), pad("n", 4), pad("能量 p50(p10-p90)", 20),
            pad("走向↑", 7), pad("质心 p50", 11), pad("低频 p50", 10)),
    ]
    for row in document["strata"]:
        energy = row["energy"]
        lines.append(" %s %s %s %s %s %s" % (
            pad(row["stratum"], 18),
            pad(str(row["count"]), 4),
            pad("%.2f (%.2f–%.2f)" % (energy["p50"], energy["p10"], energy["p90"]), 20),
            pad("%.0f%%" % (row["rise_share"] * 100), 7),
            pad("%.0f" % row["centroid_hz"]["p50"], 11),
            pad("%.2f" % row["low_ratio"]["p50"], 10)))
    overall = document["overall"]
    lines.append(" " + "-" * 78)
    lines.append(" 整体能量  p10 %.2f · p50 %.2f · p90 %.2f" % (
        overall["energy"]["p10"], overall["energy"]["p50"], overall["energy"]["p90"]))
    lines.append(" 能量分布  " + " · ".join(
        "%s:%d" % (key, value) for key, value in overall["energy_histogram"].items()))
    lines.append(" 走向触发  %.0f%%（斜率 p50 %+.2f / p90 %+.2f dB/秒）" % (
        overall["rise_share"] * 100,
        overall["trend_slope"]["p50"], overall["trend_slope"]["p90"]))
    timbre = overall["pairs"]["timbre"]
    mood = overall["pairs"]["mood"]

    def stat_text(stats, key):
        return "%.2f" % stats[key] if key in stats else "—"

    lines.append(" 音色相似  同 stratum p50 %s / 跨 stratum p90 %s" % (
        stat_text(timbre["within"], "p50"), stat_text(timbre["between"], "p90")))
    lines.append(" 情绪相似  同 stratum p50 %s / 跨 stratum p90 %s" % (
        stat_text(mood["within"], "p50"), stat_text(mood["between"], "p90")))
    physical = overall.get("physical")
    if physical:
        lines.append(" 物理描述分布（当前档位占比，校准看这里）")
        for name, _key, _table, _use_abs in PHYSICAL_BANDS:
            shares = physical["bands"].get(name, {})
            text = " · ".join("%s %.0f%%" % (label, share * 100.0)
                              for label, share in shares.items() if share > 0)
            lines.append("   %s %s" % (pad(name, 10), text))
        stats = physical["stats"]
        lines.append(" 测量分位（p10/p50/p90）平坦度 %.3f/%.3f/%.3f · 谱峰 %.1f/%.1f/%.1f · "
                     "音级熵 %.2f/%.2f/%.2f · 安静帧平坦 %.3f/%.3f/%.3f" % (
                         stats["flatness"]["p10"], stats["flatness"]["p50"], stats["flatness"]["p90"],
                         stats["peak_count"]["p10"], stats["peak_count"]["p50"], stats["peak_count"]["p90"],
                         stats["chroma_entropy"]["p10"], stats["chroma_entropy"]["p50"],
                         stats["chroma_entropy"]["p90"],
                         stats["floor_flatness"]["p10"], stats["floor_flatness"]["p50"],
                         stats["floor_flatness"]["p90"]))
        lines.append(" 信号分位（p10/p50/p90）峰值 %.1f/%.1f/%.1f dBFS · 削波 %.2f%%/%.2f%%/%.2f%% · "
                     "直流偏移 %.4f/%.4f/%.4f · 静音 %.1f%%/%.1f%%/%.1f%%" % (
                         stats["peak_dbfs"]["p10"], stats["peak_dbfs"]["p50"], stats["peak_dbfs"]["p90"],
                         stats["clipping_ratio"]["p10"] * 100.0, stats["clipping_ratio"]["p50"] * 100.0,
                         stats["clipping_ratio"]["p90"] * 100.0,
                         stats["dc_offset"]["p10"], stats["dc_offset"]["p50"], stats["dc_offset"]["p90"],
                         stats["silence_ratio"]["p10"] * 100.0, stats["silence_ratio"]["p50"] * 100.0,
                         stats["silence_ratio"]["p90"] * 100.0))
    if corpus["unmatched_files"]:
        lines.append(" 未匹配文件（前 10）：")
        for path in corpus["unmatched_files"][:10]:
            lines.append("   %s" % os.path.basename(path))
    if corpus["missing_rows"]:
        lines.append(" 缺失语料（前 10）：")
        for row in corpus["missing_rows"][:10]:
            lines.append("   %s | %s - %s" % (row["stratum"], row["query"], row["artist"]))
    if corpus["ambiguous"]:
        lines.append(" 歧义匹配（前 5）：")
        for item in corpus["ambiguous"][:5]:
            lines.append("   %s → %s（备选 %s）" % (
                os.path.basename(item["file"]), item["chosen"], "、".join(item["rivals"])))
    return "\n".join(lines)


def write_mapping(pairs, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["文件", "stratum", "歌名", "歌手", "匹配分"])
        for pair in pairs:
            writer.writerow([os.path.basename(pair["file"]), pair["row"]["stratum"],
                             pair["row"]["query"], pair["row"]["artist"], pair["score"]])
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/dev/corpus_audit.py",
        description="语料审计：匹配下载目录与语料 CSV，输出校准所需的分布表。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/dev/corpus_audit.py --dir 校准样本 --corpus data/corpus/seed_queries_v2.csv\n"
               "  python lib/tools/dev/corpus_audit.py --dir 校准样本 --full --out audit.json\n",
    )
    parser.add_argument("--dir", required=True, help="音频目录（递归扫描）")
    parser.add_argument("--corpus", nargs="+", default=[
        os.path.join(ROOT, "data", "corpus", "seed_queries_v2.csv"),
        os.path.join(ROOT, "data", "corpus", "seed_queries_supplement.csv"),
    ], help="一个或多个语料 CSV（默认 v2 + supplement）")
    parser.add_argument("--out", default=None, help="审计 JSON 输出路径")
    parser.add_argument("--mapping", default=None, help="另存一份文件→语料的匹配表 CSV")
    parser.add_argument("--aliases", default=None,
                        help="别名表 CSV（列 file,stratum,query,artist,note）：文件名含 file 片段时直接认作该行")
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="每首分析多少秒（默认 60，与主流程一致）")
    parser.add_argument("--full", action="store_true", help="分析整首")
    parser.add_argument("--match", type=float, default=DEFAULT_MATCH,
                        help="文件名匹配门槛 0~1（默认 %.2f）" % DEFAULT_MATCH)
    parser.add_argument("--jobs", type=int, default=0,
                        help="并行进程数（0=自动，最多 8；1=串行）")
    parser.add_argument("--cache", default=None,
                        help="测量缓存 JSON（可选；文件或参数变化时自动失效）")
    args = parser.parse_args(argv)

    if not os.path.isdir(args.dir):
        sys.stderr.write("目录不存在：%s\n" % args.dir)
        return 2
    if not 0.0 < args.match <= 1.0:
        sys.stderr.write("--match 应在 (0, 1] 之间。\n")
        return 2
    if args.jobs < 0:
        sys.stderr.write("--jobs 不能为负数。\n")
        return 2

    rows = load_rows([path for path in args.corpus if os.path.isfile(path)])
    if not rows:
        sys.stderr.write("语料 CSV 为空或不存在。\n")
        return 2
    files = scan_files(args.dir)
    if not files:
        sys.stderr.write("目录里没有可分析的音频：%s\n" % args.dir)
        return 2

    pairs, unmatched_files, missing_rows, ambiguous = match(
        files, rows, args.match, load_aliases(args.aliases)
    )
    sys.stderr.write("匹配 %d / 文件 %d / 语料 %d\n"
                     % (len(pairs), len(files), len(rows)))

    jobs = args.jobs if args.jobs else min(os.cpu_count() or 1, 8)
    tasks = [(pair["file"], os.path.splitext(os.path.basename(pair["file"]))[0],
              args.seconds, args.full) for pair in pairs]
    sys.stderr.write("分析 %d 首：jobs=%d%s\n" % (
        len(tasks), jobs, "，缓存 " + args.cache if args.cache else ""))

    def progress(done, total, path, cached):
        sys.stderr.write("  [%d/%d]%s %s\n" % (
            done, total, " 缓存" if cached else "", os.path.basename(path)))

    measurements = run_measures(tasks, measure, jobs=jobs,
                                cache_path=args.cache, progress=progress,
                                worker_spec="tools.dev.corpus_audit:measure")
    tracks = []
    failed = []
    for pair, measurement in zip(pairs, measurements):
        if "error" in measurement:
            failed.append({"file": pair["file"], "error": measurement["error"]})
            continue
        track = {
            "file": pair["file"],
            "stratum": pair["row"]["stratum"],
            "query": pair["row"]["query"],
            "artist": pair["row"]["artist"],
            "score": pair["score"],
        }
        track.update(measurement)
        tracks.append(track)

    if not tracks:
        sys.stderr.write("没有成功分析的音频。\n")
        return 2

    energies = [t["energy"] for t in tracks]
    document = {
        "kind": "corpus-audit",
        "version": __version__,
        "params": {"dir": os.path.abspath(args.dir), "seconds": args.seconds,
                   "full": args.full, "match": args.match, "jobs": jobs},
        "corpus": {
            "rows": len(rows), "files": len(files), "matched": len(pairs),
            "analyzed": len(tracks), "failed": failed,
            "unmatched_files": unmatched_files, "missing_rows": missing_rows,
            "ambiguous": ambiguous,
        },
        "overall": {
            "energy": _stats(energies),
            "energy_histogram": _energy_histogram(energies),
            "rise_share": round(sum(1 for t in tracks if t["rise"]) / float(len(tracks)), 3),
            "trend_slope": _stats([t["trend_slope"] for t in tracks]),
            "physical": _physical_summary(tracks),
            "pairs": {
                "timbre": _pair_stats(tracks, fingerprint.DIMENSIONS, "fingerprint"),
                "mood": _pair_stats(tracks, emotion_vector.DIMENSIONS, "mood_vector"),
            },
        },
        "strata": _stratum_summary(tracks),
        "tracks": tracks,
    }

    print(render_text(document))
    if args.out:
        directory = os.path.dirname(os.path.abspath(args.out))
        if directory:
            os.makedirs(directory, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(document, ensure_ascii=False, indent=2))
        print(" 已写入 %s" % os.path.abspath(args.out))
    if args.mapping:
        write_mapping(pairs, args.mapping)
        print(" 匹配表 %s" % os.path.abspath(args.mapping))
    return 0


if __name__ == "__main__":
    sys.exit(main())
