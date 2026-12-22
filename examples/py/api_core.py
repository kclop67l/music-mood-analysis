#!/usr/bin/env python3
"""Python API 巡览（一）：顶层 mood 公开面。

    python examples/py/api_core.py

覆盖 mood.__all__ 的 13 个名字（analyze_audio / analyze_features / extract / read_audio /
analyze_sections / parse_sections / load_sections / compose / tags_for / PROTOTYPES /
MoodReport / AudioFeatures / __version__），以及 mood.report 的序列化与常见异常。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import mood  # noqa: E402
from mood import (  # noqa: E402
    AudioFeatures,
    MoodReport,
    PROTOTYPES,
    analyze_audio,
    analyze_features,
    analyze_sections,
    compose,
    extract,
    load_sections,
    parse_sections,
    read_audio,
    tags_for,
)
from mood import descriptors, report as report_mod  # noqa: E402
from mood.audiofile import parse_raw_spec  # noqa: E402
from mood.sections import SectionError  # noqa: E402

AUDIO = os.path.join(ROOT, "examples", "audio")
DRAFTS = os.path.join(ROOT, "examples", "drafts")


def main():
    print("版本:", mood.__version__, "| 原型:", len(PROTOTYPES), "个，如", PROTOTYPES[0].name)

    # 1) analyze_audio：限时 + 手动覆盖 bpm / key + 自定义标题
    report = analyze_audio(
        os.path.join(AUDIO, "dark.wav"), max_seconds=10, bpm=96, key="Am", title="手动覆盖示例"
    )
    assert isinstance(report, MoodReport)
    assert report.title == "手动覆盖示例"
    assert report.audio["tempo_source"] == "manual" and report.audio["key_source"] == "manual"
    assert abs(report.audio["tempo_bpm"] - 96.0) < 0.01 and report.audio["key"] == "A 小调"
    print("analyze_audio: 主导 %s | 效价 %+.2f 唤醒 %.2f | bpm %.0f（自动 %s）| key %s（自动 %s）" % (
        report.dominant, report.valence, report.arousal, report.audio["tempo_bpm"],
        report.audio["tempo_detected"], report.audio["key"], report.audio["key_detected"]))

    # 2) 显式区间 start/end（不受默认 60 秒窗口限制）
    ranged = analyze_audio(os.path.join(AUDIO, "bright.wav"), start=2, end=6)
    assert abs(ranged.audio["segment_start"] - 2.0) < 0.01
    assert abs(ranged.audio["analyzed_seconds"] - 4.0) < 0.05
    print("区间分析: %.1f~%.1f 秒，共 %.1f 秒" % (
        ranged.audio["segment_start"], ranged.audio["segment_end"], ranged.audio["analyzed_seconds"]))

    # 3) 等分分段 segments=N
    even = analyze_audio(os.path.join(AUDIO, "demo.wav"), segments=4, max_seconds=24)
    assert len(even.segments) == 4 and even.dominant_source == "sections"
    print("segments 分段: %d 段，第一段 %s" % (len(even.segments), even.segments[0]["dominant"]))

    # 4) extract / read_audio / analyze_features
    features = extract(os.path.join(AUDIO, "bright.wav"), max_seconds=5)
    assert isinstance(features, AudioFeatures)
    print("extract: bpm %.0f | 调性 %s | 质心 %d Hz" % (
        features.tempo_bpm, features.key_label, round(features.centroid_hz)))
    source = read_audio(os.path.join(AUDIO, "dark.wav"))
    print("read_audio: %s %s %d Hz %d 声道 %.1f 秒" % (
        source.container, source.codec, source.rate, len(source.channels), source.duration))
    from_features = analyze_features("手工特征", features)
    assert isinstance(from_features, MoodReport)
    print("analyze_features: 主导 %s | 效价 %+.2f" % (from_features.dominant, from_features.valence))

    # 5) 裸 PCM：parse_raw_spec 生成 raw 规格
    spec = parse_raw_spec("s16le", rate=8000, channels=1)
    pcm = analyze_audio(os.path.join(AUDIO, "raw.pcm"), raw=spec, max_seconds=3)
    assert pcm.audio["analyzed_seconds"] <= 3.05
    print("裸 PCM: %s | 分析 %.1f 秒" % (pcm.audio["container"], pcm.audio["analyzed_seconds"]))

    # 6) 分段：parse_sections / load_sections / analyze_sections
    draft_path = os.path.join(DRAFTS, "01-basic.sections.txt")
    with open(draft_path, encoding="utf-8") as handle:
        sections = parse_sections(handle.read())
    assert sections == load_sections(draft_path)
    document = analyze_sections(os.path.join(AUDIO, "demo.wav"), sections)
    final = document["finalReport"]
    assert document["section_count"] == 3
    print("analyze_sections: %d 段 | 覆盖 %.0f 秒 | 主导 %s | 版本 %s" % (
        document["section_count"], final["total_duration"], final["dominant"], document["version"]))

    # 7) strict=True：重叠/空隙直接抛 SectionError
    overlapping = [{"title": "A", "start": 0.0, "end": 10.0}, {"title": "B", "start": 8.0, "end": 12.0}]
    try:
        analyze_sections(os.path.join(AUDIO, "demo.wav"), overlapping, strict=True)
        raise AssertionError("strict=True 应当抛 SectionError")
    except SectionError as error:
        print("strict 拒绝:", str(error).strip())

    # 8) whole=True：额外做一次整首分析 + 对账；finalReport 一个字段都不改
    whole = analyze_sections(os.path.join(AUDIO, "demo.wav"), sections, whole=True)
    assert whole["finalReport"] == final, "whole 不应改动 finalReport"
    print("whole=True: 对账键 %s | 主导一致 %s" % (
        sorted(whole["reconcile"].keys()), whole["reconcile"]["agreement"]["dominant"]))

    # 9) 情绪层：compose / tags_for / PROTOTYPES
    mixture = compose(0.36, 0.61, top=2)
    print("compose: %s | tags_for: %s" % (
        [(name, round(share, 3)) for name, share in mixture], tags_for(0.36, 0.61, 0.5, mixture=mixture)))

    # 10) 描述层：descriptors 的函数式入口
    print("descriptors: %d 条分档 | 维度 %s | texture 键 %s" % (
        len(descriptors.audio_descriptors(features)),
        sorted(descriptors.section_features(features).keys()),
        sorted(descriptors.texture(features).keys())))
    print("timbre_axes 键:", sorted(descriptors.timbre_axes(features).keys()),
          "| timbre_summary:", descriptors.timbre_summary(descriptors.timbre_axes(features)))
    groups = descriptors.group_by_source(descriptors.audio_descriptors(features))
    print("group_by_source:", ["%s/%s" % (key[0], key[1]) for key, _items in groups])

    # 11) 序列化（mood.report）
    data = report_mod.to_dict(report, os.path.join(AUDIO, "dark.wav"))
    assert data["version"] == mood.__version__ and isinstance(data["labels"], dict)
    print("to_dict: %d 个顶层键 | labels %s" % (len(data), data["labels"]))
    print("render_text %d 行 | render_markdown %d 行 | render_json %d 字节" % (
        len(report_mod.render_text(report).splitlines()),
        len(report_mod.render_markdown(report).splitlines()),
        len(report_mod.render_json(report))))


if __name__ == "__main__":
    main()
