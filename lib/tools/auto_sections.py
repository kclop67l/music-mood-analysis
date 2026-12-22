#!/usr/bin/env python3
"""自动分段草稿（标准版）：检测边界、输出 --struct 文本；--draft 补全缺失 bpm/key。"""

import argparse
import json
import math
import os
import re
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import dsp  # noqa: E402
from mood.audio_features import (  # noqa: E402
    TARGET_RATE, _mixdown, features_from_source, validate_bpm, validate_key,
)
from mood.audiofile import read_audio  # noqa: E402
from mood.sections import MIN_SECTION_SECONDS, parse_sections  # noqa: E402
from mood.version import __version__  # noqa: E402

FRAME_WINDOW = 1.5        # 帧长（秒）：装得下一个乐句的响度起伏
FRAME_HOP = 0.5           # 步进（秒）：决定边界的最高分辨率
DEFAULT_MIN_SECONDS = 8.0  # 两段之间至少隔这么久，避免把一次鼓点切成两段
DEFAULT_SIGMA = 1.0       # 新颖度门槛：均值 + k 个标准差
CONFIDENCE_SPAN = 2.0     # 高出门槛 2σ（约合绝对 z≈3）记满 1.0
DEFAULT_MIN_CONFIDENCE = 0.15  # 默认置信门槛（经验值）
NEIGHBOURS = 2            # 每侧参与比较的帧数
FFT_SIZE = 1024           # 频谱质心的分析窗（约 0.19 秒，够分辨明暗）
BAND = (20.0, 2000.0)     # 与主链路一致的公共频段

SILENCE_DB = -55.0

# 与 mood.sections 的段内参数切分口径一致（逗号，或空白后紧跟 bpm=/key=）
_DRAFT_PARAM_SPLIT = re.compile(r"[,，]|\s+(?=(?:bpm|key)\s*=)", re.IGNORECASE)


def _frame_features(mix, rate, window, hop, fft_size=FFT_SIZE):
    """逐帧取特征，返回 [(t_center, (rms_db, centroid, zcr)), ...]。"""
    win = max(1, int(round(window * rate)))
    step = max(1, int(round(hop * rate)))
    if len(mix) < win:
        return []
    hann = dsp.hann_window(fft_size)
    freqs = [index * rate / float(fft_size) for index in range(fft_size // 2)]
    features = []
    start = 0
    while start + win <= len(mix):
        frame = mix[start:start + win]
        power = sum(value * value for value in frame) / float(win)
        rms = math.sqrt(max(power, 0.0))
        rms_db = 20.0 * math.log10(rms) if rms > 1e-6 else -80.0

        # 频谱只取帧中心的一小段，成本可控；统计量不受影响
        slice_start = max(0, (win - fft_size) // 2)
        chunk = frame[slice_start:slice_start + fft_size]
        if len(chunk) < fft_size:
            chunk = chunk + [0.0] * (fft_size - len(chunk))
        magnitudes = dsp.magnitude_spectrum(chunk, hann, fft_size)
        centroid = dsp.spectral_centroid(magnitudes, freqs, BAND[0], BAND[1])

        changes = sum(1 for left, right in zip(chunk, chunk[1:])
                      if (left >= 0.0) != (right >= 0.0))
        zcr = changes / (fft_size / float(rate))

        center = (start + win / 2.0) / float(rate)
        features.append((center, (rms_db, centroid, zcr)))
        start += step
    return features


def _standardize(features):
    """各维 z 标准化，让"响度、质心、过零"三个量纲平等参与比较。"""
    count = len(features)
    if not count:
        return []
    dims = len(features[0])
    means = [sum(item[dim] for item in features) / count for dim in range(dims)]
    stds = []
    for dim in range(dims):
        variance = sum((item[dim] - means[dim]) ** 2 for item in features) / count
        stds.append(math.sqrt(variance) or 1.0)
    return [[(item[dim] - means[dim]) / stds[dim] for dim in range(dims)]
            for item in features]


def _novelty(normalized, neighbours=NEIGHBOURS):
    """相邻帧的新颖度：前 neighbours 帧均值与后 neighbours 帧均值之间的欧氏距离。"""
    count = len(normalized)
    novelty = [0.0] * count
    if count < 2:
        return novelty
    dims = len(normalized[0])
    for index in range(count):
        left = normalized[max(0, index - neighbours):index]
        right = normalized[index:index + neighbours]
        if not left or not right:
            continue
        left_mean = [sum(item[dim] for item in left) / len(left) for dim in range(dims)]
        right_mean = [sum(item[dim] for item in right) / len(right) for dim in range(dims)]
        novelty[index] = math.sqrt(
            sum((left_mean[dim] - right_mean[dim]) ** 2 for dim in range(dims))
        )
    return novelty


def _smooth(values, radius=2):
    if not values:
        return []
    out = []
    for index in range(len(values)):
        low = max(0, index - radius)
        high = min(len(values), index + radius + 1)
        out.append(sum(values[low:high]) / float(high - low))
    return out


def _peaks(novelty, sigma):
    """局部极大且超过 均值 + kσ 的位置，按强度降序；同时返回门槛与标准差。"""
    if len(novelty) < 3:
        return [], 0.0, 1.0
    mean = sum(novelty) / len(novelty)
    variance = sum((value - mean) ** 2 for value in novelty) / len(novelty)
    std = math.sqrt(variance) or 1e-6
    floor = mean + sigma * std
    peaks = []
    for index in range(1, len(novelty) - 1):
        value = novelty[index]
        if value <= floor:
            continue
        if value < novelty[index - 1] or value < novelty[index + 1]:
            continue
        peaks.append((index, value))
    peaks.sort(key=lambda item: (-item[1], item[0]))
    return peaks, floor, std


def detect(features, duration, min_seconds=DEFAULT_MIN_SECONDS, sigma=DEFAULT_SIGMA):
    """从逐帧特征里挑边界，返回 (sections, boundaries, candidates)。"""
    normalized = _standardize([item[1] for item in features])
    novelty = _smooth(_novelty(normalized))
    centers = [item[0] for item in features]
    peaks, floor, std = _peaks(novelty, sigma)

    # 帧 i 与 i-1 之间是边界，时间取两帧中心的中点
    def peak_time(index):
        return (centers[index - 1] + centers[index]) / 2.0

    candidates = []
    for index, strength in peaks:
        time = peak_time(index)
        # 置信度 = (strength - floor) / (2σ)，截断到 [0,1]
        confidence = min(1.0, max(0.0, (strength - floor) / (CONFIDENCE_SPAN * std)))
        candidates.append({
            "time": round(time, 2),
            "novelty": round(strength, 3),
            "confidence": round(confidence, 3),
            "used": False,
        })

    chosen = []
    for item in candidates:
        time = item["time"]
        if time < min_seconds or duration - time < min_seconds:
            continue
        if any(abs(time - other["time"]) < min_seconds for other in chosen):
            continue
        item["used"] = True
        chosen.append(item)
    chosen.sort(key=lambda item: item["time"])

    cuts = [0.0] + [item["time"] for item in chosen] + [round(duration, 2)]
    sections = []
    for position in range(len(cuts) - 1):
        start, end = cuts[position], cuts[position + 1]
        if end - start < MIN_SECTION_SECONDS:
            continue
        sections.append({
            "index": len(sections) + 1,
            "title": "段 %d" % (len(sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })
    return sections, chosen, candidates


def prune_boundaries(sections, boundaries, min_confidence):
    """按置信门槛裁剪边界并返回 (sections, kept, merged)。"""
    kept = [item for item in boundaries if item["confidence"] >= min_confidence]
    dropped = [item for item in boundaries if item["confidence"] < min_confidence]
    for item in boundaries:
        item["kept"] = item["confidence"] >= min_confidence
    if not dropped:
        return sections, kept, []

    duration = sections[-1]["end"] if sections else 0.0
    cuts = [0.0] + [item["time"] for item in kept] + [duration]
    merged_sections = []
    for position in range(len(cuts) - 1):
        start, end = cuts[position], cuts[position + 1]
        if end - start < MIN_SECTION_SECONDS:
            continue
        merged_sections.append({
            "index": len(merged_sections) + 1,
            "title": "段 %d" % (len(merged_sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })

    merged = []
    for item in dropped:
        left = next((entry for entry in sections if abs(entry["end"] - item["time"]) < 0.02), None)
        right = next((entry for entry in sections if abs(entry["start"] - item["time"]) < 0.02), None)
        host = next((entry for entry in merged_sections
                     if entry["start"] <= item["time"] <= entry["end"]), None)
        merged.append({
            "time": item["time"],
            "confidence": item["confidence"],
            "threshold": round(min_confidence, 3),
            "between": [left["title"] if left else "", right["title"] if right else ""],
            "merged_start": host["start"] if host else 0.0,
            "merged_end": host["end"] if host else 0.0,
        })
    return merged_sections, kept, merged


def _section_metadata(src, section, include_bpm=True, include_key=True):
    """一段的自动 BPM / 调性（与 --struct 省略段内元数据时的自动判定同源）。"""
    if not include_bpm and not include_key:
        return {}
    start = section["start"]
    end = min(section["end"], src.duration)
    if end - start < MIN_SECTION_SECONDS:
        return {}
    try:
        features = features_from_source(src, start=start, end=end, full=True)
    except (ValueError, OSError):
        return {}
    if getattr(features, "is_silent", False):
        return {}
    meta = {}
    if include_bpm and features.tempo_bpm > 0:
        try:
            meta["bpm"] = round(validate_bpm(features.tempo_bpm), 1)
        except ValueError:
            pass
    if include_key:
        label = features.key_label
        if label and label != "调式不明":
            try:
                validate_key(label)
            except ValueError:
                pass
            else:
                meta["key"] = label
    return meta


def attach_metadata(sections, src, include_bpm=True, include_key=True):
    """给每段补上自动检测的 bpm / key（原地更新并返回 sections）。"""
    if not include_bpm and not include_key:
        return sections
    for section in sections:
        section.update(_section_metadata(src, section, include_bpm, include_key))
    return sections


def load_draft(path):
    """读半成品草稿文本；`-` 表示从标准输入读。"""
    if path == "-":
        return sys.stdin.read()
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return handle.read()
    except (OSError, UnicodeError) as exc:
        raise ValueError("无法读取草稿 %s：%s" % (path, exc))


def parse_draft(text):
    """解析半成品草稿，保留标题、区间与已有元数据原文。"""
    parsed = parse_sections(text)
    entries = []
    position = 0
    for line in (text or "").lstrip("\ufeff").splitlines():
        raw = line.strip()
        if not raw or raw.startswith("#"):
            continue
        title, body = raw.split("=", 1)
        pieces = _DRAFT_PARAM_SPLIT.split(body)
        item = parsed[position]
        position += 1
        entry = {
            "title": title.strip(),
            "start": item["start"],
            "end": item["end"],
            "range": pieces[0],
            "suffix": body[len(pieces[0]):],
            "added": [],
            "line": item["line"],
        }
        if "bpm" in item:
            entry["bpm"] = item["bpm"]
        if "key" in item:
            entry["key"] = item["key"]
        entries.append(entry)
    return entries


def _draft_skip_reason(entry, src):
    if entry["start"] >= src.duration:
        return "起点 %.2f 秒超出音频时长 %.2f 秒" % (entry["start"], src.duration)
    if min(entry["end"], src.duration) - entry["start"] < MIN_SECTION_SECONDS:
        return "有效段长不足 %.1f 秒" % MIN_SECTION_SECONDS
    return "该段音频无法自动判定（静音等）"


def fill_draft_metadata(entries, src, include_bpm=True, include_key=True):
    """补全缺失的 bpm/key，返回未补全记录；关闭的字段不补也不报缺。"""
    enabled = []
    if include_bpm:
        enabled.append("bpm")
    if include_key:
        enabled.append("key")
    if not enabled:
        return []
    skipped = []
    for entry in entries:
        missing = [name for name in enabled if not entry.get(name)]
        if not missing:
            continue
        meta = _section_metadata(src, entry, include_bpm=include_bpm, include_key=include_key)
        additions = []
        if "bpm" in missing and meta.get("bpm") is not None:
            entry["bpm"] = meta["bpm"]
            additions.append("bpm")
        if "key" in missing and meta.get("key"):
            entry["key"] = meta["key"]
            additions.append("key")
        if additions:
            parts = []
            if "bpm" in additions:
                parts.append("bpm=%.1f" % entry["bpm"])
            if "key" in additions:
                parts.append("key=%s" % entry["key"])
            suffix = entry["suffix"].rstrip()
            if not suffix:
                separator = ", "
            elif suffix.endswith((",", "，")):
                separator = " "
            else:
                separator = ", "
            entry["suffix"] = suffix + separator + ", ".join(parts)
            entry["added"] = additions
        still = [name for name in missing if not entry.get(name)]
        if still:
            skipped.append({
                "title": entry["title"],
                "missing": still,
                "reason": _draft_skip_reason(entry, src),
            })
    return skipped


def _draft_label(path):
    return "标准输入" if path == "-" else os.path.basename(path)


def render_refined_text(entries, source, duration, draft_path, skipped=None,
                        program="lib/tools/auto_sections.py",
                        include_bpm=True, include_key=True):
    """渲染补全后的草稿文本：原有标题、区间、已有元数据原样保留，只追加缺失项。"""
    added_bpm = sum(1 for entry in entries if "bpm" in entry.get("added", []))
    added_key = sum(1 for entry in entries if "key" in entry.get("added", []))
    kept_bpm = sum(1 for entry in entries
                   if entry.get("bpm") is not None and "bpm" not in entry.get("added", []))
    kept_key = sum(1 for entry in entries
                   if entry.get("key") and "key" not in entry.get("added", []))
    fields = []
    if include_bpm:
        fields.append("bpm")
    if include_key:
        fields.append("key")
    if fields:
        rule = "# 加工：保留原有标签与时间区间，只补缺失的 %s" % " / ".join(fields)
        rule += "（补 bpm %d 段、key %d 段；原有 bpm %d 段、key %d 段保持不动）" % (
            added_bpm, added_key, kept_bpm, kept_key)
    else:
        rule = "# 加工：未启用 bpm / key 自动补充，原有标签、时间区间与已有字段保持不变"
    lines = [
        "# 自动分段草稿 · %s（%s）" % (program, __version__),
        "# 来源：%s · 草稿：%s · 时长 %.1f 秒 · %d 段"
        % (os.path.basename(source), _draft_label(draft_path), duration, len(entries)),
        rule,
    ]
    if skipped:
        lines.append("# 未补全 %d 段（静音 / 过短 / 超出音频时长）：%s"
                     % (len(skipped), "、".join(item["title"] for item in skipped)))
    lines.extend([
        "# 已有 bpm / key 原样保留；未检测到的字段不写（保持半成品），可手改后再交给 lib/main.py --struct",
        "# 这是草稿：边界可能多切或少切，改完再交给 lib/main.py --struct",
        "",
    ])
    for entry in entries:
        lines.append("%s=%s%s" % (entry["title"], entry["range"], entry["suffix"]))
    return "\n".join(lines) + "\n"


def build_refined_document(source, duration, draft_path, entries, skipped=None,
                           tool="auto_sections", include_bpm=True, include_key=True):
    sections = []
    for index, entry in enumerate(entries, start=1):
        item = {
            "index": index,
            "title": entry["title"],
            "start": round(entry["start"], 3),
            "end": round(entry["end"], 3),
            "range": entry["range"],
            "added": list(entry.get("added") or []),
        }
        if entry.get("bpm") is not None:
            item["bpm"] = entry["bpm"]
        if entry.get("key"):
            item["key"] = entry["key"]
        sections.append(item)
    return {
        "kind": "sections-draft",
        "version": __version__,
        "tool": tool,
        "mode": "refine",
        "source": os.path.abspath(source),
        "draft": None if draft_path == "-" else os.path.abspath(draft_path),
        "duration": round(duration, 2),
        "params": {"mode": "refine", "include_bpm": include_bpm, "include_key": include_key},
        "boundaries": [],
        "candidates": [],
        "merged": [],
        "skipped": list(skipped or []),
        "sections": sections,
    }


def run_draft_mode(args, program="lib/tools/auto_sections.py", tool="auto_sections"):
    """执行 --draft 分支，返回退出码。"""
    stream = sys.stderr if args.out == "-" else sys.stdout

    def note(line):
        print(line, file=stream)

    try:
        entries = parse_draft(load_draft(args.draft))
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2
    try:
        src = read_audio(args.path)
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2
    duration = src.duration
    include_bpm = not getattr(args, "no_bpm", False)
    include_key = not getattr(args, "no_key", False)
    skipped = fill_draft_metadata(entries, src, include_bpm=include_bpm, include_key=include_key)
    text = render_refined_text(entries, args.path, duration, args.draft, skipped=skipped,
                               program=program, include_bpm=include_bpm, include_key=include_key)
    if args.out == "-":
        out_path = None
    elif args.out:
        out_path = args.out
    elif args.draft != "-":
        out_path = args.draft
    else:
        out_path = _default_out(args.path)
    try:
        if out_path is None:
            sys.stdout.write(text)
            sys.stdout.flush()
        else:
            _write(out_path, text)
        if args.json:
            document = build_refined_document(args.path, duration, args.draft,
                                              entries, skipped=skipped, tool=tool,
                                              include_bpm=include_bpm, include_key=include_key)
            _write(args.json, json.dumps(document, ensure_ascii=False, indent=2))
    except OSError as exc:
        sys.stderr.write("写入失败：%s\n" % exc)
        return 2

    added_bpm = sum(1 for entry in entries if "bpm" in entry.get("added", []))
    added_key = sum(1 for entry in entries if "key" in entry.get("added", []))
    note("自动分段草稿 · %s（加工已有草稿）" % os.path.basename(args.path))
    note(" 草稿 %s · 时长 %.1f 秒 · %d 段 · 补齐 bpm %d 段、key %d 段"
         % (_draft_label(args.draft), duration, len(entries), added_bpm, added_key))
    for entry in entries:
        meta = ""
        if entry.get("bpm") is not None:
            meta += "  bpm=%.1f" % entry["bpm"]
        if entry.get("key"):
            meta += "  key=%s" % entry["key"]
        mark = ""
        if entry.get("added"):
            mark = "（补 %s）" % " / ".join(entry["added"])
        note(" %s  %s%s %s" % (entry["title"], entry["range"], meta, mark))
    for item in skipped:
        note(" 未补全  %s（缺 %s：%s）"
             % (item["title"], " / ".join(item["missing"]), item["reason"]))
    if out_path:
        note(" 已写入 %s" % os.path.abspath(out_path))
    else:
        note(" （草稿文本已打印到标准输出，未写文件）")
    if args.json:
        note(" JSON   %s" % os.path.abspath(args.json))
    if out_path:
        note(" 下一步 python lib/main.py \"%s\" --struct \"%s\"" % (args.path, out_path))
    else:
        note(" 下一步 python lib/main.py \"%s\" --struct - <草稿文本" % args.path)
    return 0


def _meta_suffix(section):
    parts = []
    if section.get("bpm") is not None:
        parts.append("bpm=%.1f" % section["bpm"])
    if section.get("key"):
        parts.append("key=%s" % section["key"])
    return (", " + ", ".join(parts)) if parts else ""


def _clock(seconds):
    """秒 → `分:秒.百分秒`（超过一小时用 `时:分:秒`），能被 parse_timestamp 原样读回。"""
    hundredths = int(round(max(0.0, seconds) * 100))
    hours, rest = divmod(hundredths, 360000)
    minutes, rest = divmod(rest, 6000)
    whole, fraction = divmod(rest, 100)
    if hours:
        return "%d:%02d:%02d.%02d" % (hours, minutes, whole, fraction)
    return "%d:%02d.%02d" % (minutes, whole, fraction)


def render_text(sections, source, duration, params, merged=None):
    meta_fields = []
    if params.get("include_bpm", True):
        meta_fields.append("bpm")
    if params.get("include_key", True):
        meta_fields.append("key")
    lines = [
        "# 自动分段草稿 · lib/tools/auto_sections.py（%s）" % __version__,
        "# 来源：%s · 时长 %.1f 秒 · %d 段" % (os.path.basename(source), duration, len(sections)),
        "# 参数：帧 %.1f 秒 / 步进 %.1f 秒 / 最短段 %.1f 秒 / 阈值 %.1fσ / 置信门槛 %.2f"
        % (params["window"], params["hop"], params["min_seconds"], params["sigma"],
           params.get("min_confidence", 0.0)),
    ]
    if meta_fields:
        lines.append("# 每段附自动检测的 %s（该段音频的自动判定，可手改；改边界后请重跑同步）"
                     % " / ".join(meta_fields))
    lines.append("# 这是草稿：边界可能多切或少切，改完再交给 lib/main.py --struct")
    if merged:
        lines.append(
            "# 置信门槛砍掉 %d 条弱边界，已并入相邻段（哪条并给谁见 --json 的 merged）"
            % len(merged)
        )
    lines.append("")
    for section in sections:
        lines.append("%s=%s-%s%s" % (section["title"], _clock(section["start"]),
                                     _clock(section["end"]), _meta_suffix(section)))
    return "\n".join(lines) + "\n"


def build_document(source, duration, sections, boundaries, candidates, params, merged=None):
    return {
        "kind": "sections-draft",
        "version": __version__,
        "source": os.path.abspath(source),
        "duration": round(duration, 2),
        "params": params,
        "boundaries": [
            {"time": item["time"], "confidence": item["confidence"],
             "novelty": item["novelty"], "kept": item.get("kept", True)}
            for item in boundaries
        ],
        "candidates": candidates,
        "merged": merged or [],
        "sections": sections,
    }


def _write(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)


def _default_out(path):
    return "%s.sections.txt" % os.path.splitext(os.path.abspath(path))[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/auto_sections.py",
        description="自动分段草稿：猜边界，输出与 `lib/main.py --struct` 兼容的文本（不产生情绪结论）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/auto_sections.py 歌.mp3\n"
               "  python lib/tools/auto_sections.py 歌.mp3 --json 草稿.json --min-seconds 12\n"
               "  python lib/tools/auto_sections.py 歌.mp3 --draft 草稿.txt\n"
               "      # 加工半成品草稿：保留标题、区间和已有 bpm/key，只补缺失项\n"
               "  # 改完草稿后：python lib/main.py 歌.mp3 --struct 歌.sections.txt --out 报告.json\n",
    )
    parser.add_argument("path", help="一个音频文件")
    parser.add_argument("--draft", metavar="PATH", default=None,
                        help="已有半成品草稿：保留其标签、时间区间与已写的 bpm / key，"
                             "只对缺失的字段按音频逐段补全（- 表示从标准输入读）")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="分段文本输出路径（默认 <音频名>.sections.txt；带 --draft 时默认写回草稿本身；"
                             "- 表示打印到标准输出、不写文件）")
    parser.add_argument("--json", metavar="PATH", default=None,
                        help="另存一份带置信度与备选边界的 JSON")
    parser.add_argument("--min-seconds", type=float, default=DEFAULT_MIN_SECONDS,
                        help="最短段长（秒），默认 %.0f" % DEFAULT_MIN_SECONDS)
    parser.add_argument("--threshold", type=float, default=DEFAULT_SIGMA,
                        help="新颖度门槛（均值 + kσ），默认 %.1f；越大越少切" % DEFAULT_SIGMA)
    parser.add_argument("--min-confidence", type=float, default=DEFAULT_MIN_CONFIDENCE,
                        help="边界置信门槛 0~1，默认 %.2f（弱边界并掉，不全量导出；传 0 全量导出）；"
                             "低于它的边界不写入，两侧的段合并（合并到更强边界那一侧）"
                             % DEFAULT_MIN_CONFIDENCE)
    parser.add_argument("--window", type=float, default=FRAME_WINDOW,
                        help="帧长（秒），默认 %.1f" % FRAME_WINDOW)
    parser.add_argument("--hop", type=float, default=FRAME_HOP,
                        help="帧步进（秒），默认 %.1f；越小边界越细也越慢" % FRAME_HOP)
    parser.add_argument("--no-bpm", action="store_true",
                        help="不自动补充 bpm（已有 bpm 原样保留）")
    parser.add_argument("--no-key", action="store_true",
                        help="不自动补充 key（已有 key 原样保留）")
    args = parser.parse_args(argv)

    if os.path.isdir(args.path):
        sys.stderr.write("自动分段只接受单个音频文件（目录请先挑一首）。\n")
        return 2
    if args.min_seconds < MIN_SECTION_SECONDS:
        sys.stderr.write("--min-seconds 不能小于 %.1f 秒。\n" % MIN_SECTION_SECONDS)
        return 2
    if args.threshold < 0.0:
        sys.stderr.write("--threshold 不能为负。\n")
        return 2
    if not 0.0 <= args.min_confidence <= 1.0:
        sys.stderr.write("--min-confidence 应在 0~1 之间（收到 %s）。\n" % args.min_confidence)
        return 2
    if args.hop <= 0.0 or args.window <= args.hop:
        sys.stderr.write("要求 0 < --hop < --window。\n")
        return 2

    if args.draft is not None:
        return run_draft_mode(args)

    stream = sys.stderr if args.out == "-" else sys.stdout

    def note(line):
        print(line, file=stream)

    try:
        src = read_audio(args.path)
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2

    factor = max(1, int(src.rate // TARGET_RATE))
    try:
        mix, rate = _mixdown(src, factor)
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2
    if not mix:
        sys.stderr.write("音频没有可用样本：%s\n" % args.path)
        return 2

    features = _frame_features(mix, rate, args.window, args.hop)
    if len(features) < 4:
        sys.stderr.write(
            "音频太短（%.1f 秒），至少需要 %.1f 秒才能猜边界。\n"
            % (src.duration, args.window * 4)
        )
        return 2

    duration = len(mix) / float(rate)
    peak_db = max(item[1][0] for item in features)
    if peak_db <= SILENCE_DB:
        sys.stderr.write("提示：整首接近静音，边界不可靠，只输出一整段。\n")

    sections, boundaries, candidates = detect(
        features, duration, min_seconds=args.min_seconds, sigma=args.threshold
    )
    draft, kept, merged = prune_boundaries(sections, boundaries, args.min_confidence)
    include_bpm = not args.no_bpm
    include_key = not args.no_key
    attach_metadata(draft, src, include_bpm=include_bpm, include_key=include_key)
    params = {
        "window": args.window,
        "hop": args.hop,
        "min_seconds": args.min_seconds,
        "sigma": args.threshold,
        "min_confidence": args.min_confidence,
        "include_bpm": include_bpm,
        "include_key": include_key,
    }

    text = render_text(draft, args.path, duration, params, merged=merged)
    out_path = None if args.out == "-" else (args.out or _default_out(args.path))
    try:
        if out_path is None:
            sys.stdout.write(text)
            sys.stdout.flush()
        else:
            _write(out_path, text)
        if args.json:
            document = build_document(args.path, duration, draft, boundaries,
                                      candidates, params, merged=merged)
            _write(args.json, json.dumps(document, ensure_ascii=False, indent=2))
    except OSError as exc:
        sys.stderr.write("写入失败：%s\n" % exc)
        return 2

    note("自动分段草稿 · %s" % os.path.basename(args.path))
    note(" 时长 %.1f 秒 · %d 段 · %d 个边界（最短段 %.0f 秒，阈值 %.1fσ，置信门槛 %.2f）"
         % (duration, len(draft), len(kept), args.min_seconds, args.threshold,
            args.min_confidence))
    for section in draft:
        mark = ""
        for boundary in kept:
            if abs(boundary["time"] - section["start"]) < 0.01:
                mark = "（边界置信 %.2f）" % boundary["confidence"]
        meta = ""
        if section.get("bpm") is not None:
            meta += "  bpm=%.1f" % section["bpm"]
        if section.get("key"):
            meta += "  key=%s" % section["key"]
        note(" %s  %s–%s%s %s" % (section["title"], _clock(section["start"]),
                                  _clock(section["end"]), meta, mark))
    for item in merged:
        note(" 合并  %s（置信 %.2f < %.2f）→ %s + %s = %s–%s"
             % (_clock(item["time"]), item["confidence"], item["threshold"],
                item["between"][0], item["between"][1],
                _clock(item["merged_start"]), _clock(item["merged_end"])))
    if kept:
        strongest = sorted(kept, key=lambda item: -item["confidence"])[:3]
        note(" 最可信的边界：%s" % "、".join(
            "%s（%.2f）" % (_clock(item["time"]), item["confidence"]) for item in strongest
        ))
    if out_path:
        note(" 已写入 %s" % os.path.abspath(out_path))
    else:
        note(" （草稿文本已打印到标准输出，未写文件）")
    if args.json:
        note(" JSON   %s" % os.path.abspath(args.json))
    if out_path:
        note(" 下一步 python lib/main.py \"%s\" --struct \"%s\"" % (args.path, out_path))
    else:
        note(" 下一步 python lib/main.py \"%s\" --struct - <草稿文本" % args.path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
