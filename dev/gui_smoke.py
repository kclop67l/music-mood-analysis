#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gui.py 的冒烟测试：不需要真实显示器（通过 QT_QPA_PLATFORM=offscreen）。

1) 纯拼参函数：每个功能页生成的命令行与 CLI 选项一致；
2) 窗口能构造出来：6 个主标签页与关键控件都在；
3) 通过 QProcess 真跑一次单曲分析与一次结构化分段，检查输出与文件；
4) 本地预览服务能给网页工具提供报告 / 音频 / HTML。

没有 PyQt5 时打印跳过并以 0 退出（run_checks 会把这一层记成 PASS/SKIP）。
"""

import io
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

failures = 0
checks = 0


def ok(label, condition, detail=""):
    global failures, checks
    checks += 1
    if condition:
        return
    failures += 1
    print("[FAIL] %s%s" % (label, ("  " + detail) if detail else ""))


def equal(label, actual, expected):
    ok(label, actual == expected, "期望 %r 实际 %r" % (expected, actual))


try:
    from PyQt5 import QtCore, QtWidgets
except ImportError:
    print("GUI 冒烟跳过：没有安装 PyQt5")
    sys.exit(0)

import gui  # noqa: E402


# ---------------------------------------------------------------- 1. 拼参
equal("analyze 基本",
      gui.build_analyze_args(["a.wav"], output="json"),
      ["lib/main.py", "a.wav", "--json"])
equal("analyze 全选项",
      gui.build_analyze_args(
          ["a.wav", "b.wav"], output="markdown", full=True, start=1.5, end=9.0,
          bpm="96", key="Am", segments=4, raw_format="s16le", raw_rate=8000,
          raw_channels=2, decoder="ffmpeg", no_transcode=True),
      ["lib/main.py", "a.wav", "b.wav", "--markdown", "--full", "--start", "1.5",
       "--end", "9", "--bpm", "96", "--key", "Am", "--segments", "4",
       "--raw-format", "s16le", "--raw-rate", "8000", "--raw-channels", "2",
       "--decoder", "ffmpeg", "--no-transcode"])
equal("analyze 默认不写 --seconds", gui.build_analyze_args(["a.wav"], seconds=60.0),
      ["lib/main.py", "a.wav"])
equal("analyze 非默认秒数", gui.build_analyze_args(["a.wav"], seconds=30.0),
      ["lib/main.py", "a.wav", "--seconds", "30"])
equal("analyze --demo 不带路径", gui.build_analyze_args(["a.wav"], demo=True),
      ["lib/main.py", "--demo"])
equal("analyze --full 抑制 --seconds",
      gui.build_analyze_args(["a.wav"], full=True, seconds=30.0),
      ["lib/main.py", "a.wav", "--full"])
try:
    gui.build_analyze_args(["a.wav"], output="xml")
    ok("analyze 拒绝未知格式", False)
except ValueError:
    ok("analyze 拒绝未知格式", True)

equal("struct 参数",
      gui.build_struct_args("a.wav", "d.txt", "o.json", whole=True, strict=True, bpm="60", key="C"),
      ["lib/main.py", "a.wav", "--struct", "d.txt", "--out", "o.json",
       "--whole", "--strict-sections", "--bpm", "60", "--key", "C"])
equal("similar timbre 默认", gui.build_similar_args(["a.wav", "b.wav"]),
      ["lib/main.py", "a.wav", "b.wav", "--similar"])
equal("similar mood + json", gui.build_similar_args(["a.wav", "b.wav"], by="mood", json_output=True),
      ["lib/main.py", "a.wav", "b.wav", "--similar", "--by", "mood", "--json"])
equal("library 参数",
      gui.build_library_args(["d1", "d2"], out="i.json", csv_path="t.csv", m3u_dir="m",
                             by="mood", threshold=0.9, seconds=30.0, full=False,
                             bpm="96", key="Am"),
      ["lib/tools/library.py", "d1", "d2", "--out", "i.json", "--csv", "t.csv",
       "--m3u", "m", "--by", "mood", "--threshold", "0.900", "--seconds", "30",
       "--bpm", "96", "--key", "Am"])
equal("library --from-index 不传路径", gui.build_library_args(from_index="i.json", by="timbre"),
      ["lib/tools/library.py", "--from-index", "i.json", "--by", "timbre"])
equal("library 默认阈值/秒数不写", gui.build_library_args(["d"]), ["lib/tools/library.py", "d"])
equal("sections_gen 参数",
      gui.build_sections_gen_args(96, 128, "4,4,8", time="3/4", uniform=True,
                                  names="引子,主歌", tail_name="尾声", no_tail=True,
                                  bpm_note="8", embed_bpm=True, key="Am", embed_key=True,
                                  strict=True, out="d.txt"),
      ["lib/tools/sections_gen.py", "--duration", "96", "--bpm", "128", "--bars", "4,4,8",
       "--time", "3/4", "--uniform", "--names", "引子,主歌", "--tail-name", "尾声",
       "--no-tail", "--bpm-note", "8", "--embed-bpm", "--key", "Am", "--embed-key",
       "--strict", "--out", "d.txt"])
equal("auto_sections 参数",
      gui.build_auto_sections_args("a.wav", out="o.txt", json_path="o.json",
                                   min_seconds=12, threshold=1.5, min_confidence=0.2,
                                   window=2.0, hop=0.25),
      ["lib/tools/auto_sections.py", "a.wav", "--min-seconds", "12", "--threshold", "1.5",
       "--min-confidence", "0.200", "--window", "2", "--hop", "0.25",
       "--out", "o.txt", "--json", "o.json"])
equal("auto_sections 补全草稿参数",
      gui.build_auto_sections_args("a.wav", out="-", draft="half.txt"),
      ["lib/tools/auto_sections.py", "a.wav", "--min-seconds", "8", "--threshold", "1",
       "--min-confidence", "0.150", "--window", "1.5", "--hop", "0.5",
       "--draft", "half.txt", "--out", "-"])
equal("auto_sections 高精度参数",
      gui.build_auto_sections_args("a.wav", out="-", draft="half.txt", high_precision=True,
                                   no_repeat_consistency=True, no_boundary_refine=True,
                                   no_key_consistency=True, no_bpm=True, no_key=True),
      ["lib/tools/auto_sections_high_precision.py", "a.wav", "--min-seconds", "8",
       "--threshold", "1", "--min-confidence", "0.150", "--window", "1.5", "--hop", "0.5",
       "--no-repeat-consistency", "--no-boundary-refine", "--no-key-consistency",
       "--no-bpm", "--no-key", "--draft", "half.txt", "--out", "-"])
equal("compact 参数",
      gui.build_compact_args("r.json", out="o.json", profile="mini", use_gzip=True, pretty=True),
      ["lib/tools/compact_json.py", "r.json", "--profile", "mini", "--out", "o.json",
       "--gzip", "--pretty"])
try:
    gui.build_compact_args("r.json", profile="tiny")
    ok("compact 拒绝未知档位", False)
except ValueError:
    ok("compact 拒绝未知档位", True)
equal("tag_audit 参数", gui.build_tag_audit_args("r.json", as_json=True),
      ["lib/tools/dev/tag_audit.py", "r.json", "--json"])
equal("corpus_audit 参数",
      gui.build_corpus_audit_args("d", corpus=["a.csv", "b.csv"], out="o.json", mapping="m.csv",
                                  aliases="al.csv", seconds=30.0, full=False, match=0.7),
      ["lib/tools/dev/corpus_audit.py", "--dir", "d", "--corpus", "a.csv", "b.csv",
       "--out", "o.json", "--mapping", "m.csv", "--aliases", "al.csv",
       "--seconds", "30", "--match", "0.7"])
equal("corpus_audit 默认不写 match", gui.build_corpus_audit_args("d"),
      ["lib/tools/dev/corpus_audit.py", "--dir", "d"])
equal("demo 音频", gui.build_demo_audio_args(), ["lib/tools/dev/make_demo_audio.py"])
ok("预览 URL 带虚路径",
   "/__preview__/report.json" in gui.viewer_url(1234) and
   "audio=/__preview__/audio" in gui.player_url(1234) and
   gui.editor_url(1234).endswith("/lib/tools/sections_editor.html"))

ok("版本号已接入", isinstance(gui.APP_VERSION, str) and gui.APP_VERSION != "unknown")
ok("帮助主题可读", "0.62" in gui._help_tip("valence"))

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
window = gui.MainWindow()
window.show()
app.processEvents()

# ---------------------------------------------------------------- 2. 窗口结构
top_titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
equal("顶层 2 个标签页（流水线 + 工具箱）", len(top_titles), 2)
ok("第一个标签页是流水线", "流水线" in top_titles[0], str(top_titles))
ok("第二个标签页是工具箱", "工具箱" in top_titles[1], str(top_titles))
tool_titles = [window.tool_tabs.tabText(i) for i in range(window.tool_tabs.count())]
equal("工具箱里保留 6 个功能页", len(tool_titles), 6)
for needle in ("单曲", "结构化分段", "相似度", "分段草稿", "提纯", "网页工具"):
    ok("工具箱包含「%s」" % needle, any(needle in title for title in tool_titles), str(tool_titles))
equal("流水线 5 步", window.pipe_stack.count(), 5)
equal("流水线步骤按钮 5 个", len(window.pipe_step_buttons), 5)
ok("初始停在步骤 1", window.pipe_stack.currentIndex() == 0)
for name in ("pipe_audio", "pipe_draft", "pipe_out", "pipe_pane", "pipe_result_pane",
             "pipe_compact_out", "pipe_compact_pane", "pipe_step_label", "pipe_next",
             "pipe_back"):
    ok("流水线控件存在：%s" % name, hasattr(window, name), "")
for name in ("analyze_paths", "analyze_pane", "struct_draft", "struct_audio", "struct_out",
             "sim_paths", "sim_pane", "lib_paths", "lib_pane", "gen_bars", "gen_pane",
             "auto_audio", "auto_draft", "auto_version", "auto_no_repeat", "auto_pane",
             "pipe_auto_version", "help_btn", "compact_path", "compact_pane", "tag_path",
             "audit_dir", "audit_pane", "web_report", "web_audio"):
    ok("控件存在：%s" % name, hasattr(window, name), "")
ok("窗口标题带版本", gui.APP_VERSION in window.windowTitle(), window.windowTitle())
ok("分段草稿元数据复选框存在且默认勾选",
   all(hasattr(window, name) for name in
       ("pipe_auto_bpm", "pipe_auto_key", "auto_supp_bpm", "auto_supp_key"))
   and all(getattr(window, name).isChecked() for name in
           ("pipe_auto_bpm", "pipe_auto_key", "auto_supp_bpm", "auto_supp_key")))


def run_and_wait(starter, timeout=180):
    state = {"finished": None}
    loop = QtCore.QEventLoop()
    timer = QtCore.QTimer()
    timer.setSingleShot(True)

    def on_finished(code, label):
        state["finished"] = (code, label)
        loop.quit()

    def on_timeout():
        loop.quit()

    window.runner.finished.connect(on_finished)
    timer.timeout.connect(on_timeout)
    timer.start(int(timeout * 1000))
    starter()
    loop.exec_()
    timer.stop()
    window.runner.finished.disconnect(on_finished)
    return state["finished"]


# ---------------------------------------------------------------- 3. 真跑一次分析
sample_audio = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")
window.analyze_paths.set_paths([sample_audio])
window.analyze_seconds.setValue(4.0)
result = run_and_wait(window._run_analyze, timeout=120)
ok("单曲分析完成", result is not None and result[0] == 0, str(result))
text = window.analyze_pane.toPlainText()
ok("报告有标题", "音乐情绪分析" in text, text[:120])
ok("报告有效价 / 主导情绪", ("效价" in text and "主导情绪" in text), text[:200])
ok("终止标记", "退出码 0" in text, text[-80:])

# ---------------------------------------------------------------- 4. 真跑一次结构化分段
draft_text = "引子=0-12\n主歌=12-32\n尾声=32-48\n"
demo_audio = os.path.join(ROOT, "examples", "audio", "demo.wav")
out_dir = tempfile.mkdtemp(prefix="mood-gui-smoke-")
out_json = os.path.join(out_dir, "demo.sections.json")
window.struct_audio.setText(demo_audio)
window.struct_draft.setPlainText(draft_text)
window.struct_out.setText(out_json)
result = run_and_wait(window._run_struct, timeout=150)
ok("结构化分段完成", result is not None and result[0] == 0, str(result))
ok("分段 JSON 已写出", os.path.isfile(out_json), out_json)
ok("分段输出被记入网页工具", window.last_report == os.path.abspath(out_json),
   "%r != %r" % (window.last_report, os.path.abspath(out_json)))
if os.path.isfile(out_json):
    with io.open(out_json, encoding="utf-8") as handle:
        document = json.load(handle)
    ok("分段 JSON 有 3 段", document.get("section_count") == 3, str(document.get("section_count")))
    ok("分段标题顺序", [entry["title"] for entry in document["analysis"].values()][:1] == ["引子"])
ok("结构化输出含完成提示", "退出码 0" in window.struct_pane.toPlainText(),
   window.struct_pane.toPlainText()[-120:])

# ---------------------------------------------------------------- 5. 本地预览服务
server = gui.PreviewServer(ROOT)
server.report_path = out_json
server.audio_path = demo_audio
try:
    base = "http://127.0.0.1:%d" % server.port
    with urllib.request.urlopen(base + "/__preview__/report.json", timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    ok("预览报告路由可用", payload.get("section_count") == 3, str(payload.get("section_count")))
    with urllib.request.urlopen(base + "/__preview__/audio", timeout=10) as response:
        audio_bytes = response.read()
    ok("预览音频路由可用", len(audio_bytes) == os.path.getsize(demo_audio), str(len(audio_bytes)))
    with urllib.request.urlopen(base + "/lib/tools/player.html", timeout=10) as response:
        player_html = response.read().decode("utf-8")
    ok("预览静态页面可用（player.html）", "跟播播放器" in player_html)
    with urllib.request.urlopen(base + "/lib/tools/viewer.html", timeout=10) as response:
        viewer_html = response.read().decode("utf-8")
    ok("预览静态页面可用（viewer.html）", "报告查看器" in viewer_html)
    ok("播放器支持 URL 参数", "params.get('audio')" in player_html and "params.get('report')" in player_html)
finally:
    server.close()

# ---------------------------------------------------------------- 6. 流水线
pipeline_out = os.path.join(out_dir, "pipeline.sections.json")
default_after_audio = os.path.join(ROOT, "examples", "audio", "demo.sections.json")
window._pipe_load_sample()
equal("示例填入后停在步骤 2", window.pipe_step, 1)
equal("示例音频填入", window.pipe_audio.text(), demo_audio)
ok("示例草稿填入", "前奏=0:00-0:12" in window.pipe_draft.toPlainText(), window.pipe_draft.toPlainText()[:80])
equal("流水线默认不指定输出文件", window.pipe_out.text(), "")
window._pipe_goto(2)
equal("步骤 3 的主按钮是「开始分析」", window.pipe_next.text(), "开始分析 ▶")
result = run_and_wait(window._pipe_next, timeout=150)
ok("流水线分段分析完成", result is not None and result[0] == 0, str(result))
equal("分析后自动进入步骤 4", window.pipe_step, 3)
equal("未指定输出路径时不产生报告文件", window.pipe_result, "")
ok("报告留在内存里", bool(window.pipe_report_text), str(len(window.pipe_report_text)))
if window.pipe_report_text:
    report_doc = json.loads(window.pipe_report_text)
    equal("内存报告有 3 段", report_doc.get("section_count"), 3)
ok("没有在音频旁偷偷写文件", not os.path.exists(default_after_audio), default_after_audio)
ok("流水线结果文本非空", bool(window.pipe_result_pane.toPlainText().strip()))
pane_doc = json.loads(window.pipe_result_pane.toPlainText())
equal("步骤 4 直接展示完整 JSON", pane_doc.get("section_count"), 3)
ok("步骤 4 展示的 JSON 与内存报告一致",
   window.pipe_result_pane.toPlainText().strip() == window.pipe_report_text.strip())
ok("流水线忙状态已解锁", window.pipe_busy is False)
window._pipe_next()
equal("内存结果也能从步骤 4 进入步骤 5", window.pipe_step, 4)
window._pipe_goto(3)

# 内存报告也可直接由预览服务提供给查看器 / 播放器（不落盘）
preview = gui.PreviewServer(ROOT)
preview.report_bytes = window.pipe_report_text.encode("utf-8")
preview.audio_path = demo_audio
try:
    with urllib.request.urlopen(
            "http://127.0.0.1:%d/__preview__/report.json" % preview.port, timeout=10) as response:
        served = json.loads(response.read().decode("utf-8"))
    equal("内存报告预览路由", served.get("section_count"), 3)
    with urllib.request.urlopen(
            "http://127.0.0.1:%d/__preview__/audio" % preview.port, timeout=10) as response:
        served_audio = response.read()
    ok("预览音频路由", len(served_audio) == os.path.getsize(demo_audio))
finally:
    preview.close()

# 直接从内存提纯（stdin → 文件），不需要先导出报告
compact_out = os.path.join(out_dir, "pipeline.compact.json")
window._pipe_goto(4)
window.pipe_compact_out.setText(compact_out)
window.pipe_compact_profile.setCurrentIndex(2)  # mini
result = run_and_wait(window._pipe_run_compact, timeout=90)
ok("流水线提纯完成", result is not None and result[0] == 0, str(result))
ok("提纯文件存在", os.path.isfile(compact_out), compact_out)
ok("提纯结果被记住", window.pipe_compact_result == compact_out, window.pipe_compact_result)
equal("提纯没有先导出中间报告", window.pipe_exported, "")
ok("提纯没有在音频旁写报告", not os.path.exists(default_after_audio), default_after_audio)

# 第 5 步主动导出报告
window.pipe_export_path.setText(pipeline_out)
window._pipe_export_clicked()
ok("导出报告文件存在", os.path.isfile(pipeline_out), pipeline_out)
ok("导出被记住", window.pipe_exported == pipeline_out, window.pipe_exported)
if os.path.isfile(pipeline_out):
    with io.open(pipeline_out, encoding="utf-8") as handle:
        exported_doc = json.load(handle)
    equal("导出的报告是 3 段", exported_doc.get("section_count"), 3)
window._pipe_reset()
equal("重新开始回到步骤 1", window.pipe_step, 0)
equal("重新开始清空音频", window.pipe_audio.text(), "")
equal("重新开始清空结果", window.pipe_result, "")

# 单曲模式（跳过草稿）：报告也先留在内存，主动导出才落盘
single_src = os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")
single_audio = os.path.join(out_dir, "single.wav")
shutil.copyfile(single_src, single_audio)
single_default = os.path.join(out_dir, "single.report.json")
single_out = os.path.join(out_dir, "pipeline.single.json")
window.pipe_audio.setText(single_audio)
window.pipe_no_sections.setChecked(True)
window._pipe_goto(2)
result = run_and_wait(window._pipe_next, timeout=120)
ok("流水线单曲分析完成", result is not None and result[0] == 0, str(result))
equal("单曲分析后进入步骤 4", window.pipe_step, 3)
equal("单曲报告默认留在内存", window.pipe_result, "")
ok("单曲报告在内存里", bool(window.pipe_report_text))
if window.pipe_report_text:
    single_doc = json.loads(window.pipe_report_text)
    ok("单曲 JSON 可解析且含主导情绪", "dominant" in single_doc and "valence" in single_doc)
    single_pane = json.loads(window.pipe_result_pane.toPlainText())
    ok("单曲模式步骤 4 也直接展示 JSON", "dominant" in single_pane and "valence" in single_pane)
ok("单曲模式没有默认写文件", not os.path.exists(single_default), single_default)
ok("单曲模式隐藏分段选项", window.pipe_struct_row.isHidden() and not window.pipe_single_row.isHidden())
window.pipe_export_path.setText(single_out)
window._pipe_export_clicked()
ok("单曲导出文件存在", os.path.isfile(single_out), single_out)
window._pipe_reset()

# 按乐段生成草稿（sections_gen）→ stdout 留在内存，自动回填草稿框
demo_txt = os.path.join(ROOT, "examples", "audio", "demo.sections.txt")
window.pipe_audio.setText(demo_audio)
window.pipe_gen_mode.setCurrentIndex(1)
window.pipe_gen_duration.setValue(48.0)
window.pipe_gen_bpm.setValue(120.0)
window.pipe_gen_time.setCurrentText("4/4")
window.pipe_gen_bars.setText("4,4,8")
window.pipe_draft.clear()
result = run_and_wait(window._pipe_generate_draft, timeout=120)
ok("流水线 sections_gen 完成", result is not None and result[0] == 0, str(result))
ok("生成的草稿自动填入草稿框（不写临时文件）", "=" in window.pipe_draft.toPlainText(),
   window.pipe_draft.toPlainText()[:80])
ok("sections_gen 没有写文件", not os.path.exists(demo_txt), demo_txt)

# 自动分段（auto_sections --out -）→ stdout 留在内存，回填草稿框
window.pipe_gen_mode.setCurrentIndex(0)
window.pipe_draft.clear()
result = run_and_wait(window._pipe_generate_draft, timeout=180)
ok("流水线 auto_sections 完成", result is not None and result[0] == 0, str(result))
ok("自动分段草稿自动填入草稿框", "=" in window.pipe_draft.toPlainText(),
   window.pipe_draft.toPlainText()[:80])
ok("auto_sections 没有写默认文件", not os.path.exists(demo_txt), demo_txt)

# 补全已有草稿（auto_sections --draft -）→ 草稿经 stdin 传入，补全结果从 stdout 回填草稿框
window.pipe_gen_mode.setCurrentIndex(2)
window.pipe_draft.setPlainText(
    "引子=0:00-0:12, bpm=60\n主歌=0:12-0:32, key=C\n尾声=0:32-0:48\n")
result = run_and_wait(window._pipe_generate_draft, timeout=180)
ok("流水线补全草稿完成", result is not None and result[0] == 0, str(result))
refined = window.pipe_draft.toPlainText()
ok("补全后保留标签 / 区间 / 已有 bpm 与 key",
   "引子=0:00-0:12, bpm=60" in refined and "主歌=0:12-0:32, key=C" in refined,
   refined[:200])
ok("补全后缺失字段已写入", refined.count("bpm=") >= 3 and refined.count("key=") >= 3,
   refined[:200])

# 高精度版：自动生成 + 补全已有草稿都走 auto_sections_high_precision.py
window.pipe_auto_version.setCurrentIndex(1)
window.pipe_gen_mode.setCurrentIndex(0)
window.pipe_draft.clear()
result = run_and_wait(window._pipe_generate_draft, timeout=180)
ok("流水线高精度自动分段完成", result is not None and result[0] == 0, str(result))
ok("高精度版草稿自动填入草稿框",
   "lib/tools/auto_sections_high_precision.py" in window.pipe_draft.toPlainText(),
   window.pipe_draft.toPlainText()[:120])
window.pipe_gen_mode.setCurrentIndex(2)
window.pipe_draft.setPlainText("引子=0:00-0:12, bpm=60\n尾声=0:12-0:48\n")
result = run_and_wait(window._pipe_generate_draft, timeout=180)
ok("流水线高精度补全草稿完成", result is not None and result[0] == 0, str(result))
hp_refined = window.pipe_draft.toPlainText()
ok("高精度版补全保留标签/已有 bpm 并补齐缺失字段",
   "引子=0:00-0:12, bpm=60" in hp_refined and "key=" in hp_refined
   and "lib/tools/auto_sections_high_precision.py" in hp_refined, hp_refined[:200])
ok("高精度版没有写默认文件", not os.path.exists(demo_txt), demo_txt)
window.pipe_auto_version.setCurrentIndex(0)
window.pipe_auto_bpm.setChecked(False)
window.pipe_auto_key.setChecked(False)
window.pipe_gen_mode.setCurrentIndex(0)
window.pipe_draft.clear()
result = run_and_wait(window._pipe_generate_draft, timeout=180)
meta_off = window.pipe_draft.toPlainText()
ok("取消元数据复选框后草稿不含 bpm/key",
   result is not None and result[0] == 0 and "bpm=" not in meta_off and "key=" not in meta_off,
   meta_off[:200])
window.pipe_auto_bpm.setChecked(True)
window.pipe_auto_key.setChecked(True)
window._pipe_reset()

window.close()
app.processEvents()
shutil.rmtree(out_dir, ignore_errors=True)
if failures:
    print("\nGUI 冒烟失败：%d 项不通过（共 %d 项）" % (failures, checks))
    sys.exit(1)
print("GUI 冒烟全部通过：%d 项" % checks)
