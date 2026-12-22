#!/usr/bin/env python3
"""把项目当库用：分析、相似度、分段汇总——不经过命令行。

    python examples/py/library_usage.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import analyze_audio, analyze_sections, emotion_vector, fingerprint, parse_sections  # noqa: E402
from mood import vectors  # noqa: E402

AUDIO = os.path.join(ROOT, "examples", "audio")
DRAFT = os.path.join(ROOT, "examples", "drafts", "01-basic.sections.txt")


def main():
    bright = analyze_audio(os.path.join(AUDIO, "bright.wav"))
    dark = analyze_audio(os.path.join(AUDIO, "dark.wav"))

    for label, report in (("bright", bright), ("dark", dark)):
        print("%-6s 主导 %-4s 效价 %+.2f 唤醒 %.2f 能量 %.2f 调性 %s" % (
            label, report.dominant, report.valence, report.arousal,
            report.energy, report.audio["key"]))

    # 两套向量、同一个相似度口径：音色指纹（七维）与情绪向量（两维）
    timbre = vectors.similarity(
        fingerprint.DIMENSIONS, fingerprint.of(bright), fingerprint.of(dark)
    )
    mood = vectors.similarity(
        emotion_vector.DIMENSIONS, emotion_vector.of(bright), emotion_vector.of(dark)
    )
    print("音色相似度 %.3f（七维，不含 V/A）" % timbre)
    print("情绪相似度 %.3f（两维 V/A）" % mood)

    with open(DRAFT, encoding="utf-8") as handle:
        sections = parse_sections(handle.read())
    document = analyze_sections(os.path.join(AUDIO, "demo.wav"), sections)
    final = document["finalReport"]
    print("分段分析 %d 段 · 覆盖 %.1f 秒 · 整体 %s · 效价 %+.2f" % (
        document["section_count"], final["total_duration"], final["dominant"], final["valence"]))
    for index in sorted(document["analysis"], key=int):
        entry = document["analysis"][index]
        print("  %-6s %-14s %s" % (entry["title"], entry["range"], entry["report"]["dominant"]))


if __name__ == "__main__":
    main()
