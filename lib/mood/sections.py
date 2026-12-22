"""结构化分段解析、分析与汇总。"""

import json
import os
import re

from . import descriptors
from . import emotion
from . import report as report_mod
from .aggregate import (
    SCENE_TRACK_SHARE,
    global_tags as _global_tags,
    label_distribution as _label_distribution,
    summarize as summarize_sections,
)
from .model import MoodReport
from .audio_errors import AudioError
from .audio_features import features_from_source, validate_bpm, validate_key
from .audio_mood import analyze_features
from .audiofile import read_audio
from .version import __version__

# 最短段长（秒）
MIN_SECTION_SECONDS = 0.5

# 小于此值的重叠/空隙视为标注误差
OVERLAP_EPSILON = 0.01

_RANGE_SEPARATOR = re.compile(r"\s*[-\u2013\u2014~]\s*")
_KNOWN_PARAMS = ("bpm", "key")
# 参数分隔：逗号，或空白后紧跟已知参数名
_PARAM_SEPARATOR = re.compile(
    r"[,，]|\s+(?=(?:%s)\s*=)" % "|".join(_KNOWN_PARAMS), re.IGNORECASE
)


class SectionError(AudioError):
    """结构化文本格式错误或区间不可分析。"""


def parse_timestamp(text):
    """把 `12.5` / `0:12.5` / `1:01.44` / `1:02:03` 解析成秒。"""
    raw = (text or "").strip()
    if not raw:
        raise SectionError("时间戳为空")
    if ":" not in raw:
        try:
            seconds = float(raw)
        except ValueError:
            raise SectionError("无法解析时间：%r" % text)
        if seconds < 0:
            raise SectionError("时间不能为负数：%r" % text)
        return seconds

    parts = raw.split(":")
    if len(parts) == 2:
        hours, minutes_text, seconds_text = 0, parts[0], parts[1]
    elif len(parts) == 3:
        hours_text, minutes_text, seconds_text = parts
        try:
            hours = int(hours_text)
        except ValueError:
            raise SectionError("无法解析小时：%r" % text)
    else:
        raise SectionError("时间格式应为 分:秒 或 时:分:秒：%r" % text)

    try:
        minutes = int(minutes_text)
    except ValueError:
        raise SectionError("无法解析分钟：%r" % text)
    try:
        seconds = float(seconds_text)
    except ValueError:
        raise SectionError("无法解析秒：%r" % text)

    if hours < 0 or not (0 <= minutes < 60):
        raise SectionError("分钟应在 0~59 之间：%r" % text)
    if not (0 <= seconds < 60):
        raise SectionError("秒应在 0~59 之间：%r" % text)
    return hours * 3600 + minutes * 60 + seconds


def parse_range(text):
    """解析 `0:00-0:12.1` 这样的区间，返回 (起始秒, 结束秒)。"""
    parts = _RANGE_SEPARATOR.split((text or "").strip())
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise SectionError("区间格式应为 起始-结束：%r" % text)
    start = parse_timestamp(parts[0])
    end = parse_timestamp(parts[1])
    if start >= end:
        raise SectionError("区间起点必须早于终点：%r" % text)
    return start, end


def _parse_params(parts, number):
    """解析区间后面的附加参数，例如 `, bpm=120, key=Gm`。"""
    params = {}
    for part in parts:
        if not part.strip():
            continue
        if "=" not in part:
            raise SectionError("第 %d 行的附加参数缺少 '='：%r" % (number, part))
        key, value = part.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if key not in _KNOWN_PARAMS:
            raise SectionError(
                "第 %d 行有不认识的参数 %r（目前只支持 %s）"
                % (number, key, " / ".join(_KNOWN_PARAMS))
            )
        if key == "bpm":
            try:
                params[key] = validate_bpm(value)
            except ValueError as exc:
                raise SectionError("第 %d 行的 bpm 不合法：%s" % (number, exc))
        else:
            try:
                validate_key(value)
            except ValueError as exc:
                raise SectionError("第 %d 行的 key 不合法：%s" % (number, exc))
            # 存原始写法，交给特征层再解析一次（校验已在上一步做过）
            params[key] = value
    return params


def parse_sections(text):
    """把整份结构化文本解析成 [{title, start, end, bpm?, line}]。"""
    # Windows 记事本保存的 UTF-8 常带 BOM，先去掉再按行解析
    text = (text or "").lstrip("\ufeff")
    sections = []
    for number, line in enumerate(text.splitlines(), start=1):
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        if "=" not in raw:
            raise SectionError("第 %d 行缺少 '='：%r" % (number, line))
        title, body = raw.split("=", 1)
        title = title.strip()
        if not title:
            raise SectionError("第 %d 行的标题为空" % number)

        pieces = _PARAM_SEPARATOR.split(body)
        start, end = parse_range(pieces[0])
        section = {"title": title, "start": start, "end": end, "line": number}
        section.update(_parse_params(pieces[1:], number))
        sections.append(section)
    if not sections:
        raise SectionError("结构化文本里没有任何分段")
    return sections


def load_sections(path, encoding="utf-8"):
    try:
        with open(path, "r", encoding=encoding) as handle:
            text = handle.read()
    except OSError as exc:
        raise SectionError("无法读取结构化文本 %s：%s" % (path, exc))
    return parse_sections(text)


def format_seconds(value):
    text = "%.3f" % float(value)
    text = text.rstrip("0").rstrip(".")
    return text or "0"


def format_range(start, end):
    return "%s-%s" % (format_seconds(start), format_seconds(end))


# --------------------------------------------------------------------------
# 覆盖度：重叠 / 空隙 / 乱序
# --------------------------------------------------------------------------
def _coverage(entries, audio_duration):
    """计算各段的覆盖权重与重叠/空隙/乱序信息。"""
    spans = [(entry["start"], entry["end"], index) for index, entry in enumerate(entries)]
    ordered = sorted(spans, key=lambda item: (item[0], item[1]))

    weights = [0.0] * len(entries)
    points = sorted({point for start, end, _ in spans for point in (start, end)})
    for left, right in zip(points, points[1:]):
        width = right - left
        if width <= 0:
            continue
        middle = (left + right) / 2.0
        covering = [index for start, end, index in spans if start <= middle < end]
        if not covering:
            continue
        share = width / len(covering)
        for index in covering:
            weights[index] += share

    covered = sum(weights)
    first_start = min(entry["start"] for entry in entries)
    last_end = max(entry["end"] for entry in entries)
    span = max(0.0, last_end - first_start)
    sum_duration = sum(entry["end"] - entry["start"] for entry in entries)

    overlaps = []
    for i in range(len(spans)):
        for j in range(i + 1, len(spans)):
            start = max(spans[i][0], spans[j][0])
            end = min(spans[i][1], spans[j][1])
            if end - start <= OVERLAP_EPSILON:
                continue
            overlaps.append({
                "between": [entries[spans[i][2]]["title"], entries[spans[j][2]]["title"]],
                "start": round(start, 3),
                "end": round(end, 3),
                "duration": round(end - start, 3),
            })
    overlaps.sort(key=lambda item: item["start"])

    gaps = []
    cursor = first_start
    for start, end, _ in ordered:
        if start - cursor > OVERLAP_EPSILON:
            gaps.append({
                "start": round(cursor, 3),
                "end": round(start, 3),
                "duration": round(start - cursor, 3),
            })
        cursor = max(cursor, end)

    out_of_order = any(spans[i][0] < spans[i - 1][0] for i in range(1, len(spans)))

    info = {
        "audio_duration": round(audio_duration, 3),
        "span_duration": round(span, 3),
        "covered_duration": round(covered, 3),
        "sum_duration": round(sum_duration, 3),
        "coverage_ratio": round(covered / span, 4) if span > 0 else 0.0,
        "audio_coverage": round(covered / audio_duration, 4) if audio_duration > 0 else 0.0,
        "overlaps": overlaps,
        "gaps": gaps,
        "out_of_order": out_of_order,
    }
    return weights, info


def check_coverage(entries, coverage):
    """严格模式：重叠 / 空隙 / 乱序都直接报错。"""
    if coverage["overlaps"]:
        item = coverage["overlaps"][0]
        raise SectionError(
            "分段存在重叠：%s 与 %s 在 %.2f~%.2fs 重叠 %.2fs（严格模式要求严格分区）"
            % (item["between"][0], item["between"][1],
               item["start"], item["end"], item["duration"])
        )
    if coverage["gaps"]:
        item = coverage["gaps"][0]
        raise SectionError(
            "分段之间存在空隙：%.2f~%.2fs 共 %.2fs 未被覆盖（严格模式要求严格分区）"
            % (item["start"], item["end"], item["duration"])
        )
    if coverage["out_of_order"]:
        raise SectionError("分段的起点不是递增的，请按时间顺序书写（严格模式）")


# --------------------------------------------------------------------------
# 汇总
# --------------------------------------------------------------------------
def _polarities(valence):
    positive = min(1.0, max(0.0, (valence + 1.0) / 2.0))
    return {"positive": round(positive, 4), "negative": round(1.0 - positive, 4), "neutral": 0.0}


def _highlight(entry):
    return {
        "title": entry["title"],
        "range": format_range(entry["start"], entry["end"]),
        "valence": entry["report"].valence,
        "arousal": entry["report"].arousal,
    }


def aggregate(entries, weights, coverage, title=""):
    """把各段结论按时间轴覆盖加权汇总成 MoodReport，并给出跨段对比。"""
    covered = coverage["covered_duration"] or 1.0
    shares = [weight / covered for weight in weights]

    valence = sum(share * entry["report"].valence for share, entry in zip(shares, entries))
    arousal = sum(share * entry["report"].arousal for share, entry in zip(shares, entries))
    intensity = sum(share * entry["report"].intensity for share, entry in zip(shares, entries))
    confidence = sum(share * entry["report"].confidence for share, entry in zip(shares, entries))
    energy = sum(share * getattr(entry["report"], "energy", 0.0)
                 for share, entry in zip(shares, entries))

    summary = summarize_sections(entries, weights)

    segments = []
    for index in sorted(range(len(entries)), key=lambda item: entries[item]["start"]):
        entry = entries[index]
        segments.append({
            "index": index + 1,
            "title": entry["title"],
            "start": round(entry["start"], 2),
            "end": round(entry["end"], 2),
            "share": round(shares[index], 3),
            "weight_seconds": round(weights[index], 3),
            "valence": entry["report"].valence,
            "arousal": entry["report"].arousal,
            "energy": round(getattr(entry["report"], "energy", 0.0), 4),
            "features": entry.get("features") or {},
            "fingerprint": getattr(entry["report"], "fingerprint", None) or {},
            "dominant": entry["report"].dominant,
            "confidence": entry["report"].confidence,
        })

    dims = {"valence": 0.0, "arousal": 0.0}
    for share, entry in zip(shares, entries):
        for key in dims:
            dims[key] += share * (entry["report"].dimension_confidence or {}).get(key, 0.0)

    report = MoodReport(
        title=title,
        valence=round(valence, 4),
        arousal=round(arousal, 4),
        intensity=round(intensity, 4),
        confidence=round(confidence, 4),
        dominant=summary["dominant"],
        description=summary["description"],
        mixture=summary["mixture"],
        tags=summary["tags"],
        polarities=_polarities(valence),
        summary="",
        source_kind="sections",
        tag_weights=summary["tag_weights"],
        tag_groups=summary["tag_groups"],
        tag_scope=summary["tag_scope"],
        label_state=summary["label_state"],
        label_margin=summary["label_margin"],
        label_confidence=summary["label_confidence"],
        dimension_confidence={key: round(value, 3) for key, value in dims.items()},
        segments=segments,
        tied=summary["tied"],
        texture=summary["texture"],
        label_distribution=summary["label_distribution"],
        dominant_source=summary["dominant_source"],
        energy=round(energy, 4),
        fingerprint=summary["fingerprint"],
    )
    return report, _contrast(entries), _highlights(entries)


def _decided(entries):
    return [entry for entry in entries if entry["report"].label_state != "undecided"]


def _contrast(entries):
    decided = _decided(entries) or entries
    valences = [entry["report"].valence for entry in decided]
    arousals = [entry["report"].arousal for entry in decided]
    valence_range = max(valences) - min(valences) if valences else 0.0
    arousal_range = max(arousals) - min(arousals) if arousals else 0.0
    return {
        "valence_range": round(valence_range, 4),
        "arousal_range": round(arousal_range, 4),
        "consistent": valence_range < 0.25 and arousal_range < 0.25,
    }


def _highlights(entries):
    """极端段与最大转变。转变按时间顺序比较，不按书写顺序。"""
    decided = _decided(entries)
    if not decided:
        return {}
    highlights = {
        "most_intense": _highlight(max(decided, key=lambda entry: entry["report"].arousal)),
        "most_positive": _highlight(max(decided, key=lambda entry: entry["report"].valence)),
        "most_negative": _highlight(min(decided, key=lambda entry: entry["report"].valence)),
    }
    timeline = sorted(
        [entry for entry in entries if entry["report"].label_state != "undecided"],
        key=lambda entry: entry["start"],
    )
    shifts = list(zip(timeline, timeline[1:]))
    if shifts:
        left, right = max(
            shifts,
            key=lambda pair: abs(pair[1]["report"].valence - pair[0]["report"].valence),
        )
        highlights["largest_shift"] = {
            "from": left["title"],
            "to": right["title"],
            "delta_valence": round(right["report"].valence - left["report"].valence, 4),
            "delta_arousal": round(right["report"].arousal - left["report"].arousal, 4),
        }
    return highlights


def _summary_text(entries, report, contrast, coverage):
    names = " / ".join(entry["title"] for entry in sorted(entries, key=lambda item: item["start"]))
    parts = "，".join(
        "%s %s" % (entry["title"], entry["report"].dominant)
        for entry in sorted(entries, key=lambda item: item["start"])
    )
    if coverage["overlaps"]:
        overlap_seconds = sum(item["duration"] for item in coverage["overlaps"])
        scope = "覆盖 %.1f 秒（%d 段合计 %.1f 秒，重叠 %.1f 秒）" % (
            coverage["covered_duration"], len(entries), coverage["sum_duration"], overlap_seconds,
        )
    elif coverage["gaps"]:
        scope = "覆盖 %.1f 秒（占标注范围 %s）" % (
            coverage["covered_duration"], "%d%%" % int(round(coverage["coverage_ratio"] * 100)),
        )
    else:
        scope = "共 %.1f 秒" % coverage["covered_duration"]

    if report.tied:
        tail = "整体在 %s 之间难以区分（%s）" % (
            " / ".join(report.tied),
            " · ".join("%s %.0f%%" % (item["label"], item["share"] * 100.0)
                       for item in report.label_distribution[:3]),
        )
    elif report.label_distribution:
        others = " · ".join(
            "%s %.0f%%" % (item["label"], item["share"] * 100.0)
            for item in report.label_distribution[1:3]
        )
        tail = "整体以%s为主（占 %.0f%% 时长%s）" % (
            report.dominant,
            report.label_distribution[0]["share"] * 100.0,
            "，次为 " + others if others else "",
        )
    else:
        tail = "整体以%s为主" % report.dominant
    if contrast["consistent"]:
        tail += "，段间情绪基本一致"
    else:
        tail += "，段间起伏明显（效价跨度 %.2f）" % contrast["valence_range"]
    return "「%s」%d 段%s：%s；%s。" % (names, len(entries), scope, parts, tail)


# --------------------------------------------------------------------------
# 全曲参照与对账（--whole）
# --------------------------------------------------------------------------
RECONCILE_TOLERANCE = 0.15     # 对账时认为"坐标基本一致"的容差


def _label_names(report):
    """把主导（或并列）标签取成集合；未判定不算标签。"""
    names = report.tied or [report.dominant]
    return {name for name in names if name and name != "未判定"}


def _music_tags(report):
    groups = report.tag_groups or {}
    return set(groups.get("emotion", []))


def _scene_tags(report):
    return set((report.tag_groups or {}).get("scene", []))


def _snapshot(report):
    return {
        "valence": report.valence,
        "arousal": report.arousal,
        "energy": report.energy,
        "intensity": report.intensity,
        "confidence": report.confidence,
        "dominant": report.dominant,
        "description": report.description,
        "music_tags": sorted(_music_tags(report)),
        "scene_tags": sorted(_scene_tags(report)),
    }


def reconcile(whole_report, sections_report, coverage=None, section_bpms=False,
              section_keys=False):
    """返回 wholeReport 与分段汇总的对账信息。"""
    whole = _snapshot(whole_report)
    sections = _snapshot(sections_report)
    delta = {
        "valence": round(sections_report.valence - whole_report.valence, 4),
        "arousal": round(sections_report.arousal - whole_report.arousal, 4),
        "energy": round(sections_report.energy - whole_report.energy, 4),
    }
    whole_labels = _label_names(whole_report)
    section_labels = _label_names(sections_report)
    whole_music, section_music = _music_tags(whole_report), _music_tags(sections_report)
    whole_scene, section_scene = _scene_tags(whole_report), _scene_tags(sections_report)

    coordinates_close = all(abs(value) <= RECONCILE_TOLERANCE for value in delta.values())
    labels_overlap = bool(whole_labels & section_labels)

    notes = []
    if not labels_overlap:
        notes.append(
            "主导情绪不同：全曲单次「%s」vs 分段汇总「%s」"
            % (whole_report.dominant, sections_report.dominant)
        )
    if not coordinates_close:
        notes.append(
            "坐标差超过 %.2f：效价 %+.2f / 唤醒 %+.2f / 能量 %+.2f"
            % (RECONCILE_TOLERANCE, delta["valence"], delta["arousal"], delta["energy"])
        )
    if coverage and coverage.get("coverage_ratio", 1.0) < 0.999:
        notes.append(
            "分段只覆盖 %.0f%% 的时长，全曲参照包含未标注的部分"
            % (coverage["coverage_ratio"] * 100.0)
        )
    if section_bpms:
        notes.append("分段里有手动 bpm，全曲参照用的是同一条命令的 bpm 或自动检测，速度线索可能对不上")
    if section_keys:
        notes.append("分段里有手动 key，全曲参照用的是同一条命令的 --key 或自动判定，调性线索可能对不上")

    return {
        "whole": whole,
        "sections": sections,
        "delta": delta,
        "agreement": {
            "dominant": whole_report.dominant == sections_report.dominant,
            "labels": labels_overlap,
            "coordinates": coordinates_close,
        },
        "only_whole": {
            "music_tags": sorted(whole_music - section_music),
            "scene_tags": sorted(whole_scene - section_scene),
        },
        "only_sections": {
            "music_tags": sorted(section_music - whole_music),
            "scene_tags": sorted(section_scene - whole_scene),
        },
        "notes": notes,
        "policy": "两侧标签各自列出：不合并、不平均、不互相覆盖（--whole 只做参照与对账）",
    }


def _whole_report(src, title, bpm, key=None):
    """整首单次分析：作为分段结论的参照系（scope=track）。"""
    features = features_from_source(src, bpm=bpm, full=True, key=key)
    return analyze_features(title, features, scope="track")


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------
def analyze_sections(audio_path, sections, bpm=None, key=None, raw=None, decoder=None,
                     allow_transcode=True, title=None, strict=False, whole=False):
    """逐段分析并汇总，返回 JSON 文档。"""
    if not sections:
        raise SectionError("结构化文本里没有任何分段")

    src = read_audio(audio_path, raw=raw, decoder=decoder, allow_transcode=allow_transcode)
    analysis = {}
    entries = []

    for index, section in enumerate(sections):
        start = section["start"]
        end = section["end"]
        if start >= src.duration:
            raise SectionError(
                "第 %d 段「%s」的起点 %.2fs 超出音频时长 %.2fs"
                % (index + 1, section["title"], start, src.duration)
            )
        clipped = min(end, src.duration)
        if clipped - start < MIN_SECTION_SECONDS:
            raise SectionError(
                "第 %d 段「%s」的有效长度不足 %.1f 秒"
                % (index + 1, section["title"], MIN_SECTION_SECONDS)
            )
        section_bpm = section.get("bpm", bpm)
        section_key = section.get("key", key)
        features = features_from_source(src, start=start, end=clipped, bpm=section_bpm,
                                        full=True, key=section_key)
        report = analyze_features(section["title"], features, scope="section")
        analysis[str(index)] = {
            "title": section["title"],
            "range": format_range(start, clipped),
            "report": report_mod.to_dict(report, audio_path),
        }
        entries.append({
            "title": section["title"],
            "start": start,
            "end": clipped,
            "report": report,
            "features": descriptors.section_features(features),
        })

    weights, coverage = _coverage(entries, src.duration)
    if strict:
        check_coverage(entries, coverage)

    report, contrast, highlights = aggregate(
        entries, weights, coverage, title=title or os.path.basename(audio_path)
    )
    report.summary = _summary_text(entries, report, contrast, coverage)

    final = report_mod.to_dict(report, audio_path)
    final["total_duration"] = coverage["covered_duration"]
    # 汇总的逐段小结改名为 sections
    final["sections"] = final.pop("segments", [])
    final["contrast"] = contrast
    final["highlights"] = highlights
    final["coverage"] = coverage

    document = {
        "source": os.path.abspath(audio_path),
        "version": __version__,
        "section_count": len(entries),
        "analysis": analysis,
        "finalReport": final,
    }
    if whole:
        whole_report = _whole_report(src, title or os.path.basename(audio_path), bpm, key)
        document["wholeReport"] = report_mod.to_dict(whole_report, audio_path)
        document["reconcile"] = reconcile(
            whole_report, report, coverage,
            section_bpms=any("bpm" in section for section in sections),
            section_keys=any("key" in section for section in sections),
        )
    return document


def write_document(document, path):
    """把分段文档写成 JSON 文件（可视化交给 viewer.html）。"""
    directory = os.path.dirname(os.path.abspath(path))
    if directory and not os.path.isdir(directory):
        os.makedirs(directory, exist_ok=True)
    payload = json.dumps(document, ensure_ascii=False, indent=2)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)
    return path


__all__ = [
    "SectionError", "parse_timestamp", "parse_range", "parse_sections", "load_sections",
    "analyze_sections", "aggregate", "check_coverage", "format_seconds", "format_range",
    "write_document", "reconcile", "MIN_SECTION_SECONDS", "OVERLAP_EPSILON",
    "RECONCILE_TOLERANCE",
]
