"""报告渲染：终端、Markdown、JSON。"""

import json
import unicodedata
from dataclasses import asdict

from . import descriptors, emotion
from .version import __version__

SPARK_LEVELS = "▁▂▃▄▅▆▇█"
NEUTRAL_MARK = "·"
RULE = "─" * 68
HEAD_RULE = "═" * 68


def _char_width(ch):
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text):
    return sum(_char_width(ch) for ch in text)


def pad(text, width, align="left"):
    """按显示宽度（中文占两格）补空格。"""
    gap = width - display_width(text)
    if gap <= 0:
        return text
    if align == "right":
        return " " * gap + text
    if align == "center":
        left = gap // 2
        return " " * left + text + " " * (gap - left)
    return text + " " * gap


def bar(value, lo, hi, width=10):
    if hi <= lo:
        return "█" * width
    ratio = (value - lo) / float(hi - lo)
    ratio = min(1.0, max(0.0, ratio))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def sparkline(values):
    """把一串 [-1, 1] 的效价映射成字符曲线；无证据处用 · 占位。"""
    out = []
    for item in values:
        if isinstance(item, tuple):
            value, has_emotion = item
        else:
            value, has_emotion = item, True
        if not has_emotion:
            out.append(NEUTRAL_MARK)
            continue
        idx = int(round((value + 1.0) * 0.5 * (len(SPARK_LEVELS) - 1)))
        out.append(SPARK_LEVELS[min(len(SPARK_LEVELS) - 1, max(0, idx))])
    return "".join(out)


def signed(value, digits=2):
    return ("%+.*f" % (digits, value))


def percent(value, digits=1):
    return ("%." + str(digits) + "f%%") % (value * 100.0)


def _mixture_line(mixture):
    return " · ".join("%s %s" % (name, percent(share)) for name, share in mixture)


def _polarity_line(polarities):
    return "正向 %s · 负向 %s · 中性 %s" % (
        percent(polarities["positive"], 0),
        percent(polarities["negative"], 0),
        percent(polarities["neutral"], 0),
    )


def _confidence_word(confidence):
    if confidence >= 0.75:
        return "高"
    if confidence >= 0.5:
        return "中"
    if confidence >= 0.3:
        return "偏低"
    return "低"


def _format_label(audio):
    container = audio.get("container") or "WAV"
    codec = audio.get("codec") or ""
    return ("%s %s" % (container, codec)).strip()


def _scale_line(report):
    """返回素材规模行。"""
    audio = report.audio or {}
    if report.source_kind == "audio":
        channels = "立体声" if audio.get("channels", 1) > 1 else "单声道"
        start = audio.get("segment_start", 0.0)
        end = audio.get("segment_end", 0.0)
        duration = audio.get("duration", 0.0)
        if start > 0.01 or abs(end - duration) > 0.05:
            window = "分析 %.1f~%.1f 秒" % (start, end)
        else:
            window = "分析 %.1f 秒" % audio.get("analyzed_seconds", 0.0)
        return " 音频     %.1f 秒（%s）· %d Hz · %s · %s" % (
            duration,
            window,
            audio.get("analysis_rate", 0),
            channels,
            _format_label(audio),
        )
    if report.source_kind == "sections":
        segments = report.segments or []
        duration = sum(float(item.get("weight_seconds", 0.0)) for item in segments)
        return " 分段     %d 段 / %.1f 秒（由结构化文本定义）" % (
            len(segments),
            duration,
        )
    return " 音频     %.1f 秒（分析 %.1f 秒）· %d Hz · %s" % (
        audio.get("duration", 0.0),
        audio.get("analyzed_seconds", 0.0),
        audio.get("analysis_rate", 0),
        _format_label(audio),
    )


def _audio_block(audio, scope="track"):
    """音频特征小节（时长已在表头给过，这里不重复）。"""
    lines = [RULE, " 音频特征"]
    if audio.get("tempo_source") == "manual":
        lines.append("   %s %.0f BPM（手动指定，自动检测为 %.0f）· 起音 %.1f 次/秒" % (
            pad("速度", 10),
            audio.get("tempo_bpm", 0.0),
            audio.get("tempo_detected", 0.0),
            audio.get("onset_rate", 0.0),
        ))
    else:
        lines.append("   %s %.0f BPM · 节拍稳定 %.2f · 起音 %.1f 次/秒" % (
            pad("速度", 10),
            audio.get("tempo_bpm", 0.0),
            audio.get("tempo_strength", 0.0),
            audio.get("onset_rate", 0.0),
        ))
    dynamic_value = (audio.get("frame_dynamic_db", audio.get("dynamic_db", 0.0))
                     if scope == "section"
                     else audio.get("dynamic_db", 0.0))
    dynamic_label = "段内跨度" if scope == "section" else "动态范围"
    lines.append("   %s %.1f dBFS · %s %.1f dB" % (
        pad("响度", 10),
        audio.get("rms_db", 0.0),
        dynamic_label,
        dynamic_value,
    ))
    lines.append("   %s 质心 %.0f Hz · 高频占比 %.0f%% · 过零 %.0f 次/秒" % (
        pad("音色", 10),
        audio.get("centroid_hz", 0.0),
        audio.get("high_ratio", 0.0) * 100.0,
        audio.get("zcr", 0.0),
    ))
    if audio.get("key_source") == "manual":
        lines.append("   %s %s（手动指定，自动判定为 %s）" % (
            pad("调式", 10),
            audio.get("key", "未知"),
            audio.get("key_detected") or "—",
        ))
    else:
        lines.append("   %s %s · 明确度 %.2f" % (
            pad("调式", 10),
            audio.get("key", "未知"),
            audio.get("mode_strength", 0.0),
        ))
    cue_items = audio.get("cues") or []
    if cue_items:
        text = " · ".join("%s%s" % (item["name"], item["effect"]) for item in cue_items[:6])
        lines.append("   %s %s" % (pad("线索", 10), text))
    return lines


def _descriptor_block(report):
    """返回描述特征行。"""
    items = report.descriptors or []
    if not items:
        return []
    lines = [RULE, " 描述特征（不参与情绪计算）"]
    for (_source, group), group_items in descriptors.group_by_source(items):
        values = " · ".join(item["value"] for item in group_items)
        details = "；".join(item["detail"] for item in group_items)
        lines.append("   %s %s  %s" % (pad(group, 12), pad(values, 20), details))
    return lines


def _confidence_block(report):
    """返回把握信息行。"""
    lines = []
    if report.mixture and len(report.mixture) > 1:
        runner_up, share = report.mixture[1]
        lines.append(" 标签把握  %.2f（次选 %s %s）"
                     % (report.label_confidence, runner_up, percent(share, 0)))
    elif report.mixture:
        lines.append(" 标签把握  %.2f" % report.label_confidence)
    dims = report.dimension_confidence or {}
    if dims:
        lines.append(" 维度把握  效价 %.2f · 唤醒 %.2f"
                     % (dims.get("valence", 0.0), dims.get("arousal", 0.0)))
    return lines


def _segments_block(report):
    """分段情绪：整首平均会把副歌和主歌抹平，这里给逐段的结论。"""
    segments = report.segments or []
    if not segments:
        return []
    spans = {round(segment["end"] - segment["start"], 3) for segment in segments}
    if len(spans) == 1:
        title = " 分段情绪（%d 段 × %.1f 秒）" % (len(segments), spans.pop())
    else:
        total = sum(segment["end"] - segment["start"] for segment in segments)
        title = " 分段情绪（%d 段 · 共 %.1f 秒）" % (len(segments), total)
    lines = [RULE, title]
    lines.append("   %s %s %s %s %s %s" % (
        pad("段落", 10), pad("区间", 15), pad("效价", 6, "right"),
        pad("唤醒", 5, "right"), pad("能量", 5, "right"), "主导情绪"))
    for segment in segments:
        label = segment.get("title") or "%02d" % segment["index"]
        lines.append(
            "   %s %s %s %s %s %s"
            % (
                pad(str(label), 10),
                pad("%.1f~%.1fs" % (segment["start"], segment["end"]), 15),
                pad(signed(segment["valence"]), 6, "right"),
                pad("%.2f" % segment["arousal"], 5, "right"),
                pad("%.2f" % segment.get("energy", 0.0), 5, "right"),
                segment["dominant"],
            )
        )
    curve = sparkline([(segment["valence"], segment["dominant"] != "未判定") for segment in segments])
    if curve:
        lines.append("   曲线  %s" % curve)
    return lines


def render_text(report, source=""):
    lines = []
    title = report.title or source or "未命名"
    lines.append(HEAD_RULE)
    lines.append(" 音乐情绪分析 · %s" % title)
    lines.append(HEAD_RULE)

    if source:
        lines.append(" 文件     %s" % source)
    lines.append(_scale_line(report))
    lines.append(RULE)

    rows = [
        ("效价", signed(report.valence), emotion.polarity_label(report.valence),
         bar(report.valence, -1.0, 1.0)),
        ("唤醒", "%.2f" % report.arousal, emotion.arousal_label(report.arousal) + "唤醒",
         bar(report.arousal, 0.0, 1.0)),
        ("能量", "%.2f" % report.energy, descriptors.energy_label(report.energy),
         bar(report.energy, 0.0, 1.0)),
        ("强度", "%.2f" % report.intensity, "情绪密度",
         bar(report.intensity, 0.0, 1.0)),
        ("置信", "%.2f" % report.confidence, _confidence_word(report.confidence),
         bar(report.confidence, 0.0, 1.0)),
    ]
    for name, value, word, blocks in rows:
        lines.append(" %s  %s  %s  %s" % (pad(name, 6), pad(value, 8), pad(word, 12), blocks))

    if report.audio:
        lines.extend(_audio_block(report.audio, getattr(report, "tag_scope", "track")))
    lines.extend(_descriptor_block(report))

    lines.append(RULE)
    lines.append(" 主导情绪  %s" % report.description)
    lines.extend(_confidence_block(report))
    texture = report.texture or {}
    if texture.get("summary"):
        lines.append(" 音色速写  %s" % texture["summary"])
    if texture.get("signature"):
        lines.append(" 质地标签  %s" % texture["signature"])
    lines.append(" 情绪象限  %s" % emotion.quadrant(report.valence, report.arousal))
    groups = report.tag_groups or emotion.tag_groups(
        report.tags, scope=getattr(report, "tag_scope", "track"))
    music_tags = groups.get("emotion", [])
    scene_tags = groups.get("scene", [])
    if music_tags:
        lines.append(" 音乐标签  %s" % " ".join("#" + tag for tag in music_tags))
    if scene_tags:
        lines.append(" 场景标签  %s" % " ".join("#" + tag for tag in scene_tags))
    if report.mixture:
        lines.append(" 情绪构成  %s" % _mixture_line(report.mixture))
    lines.append(" 效价分布  %s" % _polarity_line(report.polarities))
    instruments = getattr(report, "instruments", None)
    if instruments and instruments.get("instruments"):
        names = " ".join("%s(%.2f)" % (item.get("name"), item.get("confidence", 0.0))
                         for item in instruments["instruments"])
        lines.append(" 器乐识别  %s" % names)
    if instruments and instruments.get("status") not in (None, "ok"):
        status_words = {
            "uncertain": "证据不足（仅候选）",
            "no_strong_match": "未达到稳定门槛",
            "filtered": "结果被策略过滤",
        }
        lines.append(" 器乐状态  %s" % status_words.get(
            instruments.get("status"), instruments.get("status")))
    if instruments and instruments.get("uncertain"):
        lines.append(" 器乐候选  %s" % " ".join(
            "%s(%.2f,支持%.2f)" % (item.get("name"), item.get("confidence", 0.0),
                                   item.get("window_support", 0.0))
            for item in instruments["uncertain"]))
    if instruments and instruments.get("policy"):
        policy = instruments["policy"]
        lines.append(" 器乐策略  白名单=%s 黑名单=%s" % (
            ",".join(policy.get("whitelist") or []) or "-",
            ",".join(policy.get("blacklist") or []) or "-"))
    if instruments and instruments.get("suppressed"):
        lines.append(" 器乐过滤  %s" % " ".join(
            "%s(%.2f,%s)" % (item.get("name"), item.get("confidence", 0.0),
                             item.get("reason", ""))
            for item in instruments["suppressed"]))

    lines.extend(_segments_block(report))

    lines.append(RULE)
    lines.append(" 结论      %s" % report.summary)
    lines.append(RULE)
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------
def render_markdown(report, source=""):
    title = report.title or source or "未命名"
    out = ["# 情绪分析 · %s" % title, ""]
    if source:
        out.append("> 来源：`%s`" % source)
        out.append("")
    out.append("| 指标 | 数值 | 说明 |")
    out.append("| --- | --- | --- |")
    out.append("| 效价 | %s | %s |" % (signed(report.valence), emotion.polarity_label(report.valence)))
    out.append("| 唤醒度 | %.2f | %s唤醒 |" % (report.arousal, emotion.arousal_label(report.arousal)))
    out.append("| 能量 | %.2f | %s（响度 + 起音密度 + 低频重量，不参与效价/唤醒度） |"
               % (report.energy, descriptors.energy_label(report.energy)))
    out.append("| 强度 | %.2f | 情绪密度 |" % report.intensity)
    out.append("| 置信度 | %.2f | %s |" % (report.confidence, _confidence_word(report.confidence)))
    out.append("| 主导情绪 | %s | 象限：%s |" % (report.description, emotion.quadrant(report.valence, report.arousal)))
    texture = report.texture or {}
    if texture.get("summary"):
        out.append("| 音色速写 | %s | 描述层属性，不参与情绪打分 |" % texture["summary"])
    if texture.get("signature"):
        out.append("| 质地标签 | %s | 由描述层取值拼成 |" % texture["signature"])
    if report.label_distribution:
        out.append("| 标签分布 | %s | 按时长占比 |" % " · ".join(
            "%s %s" % (item["label"], percent(item["share"], 0))
            for item in report.label_distribution
        ))
    groups = report.tag_groups or emotion.tag_groups(
        report.tags, scope=getattr(report, "tag_scope", "track"))
    out.append("| 音乐标签 | %s | |" % " ".join(
        "`#%s`" % tag for tag in groups.get("emotion", [])
    ))
    if groups.get("scene"):
        out.append("| 场景标签 | %s | |" % " ".join(
            "`#%s`" % tag for tag in groups["scene"]
        ))
    out.append("| 情绪构成 | %s | |" % _mixture_line(report.mixture))
    out.append("| 效价分布 | %s | |" % _polarity_line(report.polarities))
    if report.mixture:
        runner_up = ""
        if len(report.mixture) > 1:
            runner_up = "次选 %s %s" % (report.mixture[1][0], percent(report.mixture[1][1], 0))
        out.append("| 标签把握 | %.2f | %s |" % (report.label_confidence, runner_up))
    dims = report.dimension_confidence or {}
    if dims:
        out.append("| 维度把握 | 效价 %.2f · 唤醒 %.2f | 分维度置信 |"
                   % (dims.get("valence", 0.0), dims.get("arousal", 0.0)))
    out.append("")

    audio = report.audio or {}
    out.append("音频：%.1f 秒（分析 %.1f 秒）· %d Hz · %s。"
               % (audio.get("duration", 0.0), audio.get("analyzed_seconds", 0.0),
                  audio.get("analysis_rate", 0), _format_label(audio)))
    out.append("")

    if report.audio:
        out.append("## 音频特征")
        out.append("")
        out.append("| 特征 | 数值 |")
        out.append("| --- | --- |")
        audio = report.audio
        tempo_note = "（手动指定）" if audio.get("tempo_source") == "manual" else ""
        out.append("| 速度 | %.0f BPM%s（稳定度 %.2f） |"
                   % (audio.get("tempo_bpm", 0.0), tempo_note, audio.get("tempo_strength", 0.0)))
        out.append("| 起音密度 | %.1f 次/秒 |" % audio.get("onset_rate", 0.0))
        dynamic = (audio.get("frame_dynamic_db", audio.get("dynamic_db", 0.0))
                   if getattr(report, "tag_scope", "track") == "section"
                   else audio.get("dynamic_db", 0.0))
        dynamic_label = "段内跨度" if getattr(report, "tag_scope", "track") == "section" else "整曲动态"
        out.append("| 响度 | %.1f dBFS（%s %.1f dB） |" % (audio.get("rms_db", 0.0), dynamic_label, dynamic))
        out.append("| 音色 | 质心 %.0f Hz，高频占比 %.0f%%，过零 %.0f 次/秒 |"
                   % (audio.get("centroid_hz", 0.0), audio.get("high_ratio", 0.0) * 100.0,
                      audio.get("zcr", 0.0)))
        if audio.get("key_source") == "manual":
            out.append("| 调式 | %s（手动指定，自动判定为 %s） |"
                       % (audio.get("key", "未知"), audio.get("key_detected") or "—"))
        else:
            out.append("| 调式 | %s（明确度 %.2f） |"
                       % (audio.get("key", "未知"), audio.get("mode_strength", 0.0)))
        out.append("")

    if report.descriptors:
        out.append("## 描述特征（不参与情绪计算）")
        out.append("")
        out.append("| 来源 | 分组 | 取值 | 明细 |")
        out.append("| --- | --- | --- | --- |")
        for item in report.descriptors:
            out.append("| 音频 | %s | %s | %s |"
                       % (item.get("group", ""), item.get("value", ""), item.get("detail", "")))
        out.append("")

    if report.segments:
        out.append("## 分段情绪")
        out.append("")
        out.append("| # | 区间 | 效价 | 唤醒 | 能量 | 主导情绪 | 置信 |")
        out.append("| --- | --- | --- | --- | --- | --- | --- |")
        for segment in report.segments:
            out.append("| %d | %.1f~%.1fs | %s | %.2f | %.2f | %s | %.2f |"
                       % (segment["index"], segment["start"], segment["end"],
                          signed(segment["valence"]), segment["arousal"],
                          segment.get("energy", 0.0),
                          segment["dominant"], segment["confidence"]))
        out.append("")

    instruments = getattr(report, "instruments", None)
    if instruments and instruments.get("instruments"):
        out.append("## 器乐识别")
        out.append("")
        out.append("、".join("%s（%.2f）" % (item.get("name"), item.get("confidence", 0.0))
                            for item in instruments["instruments"]))
        out.append("")
        if instruments.get("uncertain"):
            out.append("候选（窗口支持率不足）：%s" % "、".join(
                "%s（%.2f，支持 %.2f）" % (item.get("name"), item.get("confidence", 0.0),
                                         item.get("window_support", 0.0))
                for item in instruments["uncertain"]))
            out.append("")
        if instruments.get("status") not in (None, "ok"):
            out.append("状态：%s" % instruments.get("status"))
            out.append("")
        if instruments.get("suppressed"):
            out.append("过滤：%s" % "、".join(
                "%s（%s）" % (item.get("name"), item.get("reason", ""))
                for item in instruments["suppressed"]))
            out.append("")
    out.append("## 结论")
    out.append("")
    out.append(report.summary)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# JSON
# --------------------------------------------------------------------------
def to_dict(report, source=""):
    data = asdict(report)
    data["source"] = source
    data["version"] = __version__
    data["labels"] = {
        "polarity": emotion.polarity_label(report.valence),
        "arousal": emotion.arousal_label(report.arousal),
        "quadrant": emotion.quadrant(report.valence, report.arousal),
    }
    instruments = getattr(report, "instruments", None)
    if instruments is not None:
        data["instruments"] = instruments
    return data


def render_json(report, source="", indent=2):
    return json.dumps(to_dict(report, source), ensure_ascii=False, indent=indent)


__all__ = [
    "render_text", "render_markdown", "render_json", "to_dict",
    "sparkline", "bar", "pad", "display_width",
]
