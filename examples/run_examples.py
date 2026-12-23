#!/usr/bin/env python3
"""一键跑完 examples/ 里的所有示例，并把产物收进 examples/output/。

    python examples/run_examples.py          # 跑全部
    python examples/run_examples.py --keep   # 保留上一次 output/（默认会重建）

每个示例 = 一条真实命令 + 一组断言（返回码、产物、关键字段），跑完打印表格，
失败的会写明原因；`examples/README.md` 里有人读版的目录与预期。
"""

import argparse
import concurrent.futures
import gzip
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES = os.path.join(ROOT, "examples")
OUTPUT = os.path.join(EXAMPLES, "output")
PY = sys.executable


class Context(object):
    def __init__(self, result):
        self.result = result
        self.text = (result.stdout or "") + (result.stderr or "")

    def json(self, relative):
        path = os.path.join(ROOT, relative)
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)

    def stdout_json(self):
        return json.loads(self.result.stdout)

    def has(self, needle):
        return needle in self.text

    def file_exists(self, relative):
        return os.path.isfile(os.path.join(ROOT, relative))


def expect(problems, condition, message):
    if not condition:
        problems.append(message)


def check_single(ctx, problems):
    expect(problems, ctx.has("音频特征"), "文本报告里应有「音频特征」")
    expect(problems, ctx.has("调式"), "文本报告里应有「调式」一行")


def check_json(ctx, problems):
    data = ctx.stdout_json()
    expect(problems, data.get("source_kind") == "audio", "source_kind 应为 audio")
    expect(problems, "key" in data.get("audio", {}), "audio 里应有 key")
    expect(problems, data["audio"].get("key_source") == "detected", "自动路径 key_source 应为 detected")


def check_markdown(ctx, problems):
    expect(problems, ctx.has("| 效价 |"), "Markdown 应有「| 效价 |」表格行")


def check_seconds(ctx, problems):
    data = ctx.stdout_json()
    seconds = data["audio"]["analyzed_seconds"]
    expect(problems, seconds <= 10.1, "只分析 10 秒，实际 %.2f" % seconds)


def check_full(ctx, problems):
    data = ctx.stdout_json()
    seconds = data["audio"]["analyzed_seconds"]
    expect(problems, seconds >= 71.5, "整首 72 秒，实际只分析了 %.2f（--full 应越过默认 60 秒窗口）" % seconds)


def check_range(ctx, problems):
    data = ctx.stdout_json()
    audio = data["audio"]
    expect(problems, abs(audio["segment_start"] - 8.0) < 0.05, "起点应为 8 秒")
    expect(problems, abs(audio["analyzed_seconds"] - 8.0) < 0.3, "区间应为 8 秒")


def check_bpm(ctx, problems):
    audio = ctx.stdout_json()["audio"]
    expect(problems, audio["tempo_source"] == "manual", "tempo_source 应为 manual")
    expect(problems, abs(audio["tempo_bpm"] - 96.0) < 0.01, "tempo_bpm 应为 96")


def check_key(ctx, problems):
    audio = ctx.stdout_json()["audio"]
    expect(problems, audio["key_source"] == "manual", "key_source 应为 manual")
    expect(problems, audio["key"] == "A 小调", "key 应为 A 小调，实际 %r" % audio["key"])
    expect(problems, bool(audio["key_detected"]), "手动时应保留自动判定值")


def check_segments(ctx, problems):
    data = ctx.stdout_json()
    expect(problems, len(data.get("segments") or []) == 4, "应有 4 个等分段落")


def check_struct(ctx, problems):
    document = ctx.json("examples/output/10-struct.json")
    expect(problems, document["section_count"] == 3, "应切成 3 段")
    expect(problems, abs(document["finalReport"]["total_duration"] - 48.0) < 0.2,
           "覆盖时长应约 48 秒")


def check_struct_bpm_key(ctx, problems):
    document = ctx.json("examples/output/11-struct-bpm-key.json")
    analysis = document["analysis"]
    expect(problems, abs(analysis["0"]["report"]["audio"]["tempo_bpm"] - 60.0) < 0.01,
           "第一段 bpm 应为 60")
    expect(problems, analysis["1"]["report"]["audio"]["key"] == "C 大调",
           "第二段 key 应为 C 大调")
    expect(problems, abs(analysis["2"]["report"]["audio"]["tempo_bpm"] - 132.0) < 0.01,
           "第三段 bpm 应为 132")
    expect(problems, analysis["2"]["report"]["audio"]["key"] == "A 小调",
           "第三段 key 应为 A 小调")


def check_overlap(ctx, problems):
    document = ctx.json("examples/output/12-overlap.json")
    coverage = document["finalReport"]["coverage"]
    expect(problems, len(coverage["overlaps"]) == 1, "应有 1 处重叠")
    expect(problems, len(coverage["gaps"]) == 1, "应有 1 处空隙")
    expect(problems, ctx.has("重叠"), "终端应提示重叠")


def check_strict_failed(ctx, problems):
    expect(problems, ctx.result.returncode == 2, "严格模式应返回退出码 2")
    expect(problems, ctx.has("严格模式"), "错误信息应提到严格模式")


def check_whole(ctx, problems):
    document = ctx.json("examples/output/14-whole.json")
    expect(problems, "wholeReport" in document, "应有 wholeReport")
    expect(problems, "reconcile" in document, "应有 reconcile")
    expect(problems, document["reconcile"]["policy"].startswith("两侧标签各自列出"),
           "对账口径应为「只参照、不合并」")


def check_similar(ctx, problems):
    expect(problems, ctx.has("相似度"), "应有相似度表格")
    expect(problems, ctx.has("bright"), "应列出 bright.wav")


def check_similar_mood(ctx, problems):
    expect(problems, ctx.has("情绪向量"), "应使用情绪向量空间")


def check_library(ctx, problems):
    expect(problems, ctx.file_exists("examples/output/17-library.json"), "应有索引 JSON")
    expect(problems, ctx.file_exists("examples/output/17-library.csv"), "应有 CSV")
    playlists = os.path.join(ROOT, "examples/output/17-m3u")
    count = len([name for name in os.listdir(playlists) if name.endswith(".m3u")]) if os.path.isdir(playlists) else 0
    expect(problems, count >= 1, "应至少写出一个 M3U 歌单")
    document = ctx.json("examples/output/17-library.json")
    expect(problems, document["by"] == "timbre", "默认应按音色聚类")


def check_library_mood(ctx, problems):
    document = ctx.json("examples/output/18-library-mood.json")
    expect(problems, document["by"] == "mood", "应按情绪聚类")


def check_auto(ctx, problems):
    expect(problems, ctx.file_exists("examples/output/19-auto.sections.txt"), "应有分段草稿")
    document = ctx.json("examples/output/19-auto.json")
    expect(problems, len(document["sections"]) >= 1, "草稿至少要有一段")
    expect(problems, document["kind"] == "sections-draft", "JSON 类型应为 sections-draft")
    expect(problems, all(item.get("bpm") and item.get("key") for item in document["sections"]),
           "每段应带自动检测的 bpm / key 元数据")
    with open(os.path.join(ROOT, "examples/output/19-auto.sections.txt"), encoding="utf-8") as handle:
        body = [line for line in handle.read().splitlines() if line and not line.startswith("#")]
    expect(problems, body and "bpm=" in body[0] and "key=" in body[0],
           "草稿正文应带 bpm= / key=")


def check_auto_refine(ctx, problems):
    path = os.path.join(ROOT, "examples/output/35-auto-refined.sections.txt")
    expect(problems, ctx.file_exists("examples/output/35-auto-refined.sections.txt"),
           "应有补全后的草稿")
    document = ctx.json("examples/output/35-auto-refined.json")
    expect(problems, document.get("mode") == "refine", "JSON 应标记 mode=refine")
    expect(problems, len(document.get("sections") or []) == 3, "应保留 3 段")
    expect(problems, [item.get("added") for item in document["sections"]]
           == [["key"], ["bpm"], ["bpm", "key"]],
           "每段应只补缺失的字段")
    with open(path, encoding="utf-8") as handle:
        body = [line for line in handle.read().splitlines() if line and not line.startswith("#")]
    expect(problems, body and body[0].startswith("前奏=0:00-0:12, bpm=60"),
           "原有标签 / 区间 / 已有 bpm 应原样保留")
    expect(problems, body and body[1].startswith("主歌=0:12-0:32, key=C"),
           "原有标签 / 区间 / 已有 key 应原样保留")
    expect(problems, body and body[2].startswith("尾声=0:32-0:48, bpm=") and "key=" in body[2],
           "缺失字段应被补齐")
    expect(problems, "bpm=60" in body[0] and "key=" in body[0],
           "已有 bpm 应保留并补上 key")


def check_auto_confidence(ctx, problems):
    document = ctx.json("examples/output/20-auto-conf.json")
    expect(problems, document["params"]["min_confidence"] == 0.2, "应记录置信门槛 0.2")
    expect(problems, "merged" in document, "应带 merged 记录")
    expect(problems, all(not item["kept"] or item["confidence"] >= 0.2
                         for item in document["boundaries"]),
           "保留的边界都应达到门槛")


def check_auto_hp(ctx, problems):
    path = "examples/output/36-auto-hp.sections.txt"
    expect(problems, ctx.file_exists(path), "应有高精度版分段草稿")
    document = ctx.json("examples/output/36-auto-hp.json")
    expect(problems, document.get("kind") == "sections-draft", "JSON 类型应为 sections-draft")
    params = document.get("params") or {}
    expect(problems, params.get("boundary_refine") and params.get("repeat_consistency")
           and params.get("key_consistency"), "高精度版默认应开启三项增强")
    expect(problems, "repeat" in document, "JSON 应带 repeat 记录")
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        text = handle.read()
    body = [line for line in text.splitlines() if line and not line.startswith("#")]
    expect(problems, "lib/tools/auto_sections_high_precision.py" in text,
           "草稿头应标明高精度版脚本")
    expect(problems, body and "bpm=" in body[0] and "key=" in body[0],
           "草稿正文应带 bpm= / key=")


def check_auto_hp_refine(ctx, problems):
    path = "examples/output/37-auto-hp-refined.sections.txt"
    expect(problems, ctx.file_exists(path), "应有高精度版补全后的草稿")
    document = ctx.json("examples/output/37-auto-hp-refined.json")
    expect(problems, document.get("mode") == "refine", "JSON 应标记 mode=refine")
    expect(problems, document.get("tool") == "auto_sections_high_precision",
           "JSON 的 tool 应为 auto_sections_high_precision")
    expect(problems, [item.get("added") for item in document.get("sections") or []]
           == [["key"], ["bpm"], ["bpm", "key"]], "每段应只补缺失的字段")
    with open(os.path.join(ROOT, path), encoding="utf-8") as handle:
        body = [line for line in handle.read().splitlines() if line and not line.startswith("#")]
    expect(problems, body and body[0].startswith("前奏=0:00-0:12, bpm=60"),
           "原有标签 / 区间 / 已有 bpm 应原样保留")
    expect(problems, body and body[1].startswith("主歌=0:12-0:32, key=C"),
           "原有标签 / 区间 / 已有 key 应原样保留")
    expect(problems, body and body[2].startswith("尾声=0:32-0:48, bpm=") and "key=" in body[2],
           "缺失字段应被补齐")


def check_sections_gen(ctx, problems):
    path = os.path.join(ROOT, "examples/output/21-generated.sections.txt")
    expect(problems, os.path.isfile(path), "应生成分段文本")
    with open(path, encoding="utf-8") as handle:
        lines = [line for line in handle.read().splitlines() if line and not line.startswith("#")]
    expect(problems, len(lines) >= 5, "应有 5 段以上")
    expect(problems, "bpm=128" in lines[0], "第一行应带 bpm=128")
    expect(problems, "key=Gm" in lines[0], "第一行应带 key=Gm")


def check_corpus_audit(ctx, problems):
    document = ctx.json("examples/output/22-audit.json")
    corpus = document["corpus"]
    expect(problems, corpus["matched"] == 3, "3 首语料都应匹配上，实际 %s" % corpus["matched"])
    expect(problems, ctx.file_exists("examples/output/22-mapping.csv"), "应写出匹配表")


def check_tag_audit(ctx, problems):
    expect(problems, ctx.has("标签审计"), "应打印标签审计表")


def check_raw(ctx, problems):
    data = ctx.stdout_json()
    expect(problems, data["audio"]["analyzed_seconds"] <= 6.1, "裸 PCM 只有 6 秒")
    expect(problems, data["audio"]["sample_rate"] == 8000, "采样率应为 8000")


def check_demo(ctx, problems):
    expect(problems, ctx.has("音频特征"), "示例材料应能分析")


def check_version(ctx, problems):
    expect(problems, "音乐情绪分析" in ctx.text, "应打印产品名")


def check_library_from_index(ctx, problems):
    document = ctx.json("examples/output/27-library-mood.json")
    expect(problems, document["by"] == "mood", "应按情绪空间重聚类")


def check_library_usage(ctx, problems):
    expect(problems, ctx.has("音色相似度"), "应打印音色相似度")
    expect(problems, ctx.has("分段分析"), "应打印分段汇总")


def check_api_core(ctx, problems):
    for needle in ("analyze_audio:", "区间分析", "segments 分段", "extract:", "read_audio:",
                   "analyze_features:", "裸 PCM", "analyze_sections:", "strict 拒绝",
                   "whole=True", "compose:", "descriptors:", "to_dict:", "render_text"):
        expect(problems, ctx.has(needle), "应演示「%s」" % needle)


def check_api_similarity(ctx, problems):
    for needle in ("音色维度", "bright 指纹", "音色相似度", "差异最大的 3 维", "音色 rank",
                   "情绪向量", "情绪相似度", "情绪 rank", "vectors.similarity", "无公共维度"):
        expect(problems, ctx.has(needle), "应演示「%s」" % needle)


def check_api_tools(ctx, problems):
    for needle in ("sections_gen:", "library:", "auto_sections:", "auto_sections refine:",
                   "corpus_audit:", "tag_audit:", "synth:"):
        expect(problems, ctx.has(needle), "应演示「%s」" % needle)
    for rel in ("examples/output/31-tools-library.json", "examples/output/31-tools-library.csv",
                "examples/output/31-tools-mapping.csv", "examples/output/31-tools-sections.json",
                "examples/output/31-tools-tone.wav"):
        expect(problems, ctx.file_exists(rel), "应写出 %s" % rel)


def check_compact_json(ctx, problems):
    expect(problems, ctx.has("JSON 提纯"), "应打印提纯摘要")
    expect(problems, ctx.has("已写入"), "应打印写出路径")
    document = ctx.json("examples/output/32-compact.json")
    report = document["analysis"]["0"]["report"]
    expect(problems, "descriptors" not in report, "lean 应去掉 descriptors")
    expect(problems, "dominant" in report, "lean 应保留主导情绪")
    expect(problems, "cues" not in report.get("audio", {}), "lean 应去掉 audio.cues")
    expect(problems, "sections" in document["finalReport"], "应保留 finalReport.sections")
    source = os.path.getsize(os.path.join(ROOT, "examples/output/14-whole.json"))
    target = os.path.getsize(os.path.join(ROOT, "examples/output/32-compact.json"))
    expect(problems, target < source, "提纯后应比原文件小")


def check_physical_descriptors(ctx, problems):
    data = ctx.stdout_json()
    values = {(item["group"], item["name"]): item["value"] for item in data.get("descriptors", [])}
    expect(problems, values.get(("音色", "谐波性")) == "谐波稀疏",
           "谐波性的取值应是谐波稀疏：实际 %r" % values.get(("音色", "谐波性")))
    expect(problems, values.get(("频谱", "频谱平坦度")) == "频谱很平",
           "频谱平坦度应为频谱很平：实际 %r" % values.get(("频谱", "频谱平坦度")))
    expect(problems, values.get(("频谱", "谱峰密度")) == "谱峰密集", "谱峰密度应为谱峰密集")
    expect(problems, values.get(("频谱", "音级分散")) == "音级分散", "音级分散应为音级分散")
    expect(problems, values.get(("频谱", "安静帧平坦度")) == "安静处平坦", "安静帧平坦度应为安静处平坦")
    summary = (data.get("texture") or {}).get("summary", "")
    expect(problems, "谐波结构弱" in summary, "音色速写应写谐波结构弱")
    expect(problems, "噪声" not in ctx.text, "输出里不应再出现「噪声」标签")


def check_compact_gzip(ctx, problems):
    path = os.path.join(ROOT, "examples/output/33-compact.json.gz")
    expect(problems, os.path.isfile(path), "应写出 .json.gz")
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        document = json.load(handle)
    expect(problems, "wholeReport" not in document, "mini 应去掉 wholeReport")
    report = document["analysis"]["0"]["report"]
    expect(problems, "audio" not in report, "mini 应去掉 audio")
    expect(problems, report.get("dominant"), "mini 应保留 dominant")


CASES = [
    dict(id="01-single-report", title="单曲文本报告", check=check_single,
         cmd=["lib/main.py", "examples/audio/bright.wav"]),
    dict(id="02-single-json", title="单曲 JSON", check=check_json,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json"]),
    dict(id="03-markdown", title="Markdown 报告", check=check_markdown,
         cmd=["lib/main.py", "examples/audio/bright.wav", "-m"]),
    dict(id="04-seconds", title="只分析前 10 秒", check=check_seconds,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json", "--seconds", "10"]),
    dict(id="05-full", title="分析整首（--full）", check=check_full,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json", "--full"]),
    dict(id="06-range", title="只分析 8~16 秒", check=check_range,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json", "--start", "8", "--end", "16"]),
    dict(id="07-manual-bpm", title="手动 BPM（--bpm 96）", check=check_bpm,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json", "--bpm", "96"]),
    dict(id="08-manual-key", title="手动调性（--key Am）", check=check_key,
         cmd=["lib/main.py", "examples/audio/bright.wav", "--json", "--key", "Am"]),
    dict(id="09-segments", title="等分 4 段（--segments）", check=check_segments,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--json", "--segments", "4"]),
    dict(id="10-struct", title="结构化分段（--struct）", check=check_struct,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--struct",
              "examples/drafts/01-basic.sections.txt", "--out", "examples/output/10-struct.json"]),
    dict(id="11-struct-bpm-key", title="段内 bpm / key 覆盖", check=check_struct_bpm_key,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--struct",
              "examples/drafts/02-bpm-key.sections.txt", "--out",
              "examples/output/11-struct-bpm-key.json"]),
    dict(id="12-struct-overlap", title="重叠与空隙的告警", check=check_overlap,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--struct",
              "examples/drafts/03-overlap-gap.sections.txt", "--out",
              "examples/output/12-overlap.json"]),
    dict(id="13-struct-strict", title="严格分区（预期报错）", check=check_strict_failed,
         expect_fail=True,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--struct",
              "examples/drafts/03-overlap-gap.sections.txt", "--strict-sections",
              "--out", "examples/output/13-should-not-exist.json"]),
    dict(id="14-struct-whole", title="全曲参照与对账（--whole）", check=check_whole,
         cmd=["lib/main.py", "examples/audio/demo.wav", "--struct",
              "examples/drafts/01-basic.sections.txt", "--whole", "--out",
              "examples/output/14-whole.json"]),
    dict(id="15-similar-timbre", title="相似度：音色指纹", check=check_similar,
         cmd=["lib/main.py", "examples/audio/bright.wav", "examples/audio/dark.wav", "--similar"]),
    dict(id="16-similar-mood", title="相似度：情绪向量", check=check_similar_mood,
         cmd=["lib/main.py", "examples/audio/bright.wav", "examples/audio/dark.wav",
              "--similar", "--by", "mood"]),
    dict(id="17-library", title="库模式：聚类 + CSV + M3U", check=check_library,
         cmd=["lib/tools/library.py", "examples/audio", "--out", "examples/output/17-library.json",
              "--csv", "examples/output/17-library.csv", "--m3u", "examples/output/17-m3u"]),
    dict(id="18-library-mood", title="库模式：按情绪聚类", check=check_library_mood,
         cmd=["lib/tools/library.py", "examples/audio", "--by", "mood",
              "--out", "examples/output/18-library-mood.json"]),
    dict(id="19-auto-sections", title="自动分段草稿", check=check_auto,
         cmd=["lib/tools/auto_sections.py", "examples/audio/demo.wav",
              "--out", "examples/output/19-auto.sections.txt",
              "--json", "examples/output/19-auto.json"]),
    dict(id="20-auto-confidence", title="自动分段：置信门槛并段", check=check_auto_confidence,
         cmd=["lib/tools/auto_sections.py", "examples/audio/demo.wav", "--min-confidence", "0.2",
              "--out", "examples/output/20-auto-conf.sections.txt",
              "--json", "examples/output/20-auto-conf.json"]),
    dict(id="21-sections-gen", title="按小节生成分段文本", check=check_sections_gen,
         cmd=["lib/tools/sections_gen.py", "--duration", "96", "--bpm", "128", "--time", "4/4",
              "--bars", "4,4,8,8,8", "--names", "引子,主歌,预副歌,副歌,间奏",
              "--embed-bpm", "--key", "Gm", "--embed-key",
              "--out", "examples/output/21-generated.sections.txt"]),
    dict(id="22-corpus-audit", title="语料审计（自带小语料）", check=check_corpus_audit,
         cmd=["lib/tools/dev/corpus_audit.py", "--dir", "examples/corpus/audio",
              "--corpus", "examples/corpus/seed_queries.csv",
              "--out", "examples/output/22-audit.json",
              "--mapping", "examples/output/22-mapping.csv"]),
    dict(id="23-tag-audit", title="标签审计（对结构化分段结果）", check=check_tag_audit,
         cmd=["lib/tools/dev/tag_audit.py", "examples/output/10-struct.json"]),
    dict(id="24-raw-pcm", title="裸 PCM 输入", check=check_raw,
         cmd=["lib/main.py", "examples/audio/raw.pcm", "--raw-format", "s16le",
              "--raw-rate", "8000", "--json"]),
    dict(id="25-demo", title="内置示例（--demo）", check=check_demo,
         cmd=["lib/main.py", "--demo"]),
    dict(id="26-version", title="版本号（--version）", check=check_version,
         cmd=["lib/main.py", "--version"]),
    dict(id="27-library-from-index", title="库模式：从索引重聚类", check=check_library_from_index,
         cmd=["lib/tools/library.py", "--from-index", "examples/output/17-library.json",
              "--by", "mood", "--out", "examples/output/27-library-mood.json"]),
    dict(id="28-library-usage", title="作为库调用（Python API）", check=check_library_usage,
         cmd=["examples/py/library_usage.py"]),
    dict(id="29-api-core", title="Python API：顶层公开面", check=check_api_core,
         cmd=["examples/py/api_core.py"]),
    dict(id="30-api-similarity", title="Python API：相似度", check=check_api_similarity,
         cmd=["examples/py/api_similarity.py"]),
    dict(id="31-api-tools", title="Python API：tools 函数式入口", check=check_api_tools,
         cmd=["examples/py/api_tools.py"]),
    dict(id="32-compact-json", title="JSON 提纯（lean）", check=check_compact_json,
         cmd=["lib/tools/compact_json.py", "examples/output/14-whole.json",
              "--out", "examples/output/32-compact.json"]),
    dict(id="33-compact-gzip", title="JSON 提纯 + gzip（mini）", check=check_compact_gzip,
         cmd=["lib/tools/compact_json.py", "examples/output/14-whole.json",
              "--profile", "mini", "--gzip", "--out", "examples/output/33-compact.json.gz"]),
    dict(id="34-physical", title="物理描述：谐波稀疏 / 频谱很平 / 谱峰密集", check=check_physical_descriptors,
         cmd=["lib/main.py", "examples/audio/noise.wav", "--json"]),
    dict(id="35-auto-refine", title="自动分段：加工半成品草稿", check=check_auto_refine,
         cmd=["lib/tools/auto_sections.py", "examples/audio/demo.wav",
              "--draft", "examples/drafts/04-partial-meta.sections.txt",
              "--out", "examples/output/35-auto-refined.sections.txt",
              "--json", "examples/output/35-auto-refined.json"]),
    dict(id="36-auto-hp", title="高精度自动分段草稿", check=check_auto_hp,
         cmd=["lib/tools/auto_sections_high_precision.py", "examples/audio/demo.wav",
              "--out", "examples/output/36-auto-hp.sections.txt",
              "--json", "examples/output/36-auto-hp.json"]),
    dict(id="37-auto-hp-refine", title="高精度版：加工半成品草稿", check=check_auto_hp_refine,
         cmd=["lib/tools/auto_sections_high_precision.py", "examples/audio/demo.wav",
              "--draft", "examples/drafts/04-partial-meta.sections.txt",
              "--out", "examples/output/37-auto-hp-refined.sections.txt",
              "--json", "examples/output/37-auto-hp-refined.json"]),
]


DEPENDENCIES = {
    "23-tag-audit": ["10-struct"],
    "27-library-from-index": ["17-library"],
    "32-compact-json": ["14-struct-whole"],
    "33-compact-gzip": ["14-struct-whole"],
}


def run_case(case):
    started = time.time()
    command = [PY] + case["cmd"]
    try:
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=600,
        )
    except subprocess.TimeoutExpired:
        return {"id": case["id"], "title": case["title"], "status": "TIMEOUT",
                "seconds": 600.0, "problems": ["超过 600 秒"]}
    elapsed = time.time() - started
    problems = []
    if case.get("expect_fail"):
        if result.returncode == 0:
            problems.append("预期失败，但命令成功了")
    elif result.returncode != 0:
        problems.append("退出码 %d" % result.returncode)
    try:
        case["check"](Context(result), problems)
    except Exception as error:  # noqa: BLE001 - 断言失败要如实记下来
        problems.append("%s: %s" % (type(error).__name__, error))
    log_path = os.path.join(OUTPUT, "%s.log" % case["id"])
    with open(log_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("$ %s\n\n[exit] %d\n\n[stdout]\n%s\n[stderr]\n%s\n" % (
            " ".join(case["cmd"]), result.returncode, result.stdout, result.stderr))
    return {
        "id": case["id"], "title": case["title"],
        "status": "PASS" if not problems else "FAIL",
        "seconds": round(elapsed, 2), "problems": problems,
        "command": " ".join(case["cmd"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="并行运行 examples/ 下的示例")
    parser.add_argument("--keep", action="store_true")
    parser.add_argument("--jobs", type=int,
                        default=max(1, min(4, os.cpu_count() or 1)))
    args = parser.parse_args(argv)
    if not args.keep and os.path.isdir(OUTPUT):
        shutil.rmtree(OUTPUT)
    os.makedirs(OUTPUT, exist_ok=True)

    assets = subprocess.run(
        [PY, "examples/make_assets.py"], cwd=ROOT,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if assets.returncode != 0:
        print("素材生成失败：\n%s" % (assets.stderr or assets.stdout))
        return 1

    if args.jobs <= 1:
        rows = [run_case(case) for case in CASES]
    else:
        by_id = {case["id"]: case for case in CASES}
        pending = dict(by_id)
        results = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
            while pending:
                ready = [case for case in pending.values()
                         if all(dep in results for dep in DEPENDENCIES.get(case["id"], []))]
                if not ready:
                    raise RuntimeError("examples 依赖关系存在环或缺失")
                futures = {pool.submit(run_case, case): case for case in ready}
                for future in concurrent.futures.as_completed(futures):
                    row = future.result()
                    results[row["id"]] = row
                    pending.pop(row["id"])
        rows = [results[case["id"]] for case in CASES]
    failures = sum(1 for row in rows if row["status"] != "PASS")

    width = max([len("示例")] + [len(row["title"]) for row in rows])
    print("\n%-20s %-*s %-6s %7s" % ("编号", width, "示例", "结果", "耗时"))
    print("-" * (22 + width + 16))
    for row in rows:
        print("%-20s %-*s %-6s %6.1fs" % (row["id"], width, row["title"], row["status"],
                                          row["seconds"]))
        for problem in row["problems"]:
            print("    - %s" % problem)

    with open(os.path.join(OUTPUT, "summary.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"cases": rows, "passed": len(rows) - failures, "failed": failures},
                  handle, ensure_ascii=False, indent=2)

    print("\n%d/%d 通过；产物在 %s" % (len(rows) - failures, len(rows),
                                    os.path.relpath(OUTPUT, ROOT)))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
