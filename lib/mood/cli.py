"""命令行入口。"""

import argparse
import contextlib
import json
import os
import sys

from . import emotion_vector
from . import fingerprint
from . import help as help_mod
from . import sections as sections_mod
from . import vectors as vectors_utils
from .audiofile import RAW_FORMATS, parse_raw_spec
from .media import MediaError, analyze_job, collect, describe, kind_of, scan_dir
from .report import pad, render_json, render_markdown, render_text, signed, to_dict
from .version import __version__

KIND_LABEL = {"audio": "音频", "sections": "分段"}


def _force_utf8():
    """Windows 控制台切换到 UTF-8。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


def _sample_dirs():
    # lib/mood/cli.py → 项目根；示例素材在 <项目根>/data 下
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [
        os.path.join(root, "data", "sample_audio"),
        os.path.join(root, "data", "sample_sections"),
    ]


def _comparison(jobs):
    header = " %s %s %s %s %s %s" % (
        pad("文件", 20), pad("类型", 6), pad("效价", 8), pad("唤醒", 6),
        pad("主导情绪", 18), pad("置信", 6),
    )
    rows = [header, " " + "-" * 68]
    for source, report in jobs:
        rows.append(
            " %s %s %s %s %s %s"
            % (
                pad(os.path.basename(source), 20),
                pad(KIND_LABEL.get(report.source_kind, "-"), 6),
                pad(signed(report.valence), 8),
                pad("%.2f" % report.arousal, 6),
                pad(report.description, 18),
                pad("%.2f" % report.confidence, 6),
            )
        )
    return "\n".join(rows)


def _similarity_space(by):
    """选哪一套向量：timbre = 音色指纹，mood = 情绪向量（V/A 侧）。"""
    if by == "mood":
        return {
            "extract": emotion_vector.of,
            "dimensions": emotion_vector.DIMENSIONS,
            "title": "情绪向量相似度",
            "note": "效价 / 唤醒（V/A 侧，不含音色）",
        }
    return {
        "extract": fingerprint.of,
        "dimensions": fingerprint.DIMENSIONS,
        "title": "音色指纹相似度",
        "note": "六条音色坐标 + 走向（不含效价/唤醒）",
    }


def _similarity_pairs(jobs, by="timbre"):
    """每个文件与其余文件的相似度，按分数降序（jobs 是 [(来源, 报告)]）。"""
    space = _similarity_space(by)
    dimensions = space["dimensions"]
    vectors = [space["extract"](report) for _source, report in jobs]
    rows = []
    for index, (source, report) in enumerate(jobs):
        nearest = []
        for other, (other_source, other_report) in enumerate(jobs):
            if other == index:
                continue
            score = vectors_utils.similarity(dimensions, vectors[index], vectors[other])
            if score is None:
                continue
            nearest.append({
                "source": other_source,
                "title": other_report.title or os.path.basename(other_source),
                "similarity": score,
                "differences": vectors_utils.differences(
                    dimensions, vectors[index], vectors[other], limit=2),
            })
        nearest.sort(key=lambda item: (-item["similarity"], item["title"]))
        rows.append({
            "source": source,
            "title": report.title or os.path.basename(source),
            "vector": vectors[index],
            "nearest": nearest,
        })
    return rows


def _similarity_document(jobs, by="timbre"):
    dimensions = _similarity_space(by)["dimensions"]
    return {
        "kind": "similarity",
        "version": __version__,
        "by": by,
        "dimensions": list(dimensions),
        "files": _similarity_pairs(jobs, by),
    }


def _similarity_text(jobs, by="timbre"):
    """返回相似度文本表（每文件两个最近邻）。"""
    space = _similarity_space(by)
    rows = _similarity_pairs(jobs, by)
    lines = [
        "%s · %d 个文件" % (space["title"], len(rows)),
        " 维度：%s" % space["note"],
        " " + "-" * 62,
        " %s %s %s %s %s" % (
            pad("文件", 22), pad("最接近", 22), pad("相似度", 8),
            pad("次接近", 22), pad("相似度", 8),
        ),
    ]
    for item in rows:
        if not item["nearest"]:
            lines.append(" %s %s" % (pad(item["title"], 22), "（音色信息不足，无法比较）"))
            continue
        top = item["nearest"][0]
        second = item["nearest"][1] if len(item["nearest"]) > 1 else None
        lines.append(" %s %s %s %s %s" % (
            pad(item["title"], 22),
            pad(top["title"], 22),
            pad("%.3f" % top["similarity"], 8),
            pad(second["title"] if second else "—", 22),
            pad("%.3f" % second["similarity"] if second else "—", 8),
        ))
    lines.append(" " + "-" * 62)
    seen = set()
    for item in rows:
        if not item["nearest"]:
            continue
        top = item["nearest"][0]
        pair = tuple(sorted((item["title"], top["title"])))
        if pair in seen:            # 相似度是对称的，同一对只解释一次
            continue
        seen.add(pair)
        deltas = "、".join("%s 差 %.2f" % (entry["dim"], entry["delta"])
                          for entry in top["differences"])
        lines.append(" %s ↔ %s：%s" % (item["title"], top["title"], deltas or "七维几乎一致"))
    return "\n".join(lines)


def _error_line(job, exc):
    """错误信息里往往已经带了文件名，避免打印成"a.mp3：a.mp3 无法解码"。"""
    message = str(exc)
    label = describe(job)
    if os.path.basename(label) in message:
        return message
    return "%s：%s" % (label, message)


def _collect_audio(paths):
    """从位置参数里挑出音频文件（目录会自动展开）。"""
    found = []
    for path in paths:
        if os.path.isdir(path):
            found.extend(scan_dir(path))
        elif os.path.isfile(path):
            kind_of(path)
            found.append(path)
        else:
            raise MediaError("找不到输入文件：%s" % path)
    return found


def _default_sections_out(audio_path):
    stem = os.path.splitext(os.path.basename(audio_path))[0]
    return "%s.sections.json" % stem


def _instruments_result(args, audio_path, start=None, end=None, source=None):
    from instruments import inference as instrument_inference
    return instrument_inference.analyze_audio(
        audio_path, model_path=args.instrument_model,
        window_seconds=args.instrument_window_seconds,
        hop_seconds=args.instrument_hop_seconds,
        aggregate=args.instrument_aggregate,
        min_confidence=args.instrument_min_confidence,
        top_k=args.instrument_top_k,
        include_windows=args.instrument_window_details,
        start=start, end=end, source=source,
        whitelist=args.instrument_whitelist,
        blacklist=args.instrument_blacklist,
        policy_path=args.instrument_policy,
        min_window_support=args.instrument_min_window_support)


def _run_sections(args, audio_options):
    """--struct 模式：按结构化文本分段，输出逐段报告 + 综合结论的 JSON。"""
    if args.start is not None or args.end is not None:
        sys.stderr.write("--struct 的分段区间写在结构化文本里，不能同时使用 --start/--end。\n")
        return 2
    if args.segments is not None:
        sys.stderr.write("提示：--struct 模式下 --segments 不起作用（分段由结构化文本定义）。\n")
    if args.json or args.markdown:
        sys.stderr.write("提示：--struct 模式固定输出 JSON（文件，或 --out - 写到标准输出）；--json/--markdown 不起作用。\n")

    try:
        audio_paths = _collect_audio(args.paths)
    except MediaError as exc:
        sys.stderr.write("%s\n" % exc)
        return 2
    if len(audio_paths) != 1:
        sys.stderr.write("--struct 需要且只需要一个音频文件（当前 %d 个）。\n" % len(audio_paths))
        return 2

    options = {
        key: value
        for key, value in audio_options.items()
        if key in ("bpm", "key", "raw", "decoder", "allow_transcode")
    }
    audio_path = audio_paths[0]
    try:
        if args.struct == "-":
            sections = sections_mod.parse_sections(sys.stdin.read())
        else:
            sections = sections_mod.load_sections(args.struct)
        document = sections_mod.analyze_sections(
            audio_path, sections, strict=args.strict_sections, whole=args.whole, **options
        )
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2

    if args.instruments:
        try:
            from mood.audio_features import read_audio
            source = read_audio(audio_path)
            document["instruments"] = _instruments_result(args, audio_path, source=source)
            analysis = document.get("analysis") or {}
            items = list(analysis.values()) if isinstance(analysis, dict) else list(analysis)
            final_sections = (document.get("finalReport") or {}).get("sections") or []
            for position, item in enumerate(items):
                report_dict = item.get("report") if isinstance(item, dict) else None
                if not isinstance(report_dict, dict):
                    continue
                audio = report_dict.get("audio") or {}
                start = audio.get("segment_start")
                end = audio.get("segment_end")
                if start is None or end is None:
                    continue
                section_result = _instruments_result(
                    args, audio_path, start, end, source=source)
                report_dict["instruments"] = section_result
                if position < len(final_sections) and isinstance(final_sections[position], dict):
                    final_sections[position]["instruments"] = section_result
        except (OSError, ValueError) as exc:
            sys.stderr.write("器乐识别失败：%s\n" % exc)
            return 2

    if args.out == "-":
        # 流水线模式：JSON 走 stdout（不落盘），人类可读摘要走 stderr，GUI 分开读
        _warn_coverage(document)
        with contextlib.redirect_stdout(sys.stderr):
            _print_sections(document, None)
        sys.stdout.write(json.dumps(document, ensure_ascii=False, indent=2))
        sys.stdout.write("\n")
        return 0

    out_path = args.out or _default_sections_out(audio_path)
    try:
        sections_mod.write_document(document, out_path)
    except OSError as exc:
        sys.stderr.write("写入 %s 失败：%s\n" % (out_path, exc))
        return 2

    _warn_coverage(document)
    _print_sections(document, out_path)
    return 0


def _warn_coverage(document):
    """重叠/空隙/乱序不阻止分析，但必须让用户看见。"""
    coverage = document["finalReport"].get("coverage") or {}
    overlaps = coverage.get("overlaps") or []
    gaps = coverage.get("gaps") or []
    if overlaps:
        total = sum(item["duration"] for item in overlaps)
        sys.stderr.write(
            "警告：分段存在重叠（共 %.2f 秒），综合结论已按时间轴覆盖加权：\n" % total
        )
        for item in overlaps[:5]:
            sys.stderr.write(
                "  %s 与 %s 在 %.1f~%.1fs 重叠 %.2fs\n"
                % (item["between"][0], item["between"][1],
                   item["start"], item["end"], item["duration"])
            )
    if gaps:
        total = sum(item["duration"] for item in gaps)
        sys.stderr.write("警告：分段之间有 %.2f 秒未被覆盖：\n" % total)
        for item in gaps[:5]:
            sys.stderr.write("  %.1f~%.1fs 未覆盖 %.2fs\n" % (item["start"], item["end"], item["duration"]))
    if coverage.get("out_of_order"):
        sys.stderr.write("警告：分段未按时间顺序书写，跨段走向已按时间重排。\n")


def _print_sections(document, out_path):
    final = document["finalReport"]
    coverage = final.get("coverage") or {}
    print("分段分析 · %s" % os.path.basename(document["source"]))
    scope = " %d 段 / 覆盖 %.1f 秒" % (document["section_count"], final["total_duration"])
    if coverage.get("sum_duration", 0) - coverage.get("covered_duration", 0) > sections_mod.OVERLAP_EPSILON:
        scope += "（合计 %.1f 秒，含重叠）" % coverage["sum_duration"]
    elif coverage.get("gaps"):
        scope += "（标注范围 %s）" % ("%.1f 秒" % coverage["span_duration"])
    print(scope)
    print(" " + "-" * 62)
    print(" %s %s %s %s %s %s %s" % (
        pad("#", 4), pad("段落", 12), pad("区间", 14), pad("效价", 7),
        pad("唤醒", 7), pad("能量", 7), "主导情绪",
    ))
    for key in sorted(document["analysis"], key=lambda item: int(item)):
        entry = document["analysis"][key]
        report = entry["report"]
        print(" %s %s %s %s %s %s %s" % (
            pad("%02d" % (int(key) + 1), 4),
            pad(entry["title"], 12),
            pad(entry["range"] + "s", 14),
            pad(signed(report["valence"]), 7),
            pad("%.2f" % report["arousal"], 7),
            pad("%.2f" % report.get("energy", 0.0), 7),
            report["dominant"],
        ))
    print(" " + "-" * 62)
    print(" 综合  %s · 效价 %s · 唤醒 %.2f · 能量 %.2f · 置信 %.2f" % (
        final["description"], signed(final["valence"]), final["arousal"],
        final.get("energy", 0.0), final["confidence"]))
    distribution = final.get("label_distribution") or []
    if distribution:
        print(" 分布  %s" % " · ".join(
            "%s %.0f%%" % (item["label"], item["share"] * 100.0) for item in distribution
        ))
    texture = final.get("texture") or {}
    if texture.get("summary"):
        print(" 音色  %s" % texture["summary"])
    if texture.get("signature"):
        print(" 质地  %s" % texture["signature"])
    print(" 结论  %s" % final["summary"])
    _print_reconcile(document.get("reconcile"))
    if out_path:
        print(" 已写入 %s" % os.path.abspath(out_path))
        print(" 查看   用 viewer.html 打开上述 JSON（拖入即可）")


def _print_reconcile(reconcile):
    """--whole 的对账行：两侧各自列出，不做合并或平均。"""
    if not reconcile:
        return
    whole = reconcile["whole"]
    sections = reconcile["sections"]
    delta = reconcile["delta"]
    print(" 对账  全曲单次 %s · 效价 %s · 唤醒 %.2f ｜ 分段汇总 %s · 效价 %s · 唤醒 %.2f" % (
        whole["dominant"], signed(whole["valence"]), whole["arousal"],
        sections["dominant"], signed(sections["valence"]), sections["arousal"],
    ))
    print("        差值 效价 %s · 唤醒 %s · 能量 %s ｜ %s" % (
        signed(delta["valence"]), signed(delta["arousal"]), signed(delta["energy"]),
        "坐标与标签都一致" if all(reconcile["agreement"].values()) else "见下方提示",
    ))
    for note in reconcile["notes"]:
        print("        提示 %s" % note)


def main(argv=None):
    _force_utf8()
    parser = argparse.ArgumentParser(
        prog="python lib/main.py",
        description="音频情绪分析：只看音频特征（纯 Python 标准库，无模型、无依赖）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/main.py data/sample_audio/sad_slow.wav\n"
               "  python lib/main.py 一首歌.mp3              # 本机有 ffmpeg 时自动转码\n"
               "  python lib/main.py data/sample_audio --json > moods.json\n"
               "  python lib/main.py 歌.mp3 --struct 分段.txt --out 报告.json",
    )
    parser.add_argument("paths", nargs="*", help="音频文件或目录")
    parser.add_argument("--version", action="version",
                        version="音乐情绪分析 %s" % __version__)
    parser.add_argument("--list-help-topics", action="store_true",
                        help="列出帮助主题")
    parser.add_argument("--help-topic", metavar="TOPIC", default=None,
                        help="显示指定主题的详细帮助")
    parser.add_argument("-j", "--json", action="store_true", help="输出 JSON")
    parser.add_argument("-m", "--markdown", action="store_true", help="输出 Markdown")
    parser.add_argument("--demo", action="store_true", help="分析 data/ 下的音频示例")
    parser.add_argument("--seconds", type=float, default=None,
                        help="音频最多分析多少秒，默认 60；传 0 分析整首")
    parser.add_argument("--bpm", type=float, default=None,
                        help="手动指定 BPM，覆盖自动节拍检测（切分音/自由节奏常检不准）")
    parser.add_argument("--key", default=None, metavar="KEY",
                        help="手动指定调性，覆盖自动判定：C / Am / F#m / Bb / Db 大调 都可")
    parser.add_argument("--start", type=float, default=None, help="只分析音频的这一秒开始")
    parser.add_argument("--end", type=float, default=None, help="只分析到音频的这一秒")
    parser.add_argument("--segments", type=int, default=None,
                        help="把（分析范围内的）音频均分成 N 段，各给一份情绪小结")
    parser.add_argument("--similar", action="store_true",
                        help="比较多个文件的相似度（需要 ≥2 个音频；不做逐首完整报告）")
    parser.add_argument("--by", choices=("timbre", "mood"), default="timbre",
                        help="--similar 用哪套向量：timbre=音色指纹（默认），mood=情绪向量（V/A 侧）")
    parser.add_argument("--full", action="store_true",
                        help="分析整首（默认只分析前 60 秒）")
    parser.add_argument("--struct", metavar="PATH", default=None,
                        help="按结构化文本分段分析（每行 '标题=起始-结束'），结果写入 JSON 文件；PATH 写 - 表示从标准输入读取")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="--struct 的 JSON 输出路径（默认 <音频名>.sections.json；写 - 表示输出到标准输出、不写文件；可视化用 viewer.html 打开）")
    parser.add_argument("--strict-sections", action="store_true",
                        help="结构化文本的分段必须严格分区：重叠 / 空隙 / 乱序都直接报错")
    parser.add_argument("--whole", action="store_true",
                        help="--struct 时额外做一次整首分析，与分段汇总对账（不改 finalReport，不合并标签）")
    parser.add_argument("--instruments", action="store_true",
                        help="启用器乐多标签识别（OpenMIC 20 类，默认关闭）")
    parser.add_argument("--instrument-model", default=None,
                        help="器乐模型 JSON 路径（默认 data/open_datasets/openmic_2018/instrument_model.json）")
    parser.add_argument("--instrument-top-k", type=int, default=5,
                        help="最多输出的器乐组合数量（默认 5）")
    parser.add_argument("--instrument-min-confidence", type=float, default=0.5,
                        help="器乐组合最低平均置信度（默认 0.5）")
    parser.add_argument("--instrument-window-seconds", type=float, default=10.0,
                        help="器乐识别滑窗长度（秒，默认 10）")
    parser.add_argument("--instrument-hop-seconds", type=float, default=5.0,
                        help="器乐识别滑窗步长（秒，默认 5）")
    parser.add_argument("--instrument-aggregate", choices=("mean", "max"), default="mean",
                        help="长音频窗口概率聚合方式")
    parser.add_argument("--instrument-window-details", action="store_true",
                        help="在报告中附带逐窗口器乐结果")
    parser.add_argument("--instrument-whitelist", default="",
                        help="器乐白名单，逗号分隔（非空时只输出这些类别）")
    parser.add_argument("--instrument-blacklist", default="",
                        help="器乐黑名单，逗号分隔（优先级高于白名单）")
    parser.add_argument("--instrument-policy", default=None,
                        help="器乐策略 JSON 文件（whitelist/blacklist；CLI 非空名单覆盖文件同类名单）")
    parser.add_argument("--instrument-min-window-support", type=float, default=0.5,
                        help="器乐组合所需最低窗口支持率（默认 0.5；单窗口片段恒为 1）")
    parser.add_argument("--raw-format", default=None, choices=sorted(RAW_FORMATS),
                        help="把输入当作裸 PCM 读取时的采样格式")
    parser.add_argument("--raw-rate", type=int, default=44100, help="裸 PCM 采样率，默认 44100")
    parser.add_argument("--raw-channels", type=int, default=1, help="裸 PCM 声道数，默认 1")
    parser.add_argument("--decoder", default=None,
                        help="外部解码器路径（默认在 PATH 里找 ffmpeg/avconv）")
    parser.add_argument("--no-transcode", action="store_true",
                        help="禁用外部转码，只接受标准库能直接解码的格式")
    args = parser.parse_args(argv)

    if args.list_help_topics:
        print(help_mod.render_topics())
        return 0
    if args.help_topic:
        try:
            print(help_mod.render(args.help_topic))
        except KeyError as exc:
            sys.stderr.write("%s\n" % exc.args[0])
            return 2
        return 0

    audio_options = {"decoder": args.decoder, "allow_transcode": not args.no_transcode}
    if args.full:
        audio_options["full"] = True
    if args.bpm is not None:
        audio_options["bpm"] = args.bpm
    if args.key is not None:
        audio_options["key"] = args.key
    if args.start is not None:
        audio_options["start"] = args.start
    if args.end is not None:
        audio_options["end"] = args.end
    if args.segments is not None:
        if args.segments < 1:
            sys.stderr.write("--segments 必须 ≥ 1（收到 %d）\n" % args.segments)
            return 2
        audio_options["segments"] = args.segments
    if args.raw_format:
        audio_options["raw"] = parse_raw_spec(args.raw_format, args.raw_rate, args.raw_channels)

    if args.struct:
        return _run_sections(args, audio_options)

    if args.whole:
        sys.stderr.write("--whole 需要配 --struct 使用（全曲参照用来对账分段结论）。\n")
        return 2

    if args.demo:
        paths = [path for path in _sample_dirs() if os.path.isdir(path)]
        if not paths:
            sys.stderr.write("示例目录不存在，请先运行 tools/make_demo_audio.py\n")
            return 2
    elif args.paths:
        paths = args.paths
    else:
        parser.print_help()
        return 1

    try:
        tasks = collect(paths)
    except MediaError as exc:
        sys.stderr.write("%s\n" % exc)
        return 2

    if not tasks:
        sys.stderr.write("没有可分析的文件。\n")
        return 2

    jobs = []
    failed = 0
    for job in tasks:
        try:
            jobs.append(analyze_job(
                job,
                max_seconds=args.seconds,
                audio_options=audio_options,
            ))
        except (ValueError, OSError, RuntimeError) as exc:
            failed += 1
            message = _error_line(job, exc)
            if job.get("origin") == "dir":
                # 目录里的个别文件分析不了，不该让整批任务失败
                sys.stderr.write("跳过 %s\n" % message)
                continue
            sys.stderr.write("%s\n" % message)
            return 2
    if not jobs:
        sys.stderr.write("没有可分析的文件（%d 个被跳过）。\n" % failed)
        return 2

    if args.instruments:
        from mood.audio_features import read_audio
        for source_path, report in jobs:
            try:
                source = read_audio(source_path)
                report.instruments = _instruments_result(
                    args, source_path, source=source)
                for segment in report.segments or []:
                    start = segment.get("start")
                    end = segment.get("end")
                    if start is not None and end is not None:
                        segment["instruments"] = _instruments_result(
                            args, source_path, start, end, source=source)
            except (OSError, ValueError) as exc:
                sys.stderr.write("器乐识别失败 %s：%s\n" % (source_path, exc))
                return 2

    if args.similar:
        if len(jobs) < 2:
            sys.stderr.write("--similar 至少需要 2 个音频文件（当前 %d 个）。\n" % len(jobs))
            return 2
        if args.markdown:
            sys.stderr.write("提示：--similar 固定输出文本表格，--markdown 不起作用。\n")
        if args.json:
            print(json.dumps(_similarity_document(jobs, args.by), ensure_ascii=False, indent=2))
        else:
            print(_similarity_text(jobs, args.by))
        return 0

    if args.json:
        if len(jobs) == 1:
            print(render_json(jobs[0][1], jobs[0][0]))
        else:
            print(json.dumps([to_dict(report, source) for source, report in jobs],
                             ensure_ascii=False, indent=2))
        return 0

    if args.markdown:
        print("\n\n".join(render_markdown(report, source) for source, report in jobs))
        return 0

    if len(jobs) > 1:
        print(_comparison(jobs))
        print()
    for source, report in jobs:
        print(render_text(report, source))
    return 0


if __name__ == "__main__":
    sys.exit(main())
