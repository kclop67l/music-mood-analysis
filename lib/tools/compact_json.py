#!/usr/bin/env python3
"""JSON 提纯/压缩。"""

import argparse
import copy
import gzip
import json
import os
import sys

PROFILES = ("full", "lean", "mini")
DEFAULT_PROFILE = "lean"

LEAN_DROP_REPORT = ("descriptors", "segments")
LEAN_DROP_AUDIO = ("cues", "chroma")
MINI_REPORT_FIELDS = (
    "title", "valence", "arousal", "energy", "intensity", "confidence", "dominant",
    "description", "summary", "tags", "mixture", "texture", "fingerprint", "tied",
    "label_state", "label_margin", "label_confidence", "dominant_source", "labels", "tag_scope",
)
MINI_FINAL_EXTRA = (
    "sections", "coverage", "total_duration", "contrast", "highlights",
    "label_distribution", "tag_weights", "tag_groups", "polarities", "dimension_confidence",
)
MINI_DOC_DROP = ("wholeReport", "reconcile")

PROFILE_NOTES = {
    "full": "字段不动，只去空白",
    "lean": "去明细，保留结论与查看器所需字段",
    "mini": "只要结论",
}
GZIP_MAGIC = b"\x1f\x8b"


def _is_report(data):
    return (
        isinstance(data, dict)
        and isinstance(data.get("valence"), (int, float))
        and isinstance(data.get("dominant"), str)
    )


def _trim_audio(audio):
    if not isinstance(audio, dict):
        return copy.deepcopy(audio)
    return {key: copy.deepcopy(value) for key, value in audio.items()
            if key not in LEAN_DROP_AUDIO}


def trim_report(report, profile="lean", keep=()):
    """按档位裁剪一份报告 dict；返回新对象，不修改传入的对象。"""
    if profile not in PROFILES:
        raise ValueError("不认识的档位：%s（可选：%s）" % (profile, " / ".join(PROFILES)))
    if profile == "full":
        return copy.deepcopy(report)
    if profile == "lean":
        out = {}
        for key, value in report.items():
            if key in LEAN_DROP_REPORT:
                continue
            out[key] = _trim_audio(value) if key == "audio" else copy.deepcopy(value)
        return out
    wanted = list(MINI_REPORT_FIELDS) + [key for key in keep if key not in MINI_REPORT_FIELDS]
    return {key: copy.deepcopy(report[key]) for key in wanted if key in report}


def compact(data, profile="lean"):
    """按 JSON 的形态（分段文档 / 单曲报告 / 报告数组）提纯，返回新对象。"""
    if profile not in PROFILES:
        raise ValueError("不认识的档位：%s（可选：%s）" % (profile, " / ".join(PROFILES)))
    if isinstance(data, list):
        return [trim_report(item, profile) if _is_report(item) else copy.deepcopy(item)
                for item in data]
    if isinstance(data, dict) and "finalReport" in data:
        out = {}
        for key, value in data.items():
            if profile == "mini" and key in MINI_DOC_DROP:
                continue
            if key == "analysis" and isinstance(value, dict):
                entries = {}
                for index, entry in value.items():
                    if isinstance(entry, dict) and isinstance(entry.get("report"), dict):
                        trimmed = dict(entry)
                        trimmed["report"] = trim_report(entry["report"], profile)
                        entries[index] = trimmed
                    else:
                        entries[index] = copy.deepcopy(entry)
                out[key] = entries
            elif key == "finalReport" and isinstance(value, dict):
                out[key] = trim_report(value, profile, keep=MINI_FINAL_EXTRA)
            elif key == "wholeReport" and isinstance(value, dict):
                out[key] = trim_report(value, profile)
            else:
                out[key] = copy.deepcopy(value)
        return out
    if _is_report(data):
        return trim_report(data, profile)
    raise ValueError("无法识别的 JSON：需要单曲报告、报告数组，或 --struct 生成的分段文档")


def encode(data, pretty=False):
    """序列化：默认紧凑单行；pretty=True 时缩进 2 空格。"""
    if pretty:
        return json.dumps(data, ensure_ascii=False, indent=2)
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def default_out(path, use_gzip=False):
    """默认输出路径：<同目录>/<原名去后缀>.compact.json[.gz]。"""
    directory = os.path.dirname(path)
    name = os.path.basename(path)
    lower = name.lower()
    for suffix in (".json.gz", ".json", ".gz"):
        if lower.endswith(suffix):
            name = name[: -len(suffix)]
            break
    target = name + ".compact.json" + (".gz" if use_gzip else "")
    return os.path.join(directory, target) if directory else target


def describe(data):
    """一句话说明输入是什么（用于终端摘要）。"""
    if isinstance(data, dict) and "finalReport" in data:
        analysis = data.get("analysis") or {}
        return "分段文档 · %s 段 · 逐段报告 %d 份" % (
            data.get("section_count", len(analysis)), len(analysis))
    if isinstance(data, list):
        return "报告数组 · %d 条" % len(data)
    if _is_report(data):
        return "单曲报告 · %s" % (data.get("title") or "未命名")
    return ""


def _read_bytes(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    if raw[:2] == GZIP_MAGIC or path.lower().endswith(".gz"):
        raw = gzip.decompress(raw)
    return raw


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/compact_json.py",
        description="JSON 提纯 / 压缩：把单曲报告、报告数组或 --struct 文档变小（纯标准库）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/compact_json.py 报告.json\n"
               "  python lib/tools/compact_json.py 报告.json --profile mini --out 小.json\n"
               "  python lib/tools/compact_json.py 报告.json --gzip --out 报告.compact.json.gz\n",
    )
    parser.add_argument("path", help="分析产物的 JSON（.json.gz 也可直接读；写 - 表示从标准输入读纯文本 JSON）")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="输出路径（默认 <原名>.compact.json；加 --gzip 则为 .compact.json.gz；写 - 表示输出到标准输出，仅纯文本）")
    parser.add_argument("--profile", choices=PROFILES, default=DEFAULT_PROFILE,
                        help="档位：full（只去空白）/ lean（默认，去明细）/ mini（只要结论）")
    parser.add_argument("--gzip", action="store_true", help="再用 gzip 压一层（写 .json.gz）")
    parser.add_argument("--pretty", action="store_true", help="保留 2 空格缩进（默认紧凑单行）")
    args = parser.parse_args(argv)

    from_stdin = args.path == "-"
    if from_stdin:
        try:
            stream = getattr(sys.stdin, "buffer", None)
            raw = stream.read() if stream is not None else sys.stdin.read().encode("utf-8")
        except OSError as error:
            sys.stderr.write("无法读取标准输入：%s\n" % error)
            return 2
        label = "标准输入"
    else:
        if not os.path.isfile(args.path):
            sys.stderr.write("找不到文件：%s\n" % args.path)
            return 2
        try:
            raw = _read_bytes(args.path)
        except (OSError, EOFError) as error:
            sys.stderr.write("无法读取 %s：%s\n" % (args.path, error))
            return 2
        label = os.path.basename(args.path)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        sys.stderr.write("%s 不是合法 JSON：%s\n" % (label, error))
        return 2
    try:
        compacted = compact(data, args.profile)
    except ValueError as error:
        sys.stderr.write("%s\n" % error)
        return 2

    out_bytes = encode(compacted, pretty=args.pretty).encode("utf-8")
    if args.out == "-":
        if args.gzip:
            sys.stderr.write("--out - 只能输出纯文本 JSON，不能与 --gzip 同用。\n")
            return 2
        out_path = None
    elif args.out:
        out_path = args.out
    elif from_stdin:
        sys.stderr.write("从标准输入读时需要 --out 指定输出路径（或 --out - 输出到标准输出）。\n")
        return 2
    else:
        out_path = default_out(args.path, args.gzip)
    if args.gzip:
        out_bytes = gzip.compress(out_bytes, mtime=0)
    stream_out = sys.stderr if out_path is None else sys.stdout
    if out_path is None:
        sys.stdout.write(out_bytes.decode("utf-8"))
        if not out_bytes.endswith(b"\n"):
            sys.stdout.write("\n")
        sys.stdout.flush()
    else:
        directory = os.path.dirname(out_path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        try:
            with open(out_path, "wb") as handle:
                handle.write(out_bytes)
        except OSError as error:
            sys.stderr.write("无法写入 %s：%s\n" % (out_path, error))
            return 2

    before = len(raw)
    after = len(out_bytes)
    ratio = (100.0 * (1.0 - float(after) / before)) if before else 0.0

    def note(line):
        print(line, file=stream_out)

    note("JSON 提纯 · %s" % label)
    note("  档位 %s（%s）%s%s" % (
        args.profile, PROFILE_NOTES[args.profile],
        " · gzip" if args.gzip else "", " · 保留缩进" if args.pretty else ""))
    summary = describe(data)
    if summary:
        note("  %s" % summary)
    note("  %.1f KB → %.1f KB（压缩 %.1f%%）" % (before / 1024.0, after / 1024.0, ratio))
    if out_path is None:
        note("  （JSON 已输出到标准输出，未写文件）")
    else:
        note("  已写入 %s" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
