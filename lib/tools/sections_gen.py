"""按乐段生成结构化分段文本。"""

import argparse
import math
import os
import re
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.audio_features import validate_key  # noqa: E402

# 与 mood.sections 保持一致：短于这个长度的段无法提取包络，会被拒绝
MIN_SECTION_SECONDS = 0.5

# 与命令行 --bpm 的取值范围一致，避免生成一份注定跑不通的分段
MIN_BPM = 20.0
MAX_BPM = 400.0

BEAT_NOTES = (1, 2, 4, 8, 16, 32)

_BAR_TOKEN = re.compile(r"(\d+)(?:[x*×](\d+))?")
_SEPARATORS = re.compile(r"[,，\s]+")


class SectionGenError(ValueError):
    """输入不合法，或按当前参数无法生成合法分段。"""


def parse_time_signature(text):
    """把 `4/4` 解析成 (分子, 分母)。"""
    raw = (text or "").strip()
    match = re.fullmatch(r"(\d+)\s*/\s*(\d+)", raw)
    if not match:
        raise SectionGenError("拍号格式应为 分子/分母（例如 4/4）：%r" % text)
    numerator, denominator = int(match.group(1)), int(match.group(2))
    if not (1 <= numerator <= 32):
        raise SectionGenError("拍号分子应在 1~32 之间（收到 %d）" % numerator)
    if denominator not in BEAT_NOTES:
        raise SectionGenError(
            "拍号分母应为 %s 之一（收到 %d）" % (" / ".join(str(v) for v in BEAT_NOTES), denominator)
        )
    return numerator, denominator


def parse_bars(text):
    """把 `8 8 16` / `8,8,16` / `8x2,16` 解析成小节数列表。"""
    raw = (text or "").strip()
    if not raw:
        raise SectionGenError("乐段长度不能为空")
    bars = []
    for token in _SEPARATORS.split(raw):
        if not token:
            continue
        match = re.fullmatch(r"(\d+)(?:[x*×](\d+))?", token)
        if not match:
            raise SectionGenError("无法解析乐段长度：%r（应为 小节数 或 小节数x重复次数）" % token)
        length = int(match.group(1))
        repeat = int(match.group(2) or 1)
        if length <= 0:
            raise SectionGenError("小节数必须为正整数：%r" % token)
        if repeat <= 0:
            raise SectionGenError("重复次数必须为正整数：%r" % token)
        bars.extend([length] * repeat)
    if not bars:
        raise SectionGenError("乐段长度不能为空")
    return bars


def bar_seconds(bpm, numerator, denominator, bpm_note=None):
    """一小节的秒数。bpm_note 是 BPM 所指的音符时值，默认等于拍号分母。"""
    if not (MIN_BPM <= bpm <= MAX_BPM):
        raise SectionGenError(
            "BPM 需要在 %.0f~%.0f 之间（收到 %g）" % (MIN_BPM, MAX_BPM, bpm)
        )
    note = denominator if bpm_note is None else bpm_note
    if note not in BEAT_NOTES:
        raise SectionGenError(
            "BPM 所指音符应为 %s 之一（收到 %d）"
            % (" / ".join(str(v) for v in BEAT_NOTES), note)
        )
    return numerator * (note / float(denominator)) * 60.0 / bpm


def format_timestamp(seconds):
    """秒 → `0:12.5` / `1:02:03`；毫秒为 0 时不写小数。"""
    total_ms = int(round(float(seconds) * 1000.0))
    if total_ms < 0:
        raise SectionGenError("时间不能为负数：%r" % seconds)
    hours, rest = divmod(total_ms, 3600 * 1000)
    minutes, rest = divmod(rest, 60 * 1000)
    whole, millis = divmod(rest, 1000)
    if hours:
        text = "%d:%02d:%02d" % (hours, minutes, whole)
    else:
        text = "%d:%02d" % (minutes, whole)
    if millis:
        text += ".%03d" % millis
        text = text.rstrip("0")
    return text


def _unique_title(title, used):
    """重名时补序号：同名乐段在报告里会分不清，这里直接改掉。"""
    if title not in used:
        used.add(title)
        return title
    index = 2
    while "%s (%d)" % (title, index) in used:
        index += 1
    title = "%s (%d)" % (title, index)
    used.add(title)
    return title


def plan_sections(duration, bpm, time_signature="4/4", bars=None, names=None,
                  tail_name="尾声", allow_tail=True, bpm_note=None, strict=False,
                  uniform=False):
    """返回 (sections, warnings)。"""
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        raise SectionGenError("时长必须是数字（收到 %r）" % (duration,))
    if duration <= 0:
        raise SectionGenError("时长必须为正数（收到 %g）" % duration)

    numerator, denominator = parse_time_signature(time_signature)
    bars = list(bars or [])
    if not bars:
        raise SectionGenError("乐段长度不能为空")
    if any(length <= 0 for length in bars):
        raise SectionGenError("小节数必须为正整数")

    unit = bar_seconds(float(bpm), numerator, denominator, bpm_note)
    warnings = []

    pattern_bars = list(bars)
    pattern_names = list(names) if names else None
    cycles = 1
    if uniform:
        cycle_seconds = sum(pattern_bars) * unit
        cycle_ms = int(round(cycle_seconds * 1000.0))
        if cycle_ms <= 0:
            raise SectionGenError("乐段的长度必须大于 0")
        cycles = max(1, int(math.ceil(duration * 1000.0 / cycle_ms - 1e-9)))
        bars = pattern_bars * cycles
        if pattern_names is not None:
            names = pattern_names * cycles

    # 先按小节数算原始边界，再统一换算成毫秒，避免逐段累加产生漂移
    raw = [0.0]
    for length in bars:
        raw.append(raw[-1] + length * unit)
    planned_total = raw[-1]
    uniform_note = None

    if planned_total > duration + 1e-9:
        if strict and not uniform:
            raise SectionGenError(
                "乐段计划总长 %.3f 秒，超过时长 %.3f 秒（严格模式不改写计划）"
                % (planned_total, duration)
            )
        kept = [value for value in raw if value <= duration + 1e-9]
        # 完整落在时长之外的段被丢弃；被边界截到的最后一段保留（只是变短）
        dropped = (len(raw) - 1) - len(kept)
        raw = kept + [duration]
        if uniform:
            uniform_note = (
                "按 %.2f 秒的乐段重复 %d 次铺满时长，最后一段截断到剩余 %.2f 秒"
                % (sum(pattern_bars) * unit, cycles, duration - kept[-1])
            )
        elif dropped:
            warnings.append(
                "乐段计划总长 %.2f 秒，超过时长 %.2f 秒，已截断（丢弃 %d 段）"
                % (planned_total, duration, dropped)
            )
        else:
            warnings.append(
                "乐段计划总长 %.2f 秒，超过时长 %.2f 秒，最后一段已截断"
                % (planned_total, duration)
            )

    milliseconds = []
    for value in raw:
        millis = int(round(value * 1000.0))
        if milliseconds and millis <= milliseconds[-1]:
            millis = milliseconds[-1] + 1
        milliseconds.append(millis)
    duration_ms = int(round(duration * 1000.0))
    if milliseconds[-1] > duration_ms:
        milliseconds[-1] = duration_ms

    remainder = duration_ms - milliseconds[-1]
    if remainder > 1:
        if allow_tail and remainder >= int(MIN_SECTION_SECONDS * 1000):
            milliseconds.append(duration_ms)
        elif remainder >= int(MIN_SECTION_SECONDS * 1000):
            warnings.append(
                "未补尾声：结构化文本只覆盖前 %.2f 秒，分析时会出现 %.2f 秒空隙"
                % (milliseconds[-1] / 1000.0, remainder / 1000.0)
            )
        else:
            milliseconds[-1] = duration_ms
            warnings.append(
                "结尾多出 %.3f 秒（不足 %.1f 秒，无法单独成段），已并入最后一段"
                % (remainder / 1000.0, MIN_SECTION_SECONDS)
            )

    titles = list(names) if names else []
    if titles and len(titles) != len(bars):
        raise SectionGenError(
            "乐段名数量（%d）与乐段数（%d）不一致" % (len(titles), len(bars))
        )

    # 最后一段不足最短段长时并入上一段
    min_ms = int(MIN_SECTION_SECONDS * 1000)
    merged = False
    while len(milliseconds) > 2 and milliseconds[-1] - milliseconds[-2] < min_ms:
        del milliseconds[-2]
        if titles:
            titles = titles[:len(milliseconds) - 1]
        merged = True
        if not uniform:
            warnings.append(
                "最后一段不足 %.1f 秒，已并入上一段" % MIN_SECTION_SECONDS
            )
    if uniform:
        if merged:
            warnings.append(
                "按 %.2f 秒的乐段重复 %d 次铺满时长，末尾余量不足 %.1f 秒已并入上一段"
                % (sum(pattern_bars) * unit, cycles, MIN_SECTION_SECONDS)
            )
        elif uniform_note:
            warnings.append(uniform_note)

    sections = []
    used = set()
    for index in range(len(milliseconds) - 1):
        start_ms, end_ms = milliseconds[index], milliseconds[index + 1]
        if end_ms - start_ms < min_ms:
            raise SectionGenError(
                "第 %d 段只有 %.3f 秒，短于 %.1f 秒；请减少乐段数或降低 BPM"
                % (index + 1, (end_ms - start_ms) / 1000.0, MIN_SECTION_SECONDS)
            )
        if index < len(bars):
            title = titles[index] if titles else "乐段 %d" % (index + 1)
            bar_count = bars[index]
        else:
            title = tail_name
            bar_count = None
        sections.append({
            "title": _unique_title(title, used),
            "start": start_ms / 1000.0,
            "end": end_ms / 1000.0,
            "bars": bar_count,
        })

    return sections, warnings


def render(sections, bpm=None, key=None):
    """渲染成 `--struct` 文本；bpm / key 不为空时每行附 `, bpm=N` / `, key=Gm`。"""
    lines = []
    for section in sections:
        line = "%s=%s-%s" % (
            section["title"],
            format_timestamp(section["start"]),
            format_timestamp(section["end"]),
        )
        if bpm is not None:
            line += ", bpm=%g" % float(bpm)
        if key is not None:
            line += ", key=%s" % key
        lines.append(line)
    return "\n".join(lines) + "\n"


def _summary(sections, bpm, numerator, denominator, bpm_note, duration, pattern_bars=None):
    unit = bar_seconds(float(bpm), numerator, denominator, bpm_note)
    if pattern_bars:
        return " / ".join([
            "%d 段" % len(sections),
            "每段 %d 小节 = %.3f 秒" % (sum(pattern_bars), sum(pattern_bars) * unit),
            "时长 %.2f 秒" % float(duration),
        ])
    bar_total = sum(section["bars"] for section in sections if section["bars"])
    tail = [section for section in sections if section["bars"] is None]
    parts = [
        "%d 段" % len(sections),
        "每小节 %.3f 秒" % unit,
    ]
    if bar_total:
        parts.append("计划 %d 小节 = %.2f 秒" % (bar_total, bar_total * unit))
    if tail:
        parts.append("尾声 %.2f 秒" % (tail[0]["end"] - tail[0]["start"]))
    parts.append("时长 %.2f 秒" % float(duration))
    return " / ".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/sections_gen.py",
        description="按乐段生成结构化分段文本（给 lib/main.py --struct 用）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/sections_gen.py --duration 96 --bpm 128 \\\n"
               "      --time 4/4 --bars 4,4,8,8,8 --names 引子,主歌,预副歌,副歌,间奏\n"
               "  python lib/tools/sections_gen.py --duration 1873.6 --bpm 130 \\\n"
               "      --time 4/4 --bars '8x4,16x2,8x2,16' --out 分段.txt\n"
               "  python lib/tools/sections_gen.py --duration 1873.6 --bpm 130 \\\n"
               "      --bars 8 --uniform --out 分段.txt   # 每 8 小节切一刀，铺满整首",
    )
    parser.add_argument("--duration", required=True, help="音频时长（秒）")
    parser.add_argument("--bpm", required=True, help="速度（BPM）")
    parser.add_argument("--time", default="4/4", help="拍号，默认 4/4")
    parser.add_argument("--bars", required=True,
                        help="各乐段的小节数，逗号/空格分隔，支持 8x2 这样的重复")
    parser.add_argument("--uniform", action="store_true",
                        help="把 --bars 当作重复单元，按同一乐段长度铺满整段时长")
    parser.add_argument("--names", default=None,
                        help="乐段标题，逗号分隔；省略时用 乐段 1、乐段 2…")
    parser.add_argument("--tail-name", default="尾声", help="补足剩余时长的那一段的标题")
    parser.add_argument("--no-tail", action="store_true", help="不补尾声（可能出现空隙）")
    parser.add_argument("--bpm-note", type=int, default=None,
                        help="BPM 所指的音符时值（1/2/4/8/16/32），默认等于拍号分母")
    parser.add_argument("--embed-bpm", action="store_true",
                        help="每行追加 , bpm=N（段内 bpm 优先级高于命令行）")
    parser.add_argument("--key", default=None, metavar="KEY",
                        help="调性（C / Am / F#m / Bb / Db 大调），配合 --embed-key 写进每行")
    parser.add_argument("--embed-key", action="store_true",
                        help="每行追加 , key=KEY（需要同时给 --key）")
    parser.add_argument("--strict", action="store_true",
                        help="计划超出时长、或不足最短段长时直接报错，不做截断/合并")
    parser.add_argument("--out", default=None, help="输出文件（默认打印到标准输出）")
    args = parser.parse_args(argv)

    try:
        numerator, denominator = parse_time_signature(args.time)
        bars = parse_bars(args.bars)
        if args.embed_key and args.key is None:
            raise SectionGenError("--embed-key 需要同时给 --key（例如 --key Gm --embed-key）")
        if args.key is not None:
            try:
                validate_key(args.key)
            except ValueError as exc:
                raise SectionGenError(str(exc))
        names = None
        if args.names:
            names = [name.strip() for name in re.split(r"[,，]", args.names) if name.strip()]
        sections, warnings = plan_sections(
            args.duration,
            float(args.bpm),
            args.time,
            bars,
            names=names,
            tail_name=args.tail_name,
            allow_tail=not args.no_tail,
            bpm_note=args.bpm_note,
            strict=args.strict,
            uniform=args.uniform,
        )
    except SectionGenError as exc:
        sys.stderr.write("%s\n" % exc)
        return 2

    text = render(sections, float(args.bpm) if args.embed_bpm else None,
                  args.key if args.embed_key else None)
    if args.key is not None and not args.embed_key:
        sys.stderr.write(
            "提示：--key 只做了校验，没有写进分段文本；要写进去请加 --embed-key。\n"
        )
    if args.out:
        try:
            with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        except OSError as exc:
            sys.stderr.write("写入 %s 失败：%s\n" % (args.out, exc))
            return 2

    for message in warnings:
        sys.stderr.write("警告：%s\n" % message)
    summary = _summary(
        sections, args.bpm, numerator, denominator, args.bpm_note, args.duration,
        pattern_bars=bars if args.uniform else None,
    )
    if args.embed_key:
        summary += " / 调性 %s" % args.key
    sys.stderr.write(summary + "\n")
    if not args.out:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
