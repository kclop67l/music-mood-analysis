#!/usr/bin/env python3
"""Python API 巡览（三）：lib/tools 的函数式入口——不经过命令行。

    python examples/py/api_tools.py

覆盖 sections_gen / library / auto_sections / corpus_audit / tag_audit 的核心函数，
以及 tools.dev.synth（测试与示例用的音频合成器）。
make_demo_audio 只有 main()（会重写 data/ 下的示例 WAV），不在这里调用。
"""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import analyze_audio, analyze_sections, parse_sections  # noqa: E402
from mood.audiofile import read_audio  # noqa: E402
from tools import auto_sections, library, sections_gen  # noqa: E402
from tools.dev import corpus_audit, tag_audit  # noqa: E402
from tools.dev.synth import chord_track, silence, write_wav  # noqa: E402

AUDIO = os.path.join(ROOT, "examples", "audio")
CORPUS = os.path.join(ROOT, "examples", "corpus")
OUTPUT = os.path.join(ROOT, "examples", "output")


def main():
    os.makedirs(OUTPUT, exist_ok=True)

    # 1) sections_gen：小节 → 分段规划 → 文本 → 能被 parse_sections 原样读回
    numerator, denominator = sections_gen.parse_time_signature("3/4")
    bars = sections_gen.parse_bars("4,4,8")
    sections, warnings = sections_gen.plan_sections(
        32.0, 120, bars=bars, names=["引子", "主歌", "副歌"]
    )
    text = sections_gen.render(sections, bpm=120, key="Am")
    parsed = parse_sections(text)
    assert [item["title"] for item in parsed] == ["引子", "主歌", "副歌"] and not warnings
    print("sections_gen: %d/%d 拍 | 小节 %s | %d 段 | 首行 %s" % (
        numerator, denominator, bars, len(sections), text.splitlines()[0]))

    # 2) library：scan → cluster → build_index → 写索引 / CSV / M3U
    tracks, failed = library.scan(
        [os.path.join(AUDIO, "bright.wav"), os.path.join(AUDIO, "dark.wav")], max_seconds=5
    )
    groups = library.cluster(tracks)
    index = library.build_index(tracks, groups, failed, library.default_threshold("timbre"))
    library.write_index(index, os.path.join(OUTPUT, "31-tools-library.json"))
    library.write_csv(index, os.path.join(OUTPUT, "31-tools-library.csv"))
    playlists = library.write_playlists(index, os.path.join(OUTPUT, "31-tools-m3u"))
    print("library: %d 首 | %d 簇 | 失败 %d | 写出 3 个索引文件 + %d 个 M3U" % (
        len(tracks), len(groups), len(failed), len(playlists)))

    # 3) auto_sections：prune_boundaries（弱边界并段）→ render_text / build_document
    sections = [
        {"index": 1, "title": "段 1", "start": 0.0, "end": 12.0},
        {"index": 2, "title": "段 2", "start": 12.0, "end": 24.0},
        {"index": 3, "title": "段 3", "start": 24.0, "end": 48.0},
    ]
    boundaries = [
        {"time": 12.0, "confidence": 0.05, "novelty": 0.4},
        {"time": 24.0, "confidence": 0.4, "novelty": 0.8},
    ]
    params = {"window": 2.0, "hop": 1.0, "min_seconds": 8.0, "sigma": 1.0, "min_confidence": 0.2}
    draft, kept, merged = auto_sections.prune_boundaries(sections, boundaries, 0.2)
    draft_text = auto_sections.render_text(draft, "demo.wav", 48.0, params, merged=merged)
    document = auto_sections.build_document("demo.wav", 48.0, draft, boundaries, [], params, merged=merged)
    assert len(draft) == 2 and len(kept) == 1 and len(merged) == 1
    assert document["kind"] == "sections-draft"
    print("auto_sections: 门槛 0.2 砍 1 条边界 → %d 段 | kept %d | merged %d | 草稿首行 %s" % (
        len(draft), len(kept), len(merged), draft_text.splitlines()[0]))

    # 3b) auto_sections：半成品草稿加工（parse_draft → fill_draft_metadata → render_refined_text）
    src = read_audio(os.path.join(AUDIO, "demo.wav"))
    entries = auto_sections.parse_draft(
        "前奏=0:00-0:12, bpm=60\n主歌=0:12-0:32, key=C\n尾声=0:32-0:48\n"
    )
    skipped = auto_sections.fill_draft_metadata(entries, src)
    refined_text = auto_sections.render_refined_text(entries, "demo.wav", src.duration, "inline")
    assert not skipped and [entry["added"] for entry in entries] == [["key"], ["bpm"], ["bpm", "key"]]
    assert refined_text.splitlines()[-3].startswith("前奏=0:00-0:12, bpm=60")
    print("auto_sections refine: 补 bpm 2 段、key 2 段 | 首行 %s" % refined_text.splitlines()[-3])

    # 4) corpus_audit：load_rows / scan_files / match / measure / write_mapping
    rows = corpus_audit.load_rows([os.path.join(CORPUS, "seed_queries.csv")])
    files = corpus_audit.scan_files(os.path.join(CORPUS, "audio"))
    pairs, unmatched, missing, ambiguous = corpus_audit.match(files, rows, threshold=0.55)
    measured = corpus_audit.measure(pairs[0]["file"], pairs[0]["row"]["query"], max_seconds=3.0)
    corpus_audit.write_mapping(pairs, os.path.join(OUTPUT, "31-tools-mapping.csv"))
    assert len(pairs) == 3 and not unmatched and not missing and not ambiguous
    print("corpus_audit: 语料 %d 行 | 文件 %d 首 | 匹配 %d | measure: %s %.1f BPM" % (
        len(rows), len(files), len(pairs), measured["dominant"], measured["tempo_bpm"]))

    # 5) tag_audit：先用 mood 写一份分段文档，再 load_document → audit → render_text
    draft_sections = parse_sections("A=0:00-0:24\nB=0:24-0:48")
    doc = analyze_sections(os.path.join(AUDIO, "demo.wav"), draft_sections)
    doc_path = os.path.join(OUTPUT, "31-tools-sections.json")
    with open(doc_path, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, ensure_ascii=False)
    reports, final = tag_audit.load_document(doc_path)
    result = tag_audit.audit(reports, final)
    first_line = tag_audit.render_text(result, "31-tools-sections.json").splitlines()[0]
    print("tag_audit: %d 段 | 场景阈值 %.2f | %s" % (len(reports), result["scene_floor"], first_line))

    # 6) synth：合成 → 写 WAV → 直接分析（测试与示例共用的音频合成器）
    tone_path = os.path.join(OUTPUT, "31-tools-tone.wav")
    samples = chord_track(duration=5.0, bpm=144.0) + silence(duration=2.0)
    write_wav(tone_path, samples)
    tone = analyze_audio(tone_path, max_seconds=5)
    print("synth: %d 采样 | 分析 %s %.0f BPM" % (len(samples), tone.dominant, tone.audio["tempo_bpm"]))


if __name__ == "__main__":
    main()
