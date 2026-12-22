#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""桌面 GUI（PyQt5）。"""

import functools
import http.server
import json
import os
import shlex
import subprocess
import sys
import threading
import urllib.parse

ROOT = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

try:
    from mood import help as help_mod
    from mood.version import __version__ as APP_VERSION
except Exception:  # pragma: no cover - 仅在源码不完整时发生
    help_mod = None
    APP_VERSION = "unknown"

try:
    from PyQt5 import QtCore, QtGui, QtWidgets
except ImportError:  # pragma: no cover - 取决于是否安装 PyQt5
    QtCore = QtGui = QtWidgets = None

try:
    from instruments import INSTRUMENT_LABELS, OPENMIC_CLASSES
except Exception:  # pragma: no cover - 仅当源码不完整时发生
    OPENMIC_CLASSES = (
        "accordion", "banjo", "bass", "cello", "clarinet", "cymbals", "drums",
        "flute", "guitar", "mallet_percussion", "mandolin", "organ", "piano",
        "saxophone", "synthesizer", "trombone", "trumpet", "ukulele", "violin",
        "voice",
    )
    INSTRUMENT_LABELS = {name: name for name in OPENMIC_CLASSES}

AUDIO_FILTER = ("音频 (*.mp3 *.wav *.flac *.m4a *.aac *.ogg *.oga *.opus *.webm "
                "*.pcm *.raw *.aif *.aiff *.au);;所有文件 (*)")
JSON_FILTER = "JSON (*.json *.json.gz);;所有文件 (*)"
TEXT_FILTER = "文本 (*.txt);;所有文件 (*)"


# ====================================================================== 纯逻辑
# 以下函数只拼命令行，不依赖 Qt：冒烟测试可以单独验证它们。

def _help_tip(topic):
    if help_mod is None:
        return ""
    try:
        return help_mod.text(topic)
    except KeyError:
        return ""


def _text(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _num(value):
    return ("%g" % float(value))


def build_analyze_args(paths, output="text", demo=False, full=False, seconds=None,
                       start=None, end=None, bpm=None, key=None, segments=None,
                       raw_format=None, raw_rate=44100, raw_channels=1,
                       decoder=None, no_transcode=False, instruments=False,
                       instrument_top_k=5, instrument_min_confidence=0.5,
                       instrument_aggregate="mean", instrument_window_details=False,
                       instrument_whitelist="", instrument_blacklist="",
                       instrument_policy=None, instrument_min_window_support=0.5):
    args = ["lib/main.py"]
    if demo:
        args.append("--demo")
    else:
        args.extend(str(path) for path in paths or [])
    if output == "json":
        args.append("--json")
    elif output == "markdown":
        args.append("--markdown")
    elif output != "text":
        raise ValueError("未知输出格式：%s" % output)
    if full:
        args.append("--full")
    elif seconds is not None and float(seconds) != 60.0:
        args.extend(["--seconds", _num(seconds)])
    if start is not None:
        args.extend(["--start", _num(start)])
    if end is not None:
        args.extend(["--end", _num(end)])
    bpm = _text(bpm)
    if bpm:
        args.extend(["--bpm", bpm])
    key = _text(key)
    if key:
        args.extend(["--key", key])
    if segments:
        args.extend(["--segments", str(int(segments))])
    if raw_format:
        args.extend(["--raw-format", raw_format,
                     "--raw-rate", str(int(raw_rate)),
                     "--raw-channels", str(int(raw_channels))])
    decoder = _text(decoder)
    if decoder:
        args.extend(["--decoder", decoder])
    if no_transcode:
        args.append("--no-transcode")
    if instruments:
        args.append("--instruments")
        if int(instrument_top_k) != 5:
            args.extend(["--instrument-top-k", str(int(instrument_top_k))])
        if abs(float(instrument_min_confidence) - 0.5) > 1e-9:
            args.extend(["--instrument-min-confidence", _num(instrument_min_confidence)])
        if abs(float(instrument_min_window_support) - 0.5) > 1e-9:
            args.extend(["--instrument-min-window-support",
                         _num(instrument_min_window_support)])
        if instrument_aggregate != "mean":
            args.extend(["--instrument-aggregate", str(instrument_aggregate)])
        if instrument_window_details:
            args.append("--instrument-window-details")
        whitelist = _text(instrument_whitelist)
        blacklist = _text(instrument_blacklist)
        if whitelist:
            args.extend(["--instrument-whitelist", whitelist])
        if blacklist:
            args.extend(["--instrument-blacklist", blacklist])
        policy = _text(instrument_policy)
        if policy:
            args.extend(["--instrument-policy", policy])
    return args


def build_struct_args(audio, draft_path, out_path=None, whole=False, strict=False,
                      bpm=None, key=None, raw_format=None, raw_rate=44100,
                      raw_channels=1, decoder=None, no_transcode=False,
                      instruments=False, instrument_top_k=5,
                      instrument_min_confidence=0.5, instrument_aggregate="mean",
                      instrument_window_details=False, instrument_whitelist="",
                      instrument_blacklist="", instrument_policy=None,
                      instrument_min_window_support=0.5):
    args = ["lib/main.py", audio, "--struct", draft_path]
    if out_path:
        args.extend(["--out", out_path])
    if whole:
        args.append("--whole")
    if strict:
        args.append("--strict-sections")
    bpm = _text(bpm)
    if bpm:
        args.extend(["--bpm", bpm])
    key = _text(key)
    if key:
        args.extend(["--key", key])
    if raw_format:
        args.extend(["--raw-format", raw_format,
                     "--raw-rate", str(int(raw_rate)),
                     "--raw-channels", str(int(raw_channels))])
    decoder = _text(decoder)
    if decoder:
        args.extend(["--decoder", decoder])
    if no_transcode:
        args.append("--no-transcode")
    if instruments:
        args.append("--instruments")
        if int(instrument_top_k) != 5:
            args.extend(["--instrument-top-k", str(int(instrument_top_k))])
        if abs(float(instrument_min_confidence) - 0.5) > 1e-9:
            args.extend(["--instrument-min-confidence", _num(instrument_min_confidence)])
        if abs(float(instrument_min_window_support) - 0.5) > 1e-9:
            args.extend(["--instrument-min-window-support",
                         _num(instrument_min_window_support)])
        if instrument_aggregate != "mean":
            args.extend(["--instrument-aggregate", str(instrument_aggregate)])
        if instrument_window_details:
            args.append("--instrument-window-details")
        whitelist = _text(instrument_whitelist)
        blacklist = _text(instrument_blacklist)
        if whitelist:
            args.extend(["--instrument-whitelist", whitelist])
        if blacklist:
            args.extend(["--instrument-blacklist", blacklist])
        policy = _text(instrument_policy)
        if policy:
            args.extend(["--instrument-policy", policy])
    return args


def build_similar_args(paths, by="timbre", json_output=False):
    args = ["lib/main.py"] + [str(path) for path in paths or []] + ["--similar"]
    if by == "mood":
        args.extend(["--by", "mood"])
    elif by not in ("timbre", None):
        raise ValueError("未知向量：%s" % by)
    if json_output:
        args.append("--json")
    return args


def build_library_args(paths=None, from_index=None, out=None, csv_path=None, m3u_dir=None,
                       by=None, threshold=None, seconds=None, full=False,
                       bpm=None, key=None):
    args = ["lib/tools/library.py"]
    if from_index:
        args.extend(["--from-index", from_index])
    args.extend(str(path) for path in paths or [])
    if out:
        args.extend(["--out", out])
    if csv_path:
        args.extend(["--csv", csv_path])
    if m3u_dir:
        args.extend(["--m3u", m3u_dir])
    if by in ("timbre", "mood"):
        args.extend(["--by", by])
    elif by not in (None, ""):
        raise ValueError("未知向量：%s" % by)
    if threshold is not None and float(threshold) > 0:
        args.extend(["--threshold", "%.3f" % float(threshold)])
    if full:
        args.append("--full")
    elif seconds is not None and float(seconds) != 60.0:
        args.extend(["--seconds", _num(seconds)])
    bpm = _text(bpm)
    if bpm:
        args.extend(["--bpm", bpm])
    key = _text(key)
    if key:
        args.extend(["--key", key])
    return args


def build_sections_gen_args(duration, bpm, bars, time="4/4", uniform=False, names=None,
                            tail_name=None, no_tail=False, bpm_note=None,
                            embed_bpm=False, key=None, embed_key=False, strict=False,
                            out=None):
    args = ["lib/tools/sections_gen.py",
            "--duration", _num(duration), "--bpm", _num(bpm), "--bars", str(bars)]
    time = _text(time)
    if time:
        args.extend(["--time", time])
    if uniform:
        args.append("--uniform")
    names = _text(names)
    if names:
        args.extend(["--names", names])
    tail_name = _text(tail_name)
    if tail_name:
        args.extend(["--tail-name", tail_name])
    if no_tail:
        args.append("--no-tail")
    bpm_note = _text(bpm_note)
    if bpm_note:
        args.extend(["--bpm-note", bpm_note])
    if embed_bpm:
        args.append("--embed-bpm")
    key = _text(key)
    if key:
        args.extend(["--key", key])
    if embed_key:
        args.append("--embed-key")
    if strict:
        args.append("--strict")
    if out:
        args.extend(["--out", out])
    return args


AUTO_SECTIONS_TOOLS = (
    "lib/tools/auto_sections.py",
    "lib/tools/auto_sections_high_precision.py",
)


def build_auto_sections_args(path, out=None, json_path=None, min_seconds=8.0,
                             threshold=1.0, min_confidence=0.15, window=1.5, hop=0.5,
                             draft=None, high_precision=False,
                             no_repeat_consistency=False, no_boundary_refine=False,
                             no_key_consistency=False, no_bpm=False, no_key=False):
    args = [AUTO_SECTIONS_TOOLS[1] if high_precision else AUTO_SECTIONS_TOOLS[0], path,
            "--min-seconds", _num(min_seconds),
            "--threshold", _num(threshold),
            "--min-confidence", "%.3f" % float(min_confidence),
            "--window", _num(window),
            "--hop", _num(hop)]
    if high_precision:
        if no_repeat_consistency:
            args.append("--no-repeat-consistency")
        if no_boundary_refine:
            args.append("--no-boundary-refine")
        if no_key_consistency:
            args.append("--no-key-consistency")
    if no_bpm:
        args.append("--no-bpm")
    if no_key:
        args.append("--no-key")
    draft = _text(draft)
    if draft:
        args.extend(["--draft", draft])
    if out:
        args.extend(["--out", out])
    if json_path:
        args.extend(["--json", json_path])
    return args


def build_compact_args(path, out=None, profile="lean", use_gzip=False, pretty=False):
    if profile not in ("full", "lean", "mini"):
        raise ValueError("未知档位：%s" % profile)
    args = ["lib/tools/compact_json.py", path, "--profile", profile]
    if out:
        args.extend(["--out", out])
    if use_gzip:
        args.append("--gzip")
    if pretty:
        args.append("--pretty")
    return args


def build_tag_audit_args(path, as_json=False):
    args = ["lib/tools/dev/tag_audit.py", path]
    if as_json:
        args.append("--json")
    return args


def build_corpus_audit_args(directory, corpus=None, out=None, mapping=None, aliases=None,
                            seconds=60.0, full=False, match=0.55):
    args = ["lib/tools/dev/corpus_audit.py", "--dir", directory]
    corpus = [str(item) for item in (corpus or []) if str(item).strip()]
    if corpus:
        args.append("--corpus")
        args.extend(corpus)
    if out:
        args.extend(["--out", out])
    if mapping:
        args.extend(["--mapping", mapping])
    aliases = _text(aliases)
    if aliases:
        args.extend(["--aliases", aliases])
    if full:
        args.append("--full")
    elif seconds is not None and float(seconds) != 60.0:
        args.extend(["--seconds", _num(seconds)])
    if match is not None and abs(float(match) - 0.55) > 1e-9:
        args.extend(["--match", "%g" % float(match)])
    return args


def build_demo_audio_args():
    return ["lib/tools/dev/make_demo_audio.py"]


def viewer_url(port):
    return "http://127.0.0.1:%d/lib/tools/viewer.html?src=/__preview__/report.json" % int(port)


def player_url(port):
    return ("http://127.0.0.1:%d/lib/tools/player.html"
            "?audio=/__preview__/audio&report=/__preview__/report.json" % int(port))


def editor_url(port):
    return "http://127.0.0.1:%d/lib/tools/sections_editor.html" % int(port)


# ====================================================================== 本地预览服务
class _PreviewHandler(http.server.SimpleHTTPRequestHandler):
    """给网页工具用的只读预览：项目静态文件 + 当前报告 / 音频两个虚路径。"""

    def do_GET(self):
        preview = getattr(self.server, "preview", None)
        path = urllib.parse.urlsplit(self.path).path
        if preview is not None and path == "/__preview__/report.json":
            if preview.report_bytes is not None:
                self._send_bytes(preview.report_bytes, "application/json; charset=utf-8")
                return
            if preview.report_path:
                self._send_file(preview.report_path, "application/json; charset=utf-8")
                return
        if preview is not None and path == "/__preview__/audio" and preview.audio_path:
            self._send_file(preview.audio_path, "application/octet-stream")
            return
        super().do_GET()

    def _send_file(self, path, content_type):
        try:
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError:
            self.send_error(404)
            return
        self._send_bytes(data, content_type)

    def _send_bytes(self, data, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        # 不把本地预览的访问日志打到 GUI 控制台
        pass


class PreviewServer(object):
    """127.0.0.1 上的临时静态服务，给 viewer.html / player.html 自动带数据。"""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.report_path = None
        self.report_bytes = None
        self.audio_path = None
        handler = functools.partial(_PreviewHandler, directory=self.root)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.httpd.preview = self
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        try:
            self.httpd.shutdown()
        finally:
            self.httpd.server_close()


# ====================================================================== Qt 前端
if QtWidgets is not None:

    class _InstrumentListCombo(QtWidgets.QComboBox):
        """可编辑的乐器下拉框；选择项目时追加到逗号分隔名单。"""

        def __init__(self, placeholder=""):
            super().__init__()
            self._before_popup = ""
            self._display_to_name = {}
            for name in OPENMIC_CLASSES:
                display = "%s（%s）" % (INSTRUMENT_LABELS.get(name, name), name)
                self.addItem(display)
                self._display_to_name[display] = name
            self.setEditable(True)
            self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
            self.setCurrentIndex(-1)
            self.setEditText("")
            self.lineEdit().setPlaceholderText(placeholder)
            self.lineEdit().setClearButtonEnabled(True)
            self.setToolTip("可下拉选择（带中文对照），也可输入英文类别名；重复选择不会重复添加")
            self.activated[str].connect(self._append_choice)

        def showPopup(self):
            self._before_popup = self.currentText()
            super().showPopup()

        def _canonical(self, value):
            value = str(value).strip()
            if value in OPENMIC_CLASSES:
                return value
            if value in self._display_to_name:
                return self._display_to_name[value]
            for name in OPENMIC_CLASSES:
                chinese = INSTRUMENT_LABELS.get(name, name)
                if value in (chinese, "%s（%s）" % (chinese, name),
                             "%s(%s)" % (chinese, name)):
                    return name
            return value

        def _append_choice(self, text):
            choice = self._canonical(text)
            current = self.currentText()
            current_parts = [part.strip() for part in current.replace("|", ",").split(",")
                             if part.strip()]
            selected_display = "%s（%s）" % (INSTRUMENT_LABELS.get(choice, choice), choice)
            if current in (text, selected_display, choice) or not current_parts:
                base = self._before_popup
            else:
                base = current
            parts = [self._canonical(part.strip()) for part in base.replace("|", ",").split(",")
                     if part.strip()]
            if choice and choice not in parts:
                parts.append(choice)
            self.setEditText(",".join(parts))

        def text(self):
            raw = self.currentText()
            parts = [self._canonical(part.strip()) for part in raw.replace("|", ",").split(",")
                     if part.strip()]
            return ",".join(parts)

        def setText(self, value):
            self.setEditText(value or "")

    def _instrument_list_combo(placeholder=""):
        return _InstrumentListCombo(placeholder)

    def _spin(value, low, high, decimals=0, step=1.0, suffix="", special=None):
        box = QtWidgets.QDoubleSpinBox()
        box.setDecimals(decimals)
        box.setRange(low, high)
        box.setSingleStep(step)
        box.setValue(value)
        if suffix:
            box.setSuffix(suffix)
        if special:
            box.setSpecialValueText(special)
        return box

    def _combo(items, editable=False):
        box = QtWidgets.QComboBox()
        box.addItems(items)
        box.setEditable(editable)
        return box

    def _check(text, checked=False):
        box = QtWidgets.QCheckBox(text)
        box.setChecked(checked)
        return box

    def _line(placeholder=""):
        edit = QtWidgets.QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.setClearButtonEnabled(True)
        return edit

    def _pane():
        edit = QtWidgets.QPlainTextEdit()
        edit.setReadOnly(True)
        edit.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
        edit.setMinimumHeight(150)
        edit.setPlaceholderText("运行结果会显示在这里（与命令行输出一致）。")
        return edit

    def _scroll(widget):
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setWidget(widget)
        return area

    class PathListEditor(QtWidgets.QWidget):
        """音频路径列表：文件 / 目录都可以加；目录由 CLI 展开。"""

        def __init__(self, parent=None):
            super().__init__(parent)
            self.list = QtWidgets.QListWidget()
            self.list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
            self.list.setMinimumHeight(64)
            self.list.setMaximumHeight(110)
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(0, 0, 0, 0)
            for text, handler in (("添加文件…", self._pick_files),
                                  ("添加目录…", self._pick_dir),
                                  ("移除选中", self._remove),
                                  ("清空", self.clear)):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(handler)
                row.addWidget(button)
            row.addStretch(1)
            layout = QtWidgets.QVBoxLayout(self)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            layout.addWidget(self.list)
            layout.addLayout(row)

        def _pick_files(self):
            paths, _ = QtWidgets.QFileDialog.getOpenFileNames(self, "选择音频文件", ROOT, AUDIO_FILTER)
            for path in paths:
                self.add_path(path)

        def _pick_dir(self):
            path = QtWidgets.QFileDialog.getExistingDirectory(self, "选择音频目录", ROOT)
            if path:
                self.add_path(path)

        def _remove(self):
            for item in self.list.selectedItems():
                self.list.takeItem(self.list.row(item))

        def clear(self):
            self.list.clear()

        def add_path(self, path):
            normalized = os.path.normpath(str(path))
            existing = [self.list.item(i).text() for i in range(self.list.count())]
            if normalized not in existing:
                self.list.addItem(normalized)

        def paths(self):
            return [self.list.item(i).text() for i in range(self.list.count())]

        def set_paths(self, paths):
            self.clear()
            for path in paths or []:
                self.add_path(path)

    class ProcessRunner(QtCore.QObject):
        """后台线程运行子进程，分别读取 stdout 与 stderr。"""

        output = QtCore.pyqtSignal(str)
        finished = QtCore.pyqtSignal(int, str)
        started = QtCore.pyqtSignal(str)

        def __init__(self, parent=None):
            super().__init__(parent)
            self._thread = None
            self._proc = None
            self._label = ""
            self._stdout_parts = []
            self._stdin_text = None

        def busy(self):
            return self._thread is not None and self._thread.is_alive()

        def stdout(self):
            return "".join(self._stdout_parts)

        def run(self, argv, label="", stdin_text=None):
            if self.busy():
                return False
            self._label = label
            self._stdin_text = stdin_text
            self._stdout_parts = []
            self._thread = threading.Thread(target=self._worker, args=(list(argv),), daemon=True)
            self._thread.start()
            return True

        def terminate(self):
            proc = self._proc
            if proc is not None:
                try:
                    proc.terminate()
                except Exception:
                    pass

        def _worker(self, argv):
            self.started.emit(self._label)
            env = os.environ.copy()
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            code = -1
            err_thread = None
            try:
                cmd = [sys.executable, "-B"] + [str(item) for item in argv]
                use_stdin = self._stdin_text is not None
                self._proc = subprocess.Popen(
                    cmd, cwd=ROOT,
                    stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    env=env, text=True, encoding="utf-8", errors="replace", bufsize=1)

                def pump_stderr(stream):
                    try:
                        for line in iter(stream.readline, ""):
                            if line:
                                self.output.emit(line)
                    finally:
                        stream.close()

                err_thread = threading.Thread(target=pump_stderr, args=(self._proc.stderr,), daemon=True)
                err_thread.start()
                if use_stdin:
                    try:
                        self._proc.stdin.write(self._stdin_text)
                        self._proc.stdin.close()
                    except Exception:
                        pass
                for line in iter(self._proc.stdout.readline, ""):
                    if line:
                        self._stdout_parts.append(line)
                        self.output.emit(line)
                self._proc.stdout.close()
                code = self._proc.wait()
                err_thread.join(timeout=2.0)
            except Exception as exc:
                self.output.emit("启动失败：%s\n" % exc)
                code = -1
            finally:
                self._proc = None
                self._stdin_text = None
            self.finished.emit(int(code), self._label)

    class MainWindow(QtWidgets.QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("音乐情绪分析 · 桌面工作台  v%s" % APP_VERSION)
            self.resize(1120, 840)
            self.runner = ProcessRunner(self)
            self.current_pane = None
            self.current_done = None
            self.last_audio = ""
            self.last_report = ""
            self.preview = None
            self._build_ui()
            self.runner.output.connect(self._on_output)
            self.runner.finished.connect(self._on_finished)
            self.runner.started.connect(self._on_started)
            self._update_status("就绪 · 所有按钮都调用 lib/main.py 或 lib/tools/*（与命令行同参数）")

        # ------------------------------------------------------------ 基础设施
        def _build_ui(self):
            self.tabs = QtWidgets.QTabWidget()
            self.tabs.addTab(self._tab_pipeline(), "流水线")
            self.tool_tabs = QtWidgets.QTabWidget()
            self.tool_tabs.addTab(self._tab_analyze(), "单曲 / 批量分析")
            self.tool_tabs.addTab(self._tab_struct(), "结构化分段")
            self.tool_tabs.addTab(self._tab_similar(), "相似度 / 库模式")
            self.tool_tabs.addTab(self._tab_drafts(), "分段草稿工具")
            self.tool_tabs.addTab(self._tab_tools(), "JSON 提纯 / 审计")
            self.tool_tabs.addTab(self._tab_web(), "网页工具")
            self.tabs.addTab(self.tool_tabs, "工具箱（全部命令）")
            self.help_btn = QtWidgets.QPushButton("帮助")
            self.help_btn.clicked.connect(self._open_help)
            self.tabs.setCornerWidget(self.help_btn, QtCore.Qt.TopRightCorner)
            self.setCentralWidget(self.tabs)
            self.statusBar().showMessage("就绪")

        def _update_status(self, text):
            self.statusBar().showMessage(text)

        def _open_help(self, topic=None):
            if help_mod is None:
                return
            dialog = QtWidgets.QDialog(self)
            dialog.setWindowTitle("帮助")
            layout = QtWidgets.QVBoxLayout(dialog)
            splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
            nav = QtWidgets.QListWidget()
            nav.setMinimumWidth(150)
            for key in help_mod.topics():
                item = QtWidgets.QListWidgetItem(help_mod.get(key)["title"])
                item.setData(QtCore.Qt.UserRole, key)
                item.setToolTip(key)
                nav.addItem(item)
            view = QtWidgets.QPlainTextEdit()
            view.setReadOnly(True)
            splitter.addWidget(nav)
            splitter.addWidget(view)
            splitter.setStretchFactor(0, 0)
            splitter.setStretchFactor(1, 1)
            splitter.setSizes([200, 520])
            layout.addWidget(splitter, 1)

            def show_current():
                item = nav.currentItem()
                if item is not None:
                    view.setPlainText(help_mod.text(item.data(QtCore.Qt.UserRole)))

            nav.currentItemChanged.connect(lambda _current, _previous: show_current())
            index = 0
            if topic:
                for row in range(nav.count()):
                    if nav.item(row).data(QtCore.Qt.UserRole) == str(topic).strip().lower():
                        index = row
                        break
            nav.setCurrentRow(index)
            show_current()
            close = QtWidgets.QPushButton("关闭")
            close.clicked.connect(dialog.accept)
            layout.addWidget(close, 0, QtCore.Qt.AlignRight)
            dialog.resize(760, 500)
            dialog.exec_()

        def _pick(self, line, title, mode="open", filters="所有文件 (*)"):
            start = line.text().strip() or ROOT
            if mode == "dir":
                path = QtWidgets.QFileDialog.getExistingDirectory(self, title, start)
            elif mode == "save":
                path, _ = QtWidgets.QFileDialog.getSaveFileName(self, title, start, filters)
            else:
                path, _ = QtWidgets.QFileDialog.getOpenFileName(self, title, start, filters)
            if path:
                line.setText(os.path.normpath(path))

        def _browse_row(self, edit, title, mode="open", filters="所有文件 (*)"):
            box = QtWidgets.QWidget()
            layout = QtWidgets.QHBoxLayout(box)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            layout.addWidget(edit, 1)
            button = QtWidgets.QPushButton("浏览…")
            button.clicked.connect(lambda: self._pick(edit, title, mode, filters))
            layout.addWidget(button)
            return box

        def _pane_box(self, pane, save_label="保存输出…", default_name="输出.txt"):
            box = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(box)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(6)
            layout.addWidget(pane, 1)
            row = QtWidgets.QHBoxLayout()
            row.addStretch(1)
            save = QtWidgets.QPushButton(save_label)
            save.clicked.connect(lambda: self._save_pane(pane, default_name))
            clear = QtWidgets.QPushButton("清空")
            clear.clicked.connect(pane.clear)
            row.addWidget(save)
            row.addWidget(clear)
            layout.addLayout(row)
            return box

        def _save_pane(self, pane, default_name="输出.txt"):
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "保存输出", os.path.join(ROOT, default_name),
                "JSON (*.json);;文本 (*.txt);;Markdown (*.md);;所有文件 (*)")
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(pane.toPlainText())
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "保存失败", str(exc))
                return
            self._update_status("已保存输出：%s" % path)

        def _page(self):
            page = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            return page, layout

        def _split(self, controls, pane):
            splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
            splitter.addWidget(_scroll(controls))
            splitter.addWidget(self._pane_box(pane))
            splitter.setStretchFactor(0, 3)
            splitter.setStretchFactor(1, 2)
            return splitter

        def _group(self, title):
            group = QtWidgets.QGroupBox(title)
            form = QtWidgets.QFormLayout(group)
            form.setLabelAlignment(QtCore.Qt.AlignRight)
            return group, form

        def _start(self, argv, pane, label, done=None, stdin_text=None):
            if self.runner.busy():
                QtWidgets.QMessageBox.information(self, "请稍等", "已有任务正在运行，等它结束后再试。")
                return False
            self.current_pane = pane
            self.current_done = done
            pane.clear()
            pane.appendPlainText("$ " + shlex.join([os.path.basename(sys.executable)] + list(argv)))
            if stdin_text is not None:
                pane.appendPlainText("  （草稿文本通过标准输入传入）")
            pane.appendPlainText("")
            self.runner.run(argv, label, stdin_text=stdin_text)
            return True

        def _on_started(self, label):
            self._update_status("正在运行：%s …" % label)

        def _on_output(self, chunk):
            pane = self.current_pane
            if pane is None:
                return
            cursor = pane.textCursor()
            cursor.movePosition(QtGui.QTextCursor.End)
            cursor.insertText(chunk)
            pane.setTextCursor(cursor)
            pane.verticalScrollBar().setValue(pane.verticalScrollBar().maximum())

        def _on_finished(self, code, label):
            pane = self.current_pane
            output = self.runner.stdout()
            if pane is not None:
                pane.appendPlainText("\n[%s，退出码 %d]" % ("完成" if code == 0 else "失败", code))
            self._update_status("%s：%s" % (label or "任务", "完成" if code == 0 else "失败（退出码 %d）" % code))
            callback = self.current_done
            self.current_done = None
            self.current_pane = None
            if callback is not None:
                try:
                    callback(code, output)
                except Exception as exc:  # GUI 回调不应把窗口打崩
                    QtWidgets.QMessageBox.warning(self, "回调出错", str(exc))

        def _goto_tool(self, index):
            self.tabs.setCurrentIndex(1)
            self.tool_tabs.setCurrentIndex(index)

        def _remember(self, report=None, audio=None):
            if report:
                self.last_report = os.path.abspath(report)
                self.web_report.setText(self.last_report)
            if audio:
                self.last_audio = os.path.abspath(audio)
                self.web_audio.setText(self.last_audio)

        # ------------------------------------------------------------ 1 单曲 / 批量
        def _tab_analyze(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)

            group, group_layout = self._group("音频 / 目录")
            group.setToolTip(_help_tip("overview"))
            self.analyze_paths = PathListEditor()
            group_layout.addRow(self.analyze_paths)
            form.addWidget(group)

            group = QtWidgets.QGroupBox("分析选项")
            grid = QtWidgets.QFormLayout(group)
            grid.setLabelAlignment(QtCore.Qt.AlignRight)
            self.analyze_output = _combo(["文本报告", "JSON", "Markdown"])
            self.analyze_demo = _check("分析内置示例（--demo）")
            self.analyze_full = _check("整首分析（--full）")
            self.analyze_instruments = _check("器乐识别（--instruments）")
            self.analyze_instrument_whitelist = _instrument_list_combo("器乐白名单：选择或输入，逗号分隔")
            self.analyze_instrument_blacklist = _instrument_list_combo("器乐黑名单：选择或输入，逗号分隔")
            self.analyze_instrument_support = _spin(0.5, 0.0, 1.0, 2, 0.05)
            self.analyze_instrument_support.setToolTip("整曲器乐组合所需的最低窗口支持率，默认 0.5")
            self.analyze_seconds = _spin(60.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.analyze_seconds.setToolTip("默认 60 秒；传 0 也等同整首（与 CLI 一致）。")
            self.analyze_range = _check("指定起止区间")
            self.analyze_start = _spin(0.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.analyze_end = _spin(0.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.analyze_start.setEnabled(False)
            self.analyze_end.setEnabled(False)
            self.analyze_range.toggled.connect(self.analyze_start.setEnabled)
            self.analyze_range.toggled.connect(self.analyze_end.setEnabled)
            range_row = QtWidgets.QWidget()
            range_layout = QtWidgets.QHBoxLayout(range_row)
            range_layout.setContentsMargins(0, 0, 0, 0)
            range_layout.addWidget(self.analyze_range)
            range_layout.addWidget(QtWidgets.QLabel("从"))
            range_layout.addWidget(self.analyze_start)
            range_layout.addWidget(QtWidgets.QLabel("到"))
            range_layout.addWidget(self.analyze_end)
            range_layout.addStretch(1)
            self.analyze_bpm = _line("自动 / 如 96")
            self.analyze_key = _line("自动 / 如 Am")
            self.analyze_segments = _spin(0, 0, 999, 0, 1.0, special="不分段")
            grid.addRow("输出格式", self.analyze_output)
            grid.addRow("", self.analyze_demo)
            grid.addRow("分析时长", self.analyze_seconds)
            grid.addRow("", self.analyze_full)
            grid.addRow("", self.analyze_instruments)
            grid.addRow("器乐白名单", self.analyze_instrument_whitelist)
            grid.addRow("器乐黑名单", self.analyze_instrument_blacklist)
            grid.addRow("器乐支持率", self.analyze_instrument_support)
            grid.addRow("区间", range_row)
            grid.addRow("BPM", self.analyze_bpm)
            grid.addRow("调性", self.analyze_key)
            grid.addRow("等分窗口", self.analyze_segments)
            form.addWidget(group)

            group = QtWidgets.QGroupBox("裸 PCM / 解码（一般无需填写）")
            raw_grid = QtWidgets.QFormLayout(group)
            raw_grid.setLabelAlignment(QtCore.Qt.AlignRight)
            self.analyze_raw = _check("按裸 PCM 读取（--raw-format）")
            self.analyze_raw_format = _combo(
                ["s16le", "s16be", "s32le", "s24le", "u8", "s8", "f32le", "f32be", "f64le"])
            self.analyze_raw_rate = _spin(44100, 1000, 384000, 0, 100, suffix=" Hz")
            self.analyze_raw_channels = _spin(1, 1, 8, 0, 1, suffix=" 声道")
            for widget in (self.analyze_raw_format, self.analyze_raw_rate, self.analyze_raw_channels):
                widget.setEnabled(False)
            self.analyze_raw.toggled.connect(self.analyze_raw_format.setEnabled)
            self.analyze_raw.toggled.connect(self.analyze_raw_rate.setEnabled)
            self.analyze_raw.toggled.connect(self.analyze_raw_channels.setEnabled)
            raw_row = QtWidgets.QWidget()
            raw_layout = QtWidgets.QHBoxLayout(raw_row)
            raw_layout.setContentsMargins(0, 0, 0, 0)
            raw_layout.addWidget(self.analyze_raw)
            raw_layout.addWidget(self.analyze_raw_format)
            raw_layout.addWidget(self.analyze_raw_rate)
            raw_layout.addWidget(self.analyze_raw_channels)
            raw_layout.addStretch(1)
            self.analyze_decoder = _line("ffmpeg / avconv")
            self.analyze_no_transcode = _check("禁用外部转码（--no-transcode）")
            raw_grid.addRow("", raw_row)
            raw_grid.addRow("外部解码器", self._browse_row(self.analyze_decoder, "选择解码器"))
            raw_grid.addRow("", self.analyze_no_transcode)
            form.addWidget(group)

            buttons = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("开始分析")
            run.setDefault(True)
            run.clicked.connect(self._run_analyze)
            sample = QtWidgets.QPushButton("载入示例音频")
            sample.clicked.connect(lambda: self.analyze_paths.set_paths(
                [os.path.join(ROOT, "data", "sample_audio")]))
            buttons.addWidget(run)
            buttons.addWidget(sample)
            buttons.addStretch(1)
            form.addLayout(buttons)
            form.addStretch(1)

            self.analyze_pane = _pane()
            layout.addWidget(self._split(controls, self.analyze_pane))
            return page

        def _run_analyze(self):
            output = ["text", "json", "markdown"][self.analyze_output.currentIndex()]
            args = build_analyze_args(
                self.analyze_paths.paths(), output=output,
                demo=self.analyze_demo.isChecked(),
                full=self.analyze_full.isChecked(),
                seconds=self.analyze_seconds.value(),
                start=self.analyze_start.value() if self.analyze_range.isChecked() else None,
                end=self.analyze_end.value() if self.analyze_range.isChecked() else None,
                bpm=self.analyze_bpm.text(), key=self.analyze_key.text(),
                segments=int(self.analyze_segments.value()) or None,
                raw_format=self.analyze_raw_format.currentText() if self.analyze_raw.isChecked() else None,
                raw_rate=self.analyze_raw_rate.value(),
                raw_channels=int(self.analyze_raw_channels.value()),
                decoder=self.analyze_decoder.text(),
                no_transcode=self.analyze_no_transcode.isChecked(),
                instruments=self.analyze_instruments.isChecked(),
                instrument_whitelist=self.analyze_instrument_whitelist.text(),
                instrument_blacklist=self.analyze_instrument_blacklist.text(),
                instrument_min_window_support=self.analyze_instrument_support.value())
            if not self.analyze_demo.isChecked() and not self.analyze_paths.paths():
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先添加至少一个音频文件 / 目录，或勾选 --demo。")
                return
            self._start(args, self.analyze_pane, "单曲 / 批量分析")

        # ------------------------------------------------------------ 2 结构化分段
        def _tab_struct(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)

            group, group_layout = self._group("输入 / 输出")
            group.setToolTip(_help_tip("sections"))
            self.struct_audio = _line("音频文件")
            self.struct_out = _line("<音频名>.sections.json")
            group_layout.addRow("音频文件", self._browse_row(self.struct_audio, "选择音频", "open", AUDIO_FILTER))
            group_layout.addRow("输出 JSON", self._browse_row(self.struct_out, "保存分段 JSON", "save", JSON_FILTER))
            form.addWidget(group)

            group = QtWidgets.QGroupBox("分段草稿（每行 `标题=起始-结束`，可写 bpm= / key=）")
            group_layout = QtWidgets.QVBoxLayout(group)
            self.struct_draft = QtWidgets.QPlainTextEdit()
            self.struct_draft.setPlaceholderText("引子=0-12\n主歌=12-32\n尾声=32-48")
            self.struct_draft.setMinimumHeight(110)
            self.struct_draft.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
            group_layout.addWidget(self.struct_draft)
            buttons = QtWidgets.QHBoxLayout()
            for text, handler in (("加载草稿…", self._load_draft),
                                  ("保存草稿…", self._save_draft),
                                  ("载入示例草稿", self._load_sample_draft)):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(handler)
                buttons.addWidget(button)
            buttons.addStretch(1)
            group_layout.addLayout(buttons)
            form.addWidget(group)

            group = QtWidgets.QGroupBox("选项")
            grid = QtWidgets.QFormLayout(group)
            grid.setLabelAlignment(QtCore.Qt.AlignRight)
            self.struct_whole = _check("额外整首对账（--whole）")
            self.struct_strict = _check("严格分区（--strict-sections）")
            self.struct_bpm = _line("自动（留空）")
            self.struct_key = _line("自动（留空）")
            grid.addRow("", self.struct_whole)
            grid.addRow("", self.struct_strict)
            grid.addRow("BPM", self.struct_bpm)
            grid.addRow("调性", self.struct_key)
            form.addWidget(group)

            buttons = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("开始分段分析")
            run.setDefault(True)
            run.clicked.connect(self._run_struct)
            buttons.addWidget(run)
            self.struct_view_btn = QtWidgets.QPushButton("在查看器中打开")
            self.struct_view_btn.clicked.connect(lambda: self.open_viewer(self.last_report))
            self.struct_play_btn = QtWidgets.QPushButton("用播放器打开")
            self.struct_play_btn.clicked.connect(lambda: self.open_player(self.last_audio, self.last_report))
            buttons.addWidget(self.struct_view_btn)
            buttons.addWidget(self.struct_play_btn)
            buttons.addStretch(1)
            form.addLayout(buttons)
            form.addStretch(1)

            self.struct_pane = _pane()
            layout.addWidget(self._split(controls, self.struct_pane))
            return page

        def _load_draft(self):
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, "打开分段草稿", os.path.join(ROOT, "examples", "drafts"), TEXT_FILTER)
            if path:
                try:
                    with open(path, encoding="utf-8") as handle:
                        self.struct_draft.setPlainText(handle.read())
                except OSError as exc:
                    QtWidgets.QMessageBox.warning(self, "读取失败", str(exc))

        def _save_draft(self):
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "保存分段草稿", os.path.join(ROOT, "draft.sections.txt"), TEXT_FILTER)
            if path:
                try:
                    with open(path, "w", encoding="utf-8", newline="\n") as handle:
                        handle.write(self.struct_draft.toPlainText())
                except OSError as exc:
                    QtWidgets.QMessageBox.warning(self, "保存失败", str(exc))

        def _load_sample_draft(self):
            path = os.path.join(ROOT, "examples", "drafts", "01-basic.sections.txt")
            try:
                with open(path, encoding="utf-8") as handle:
                    self.struct_draft.setPlainText(handle.read())
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "读取失败", str(exc))

        def _run_struct(self):
            audio = self.struct_audio.text().strip()
            if not audio:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先选择音频文件。")
                return
            text = self.struct_draft.toPlainText()
            if not text.strip():
                QtWidgets.QMessageBox.warning(self, "缺少输入", "分段草稿是空的：每行写 `标题=起始-结束`。")
                return
            draft_path = "-"
            out_path = self.struct_out.text().strip()
            if not out_path:
                out_path = os.path.splitext(audio)[0] + ".sections.json"
                self.struct_out.setText(out_path)
            args = build_struct_args(audio, draft_path, out_path=out_path,
                                     whole=self.struct_whole.isChecked(),
                                     strict=self.struct_strict.isChecked(),
                                     bpm=self.struct_bpm.text(), key=self.struct_key.text())

            def done(code, _output):
                if code == 0 and os.path.isfile(out_path):
                    self._remember(report=out_path, audio=audio)
                    self._update_status("分段分析完成：%s（可在「网页工具」或上方按钮打开）" % out_path)

            self._start(args, self.struct_pane, "结构化分段", done, stdin_text=text)

        # ------------------------------------------------------------ 3 相似度 / 库模式
        def _tab_similar(self):
            page, layout = self._page()
            inner = QtWidgets.QTabWidget()
            inner.addTab(self._similar_page(), "相似度（--similar）")
            inner.addTab(self._library_page(), "库模式（library.py）")
            layout.addWidget(inner)
            return page

        def _similar_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, group_layout = self._group("音频")
            group.setToolTip(_help_tip("fingerprint"))
            self.sim_paths = PathListEditor()
            group_layout.addRow(self.sim_paths)
            form.addWidget(group)
            group, grid = self._group("选项")
            self.sim_by = _combo(["音色指纹（timbre）", "情绪向量（mood）"])
            self.sim_json = _check("输出 JSON（--json）")
            grid.addRow("向量", self.sim_by)
            grid.addRow("", self.sim_json)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("运行相似度比较")
            run.setDefault(True)
            run.clicked.connect(self._run_similar)
            sample = QtWidgets.QPushButton("载入示例音频")
            sample.clicked.connect(lambda: self.sim_paths.set_paths(
                [os.path.join(ROOT, "data", "sample_audio", "happy_fast.wav"),
                 os.path.join(ROOT, "data", "sample_audio", "sad_slow.wav")]))
            row.addWidget(run)
            row.addWidget(sample)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.sim_pane = _pane()
            layout.addWidget(self._split(controls, self.sim_pane))
            return page

        def _run_similar(self):
            paths = self.sim_paths.paths()
            if len(paths) < 2:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "--similar 至少需要 2 个音频文件（或目录展开后 ≥2 首）。")
                return
            args = build_similar_args(paths, by="mood" if self.sim_by.currentIndex() == 1 else "timbre",
                                      json_output=self.sim_json.isChecked())
            self._start(args, self.sim_pane, "相似度比较")

        def _library_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, group_layout = self._group("扫描路径")
            group.setToolTip(_help_tip("library"))
            self.lib_paths = PathListEditor()
            group_layout.addRow(self.lib_paths)
            form.addWidget(group)
            group, grid = self._group("选项")
            self.lib_from_index = _line("索引 JSON")
            self.lib_by = _combo(["默认（按索引 / timbre）", "音色 timbre", "情绪 mood"])
            self.lib_threshold = _spin(0.0, 0.0, 1.0, 2, 0.01, special="默认")
            self.lib_seconds = _spin(60.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.lib_full = _check("整首分析（--full）")
            self.lib_bpm = _line("自动（留空）")
            self.lib_key = _line("自动（留空）")
            self.lib_out = _line("输出 JSON")
            self.lib_csv = _line("CSV")
            self.lib_m3u = _line("M3U 目录")
            grid.addRow("已有索引", self._browse_row(self.lib_from_index, "选择索引 JSON", "open", JSON_FILTER))
            grid.addRow("向量", self.lib_by)
            grid.addRow("并簇门槛", self.lib_threshold)
            grid.addRow("分析时长", self.lib_seconds)
            grid.addRow("", self.lib_full)
            grid.addRow("BPM", self.lib_bpm)
            grid.addRow("调性", self.lib_key)
            grid.addRow("索引 JSON", self._browse_row(self.lib_out, "保存索引", "save", JSON_FILTER))
            grid.addRow("CSV", self._browse_row(self.lib_csv, "保存 CSV", "save", "CSV (*.csv);;所有文件 (*)"))
            grid.addRow("M3U 目录", self._browse_row(self.lib_m3u, "选择 M3U 输出目录", "dir"))
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("运行库模式")
            run.setDefault(True)
            run.clicked.connect(self._run_library)
            row.addWidget(run)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.lib_pane = _pane()
            layout.addWidget(self._split(controls, self.lib_pane))
            return page

        def _run_library(self):
            from_index = self.lib_from_index.text().strip() or None
            paths = self.lib_paths.paths()
            if not from_index and not paths:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "添要扫描的音频 / 目录，或者选择已有索引。")
                return
            by_index = self.lib_by.currentIndex()
            by = {0: None, 1: "timbre", 2: "mood"}[by_index]
            args = build_library_args(
                paths, from_index=from_index,
                out=self.lib_out.text().strip() or None,
                csv_path=self.lib_csv.text().strip() or None,
                m3u_dir=self.lib_m3u.text().strip() or None,
                by=by,
                threshold=self.lib_threshold.value() or None,
                seconds=self.lib_seconds.value(),
                full=self.lib_full.isChecked(),
                bpm=self.lib_bpm.text(), key=self.lib_key.text())

            def done(code, _output):
                if code == 0 and self.lib_out.text().strip() and os.path.isfile(self.lib_out.text().strip()):
                    self._update_status("库模式完成：%s" % self.lib_out.text().strip())

            self._start(args, self.lib_pane, "库模式", done)

        # ------------------------------------------------------------ 4 分段草稿工具
        def _tab_drafts(self):
            page, layout = self._page()
            inner = QtWidgets.QTabWidget()
            inner.addTab(self._sections_gen_page(), "sections_gen（按乐段生成）")
            inner.addTab(self._auto_sections_page(), "auto_sections（自动草稿）")
            layout.addWidget(inner)
            return page

        def _sections_gen_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("sections_gen.py · 全部选项")
            group.setToolTip(_help_tip("sections_gen"))
            self.gen_duration = _spin(96.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.gen_bpm = _spin(120.0, 20.0, 400.0, 1, 1.0)
            self.gen_time = _combo(["4/4", "3/4", "6/8", "2/4", "12/8", "5/4", "7/8"], editable=True)
            self.gen_bars = _line("小节数（如 4,4,8,8,8）")
            self.gen_uniform = _check("按乐段重复铺满（--uniform）")
            self.gen_names = _line("乐段标题")
            self.gen_tail_name = _line("尾声标题")
            self.gen_no_tail = _check("不补尾声（--no-tail）")
            self.gen_bpm_note = _combo(["默认（拍号分母）", "1", "2", "4", "8", "16", "32"])
            self.gen_embed_bpm = _check("每行写入 bpm（--embed-bpm）")
            self.gen_key = _line("调性")
            self.gen_embed_key = _check("每行写入 key（--embed-key）")
            self.gen_strict = _check("超出/不足直接报错（--strict）")
            self.gen_out = _line("输出文件")
            grid.addRow("时长", self.gen_duration)
            grid.addRow("BPM", self.gen_bpm)
            grid.addRow("拍号", self.gen_time)
            grid.addRow("小节数", self.gen_bars)
            grid.addRow("", self.gen_uniform)
            grid.addRow("乐段标题", self.gen_names)
            grid.addRow("尾声标题", self.gen_tail_name)
            grid.addRow("", self.gen_no_tail)
            grid.addRow("BPM 时值", self.gen_bpm_note)
            grid.addRow("", self.gen_embed_bpm)
            grid.addRow("调性", self.gen_key)
            grid.addRow("", self.gen_embed_key)
            grid.addRow("", self.gen_strict)
            grid.addRow("输出文件", self._browse_row(self.gen_out, "保存分段草稿", "save", TEXT_FILTER))
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("生成")
            run.setDefault(True)
            run.clicked.connect(self._run_sections_gen)
            send = QtWidgets.QPushButton("发送到结构化分段")
            send.clicked.connect(self._send_gen_to_struct)
            row.addWidget(run)
            row.addWidget(send)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.gen_pane = _pane()
            layout.addWidget(self._split(controls, self.gen_pane))
            return page

        def _run_sections_gen(self):
            bars = self.gen_bars.text().strip()
            if not bars:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "请填写小节数（--bars），如 4,4,8,8,8 或 8x4,16x2。")
                return
            note = self.gen_bpm_note.currentText()
            args = build_sections_gen_args(
                self.gen_duration.value(), self.gen_bpm.value(), bars,
                time=self.gen_time.currentText(),
                uniform=self.gen_uniform.isChecked(),
                names=self.gen_names.text(), tail_name=self.gen_tail_name.text(),
                no_tail=self.gen_no_tail.isChecked(),
                bpm_note=None if note.startswith("默认") else note,
                embed_bpm=self.gen_embed_bpm.isChecked(),
                key=self.gen_key.text(), embed_key=self.gen_embed_key.isChecked(),
                strict=self.gen_strict.isChecked(),
                out=self.gen_out.text().strip() or None)
            self._start(args, self.gen_pane, "sections_gen")

        def _send_gen_to_struct(self):
            text = ""
            out = self.gen_out.text().strip()
            if out and os.path.isfile(out):
                try:
                    with open(out, encoding="utf-8") as handle:
                        text = handle.read()
                except OSError:
                    text = ""
            if not text:
                text = self.gen_pane.toPlainText()
            if not text.strip():
                QtWidgets.QMessageBox.warning(self, "没有内容", "先生成一次分段文本，或填写输出文件。")
                return
            self.struct_draft.setPlainText(text)
            self._goto_tool(1)
            self._update_status("已把生成的草稿发送到「结构化分段」")

        def _auto_sections_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("auto_sections.py · 全部选项")
            group.setToolTip(_help_tip("auto_sections"))
            self.auto_audio = _line("音频文件")
            self.auto_draft = _line("已有草稿")
            self.auto_out = _line("分段文本输出")
            self.auto_json = _line("草稿 JSON")
            self.auto_version = _combo(["标准版（auto_sections.py）",
                                        "高精度版（auto_sections_high_precision.py）"])
            self.auto_supp_bpm = _check("补充 BPM（关闭用 --no-bpm）")
            self.auto_supp_bpm.setChecked(True)
            self.auto_supp_key = _check("算法补充 key（关闭用 --no-key）")
            self.auto_supp_key.setChecked(True)
            self.auto_no_repeat = _check("关闭重复段落一致性（--no-repeat-consistency）")
            self.auto_no_refine = _check("关闭边界精修（--no-boundary-refine）")
            self.auto_no_key = _check("关闭 key/bpm 继承（--no-key-consistency）")
            self.auto_min_seconds = _spin(8.0, 1.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.auto_threshold = _spin(1.0, 0.1, 5.0, 2, 0.1)
            self.auto_min_confidence = _spin(0.15, 0.0, 1.0, 2, 0.05)
            self.auto_window = _spin(1.5, 0.2, 20.0, 1, 0.1, suffix=" 秒")
            self.auto_hop = _spin(0.5, 0.1, 10.0, 1, 0.1, suffix=" 秒")
            grid.addRow("音频文件", self._browse_row(self.auto_audio, "选择音频", "open", AUDIO_FILTER))
            grid.addRow("已有草稿", self._browse_row(self.auto_draft, "选择半成品草稿", "open", TEXT_FILTER))
            grid.addRow("分段文本", self._browse_row(self.auto_out, "保存分段文本", "save", TEXT_FILTER))
            grid.addRow("草稿 JSON", self._browse_row(self.auto_json, "保存草稿 JSON", "save", JSON_FILTER))
            grid.addRow("工具版本", self.auto_version)
            grid.addRow("", self.auto_supp_bpm)
            grid.addRow("", self.auto_supp_key)
            grid.addRow("", self.auto_no_repeat)
            grid.addRow("", self.auto_no_refine)
            grid.addRow("", self.auto_no_key)
            grid.addRow("最短段长", self.auto_min_seconds)
            grid.addRow("新颖度门槛", self.auto_threshold)
            grid.addRow("边界置信门槛", self.auto_min_confidence)
            grid.addRow("帧长", self.auto_window)
            grid.addRow("帧步进", self.auto_hop)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("生成 / 补全草稿")
            run.setDefault(True)
            run.clicked.connect(self._run_auto_sections)
            send = QtWidgets.QPushButton("发送到结构化分段")
            send.clicked.connect(self._send_auto_to_struct)
            row.addWidget(run)
            row.addWidget(send)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.auto_pane = _pane()
            layout.addWidget(self._split(controls, self.auto_pane))
            return page

        def _run_auto_sections(self):
            audio = self.auto_audio.text().strip()
            if not audio:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先选择音频文件。")
                return
            draft = self.auto_draft.text().strip() or None
            out = self.auto_out.text().strip()
            if not out:
                out = draft or os.path.splitext(audio)[0] + ".sections.txt"
            self.auto_out.setText(out)
            args = build_auto_sections_args(
                audio, out=out, json_path=self.auto_json.text().strip() or None,
                min_seconds=self.auto_min_seconds.value(),
                threshold=self.auto_threshold.value(),
                min_confidence=self.auto_min_confidence.value(),
                window=self.auto_window.value(), hop=self.auto_hop.value(),
                draft=draft,
                high_precision=self.auto_version.currentIndex() == 1,
                no_repeat_consistency=self.auto_no_repeat.isChecked(),
                no_boundary_refine=self.auto_no_refine.isChecked(),
                no_key_consistency=self.auto_no_key.isChecked(),
                no_bpm=not self.auto_supp_bpm.isChecked(),
                no_key=not self.auto_supp_key.isChecked())

            def done(code, _output):
                if code == 0 and os.path.isfile(out):
                    self._update_status("自动草稿已写入：%s（可点「发送到结构化分段」）" % out)

            self._start(args, self.auto_pane, "auto_sections", done)

        def _send_auto_to_struct(self):
            audio = self.auto_audio.text().strip()
            out = self.auto_out.text().strip()
            if not out and audio:
                out = os.path.splitext(audio)[0] + ".sections.txt"
            text = ""
            if out and os.path.isfile(out):
                try:
                    with open(out, encoding="utf-8") as handle:
                        text = handle.read()
                except OSError:
                    text = ""
            if not text.strip():
                text = self.auto_pane.toPlainText()
            if not text.strip():
                QtWidgets.QMessageBox.warning(self, "没有内容", "先运行一次自动分段。")
                return
            self.struct_draft.setPlainText(text)
            if audio:
                self.struct_audio.setText(audio)
            self._goto_tool(1)
            self._update_status("已把自动草稿发送到「结构化分段」")

        # ------------------------------------------------------------ 5 JSON 提纯 / 审计
        def _tab_tools(self):
            page, layout = self._page()
            inner = QtWidgets.QTabWidget()
            inner.addTab(self._compact_page(), "JSON 提纯 / 压缩")
            inner.addTab(self._tag_audit_page(), "标签审计")
            inner.addTab(self._corpus_audit_page(), "语料审计")
            inner.addTab(self._demo_audio_page(), "示例素材")
            layout.addWidget(inner)
            return page

        def _compact_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("compact_json.py")
            group.setToolTip(_help_tip("compact_json"))
            self.compact_path = _line("输入 JSON")
            self.compact_out = _line("输出 JSON")
            self.compact_profile = _combo(["lean（默认）", "full（只去空白）", "mini（只要结论）"])
            self.compact_gzip = _check("gzip 压缩（--gzip）")
            self.compact_pretty = _check("保留缩进（--pretty）")
            grid.addRow("输入 JSON", self._browse_row(self.compact_path, "选择 JSON", "open", JSON_FILTER))
            grid.addRow("输出路径", self._browse_row(self.compact_out, "保存提纯结果", "save", JSON_FILTER))
            grid.addRow("档位", self.compact_profile)
            grid.addRow("", self.compact_gzip)
            grid.addRow("", self.compact_pretty)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("开始提纯")
            run.setDefault(True)
            run.clicked.connect(self._run_compact)
            row.addWidget(run)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.compact_pane = _pane()
            layout.addWidget(self._split(controls, self.compact_pane))
            return page

        def _run_compact(self):
            path = self.compact_path.text().strip()
            if not path:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先选择要提纯的 JSON。")
                return
            profile = ["lean", "full", "mini"][self.compact_profile.currentIndex()]
            out = self.compact_out.text().strip() or None
            args = build_compact_args(path, out=out, profile=profile,
                                      use_gzip=self.compact_gzip.isChecked(),
                                      pretty=self.compact_pretty.isChecked())

            def done(code, _output):
                if code == 0 and out and os.path.isfile(out) and not self.compact_gzip.isChecked():
                    self._remember(report=out)

            self._start(args, self.compact_pane, "JSON 提纯", done)

        def _tag_audit_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("tag_audit.py")
            self.tag_path = _line("输入 JSON")
            self.tag_json = _check("输出 JSON（--json）")
            grid.addRow("输入 JSON", self._browse_row(self.tag_path, "选择 JSON", "open", JSON_FILTER))
            grid.addRow("", self.tag_json)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("运行标签审计")
            run.setDefault(True)
            run.clicked.connect(self._run_tag_audit)
            row.addWidget(run)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.tag_pane = _pane()
            layout.addWidget(self._split(controls, self.tag_pane))
            return page

        def _run_tag_audit(self):
            path = self.tag_path.text().strip()
            if not path:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先选择分析结果 JSON。")
                return
            args = build_tag_audit_args(path, as_json=self.tag_json.isChecked())
            self._start(args, self.tag_pane, "标签审计")

        def _corpus_audit_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("corpus_audit.py")
            self.audit_dir = _line("音频目录")
            self.audit_corpus = _line("语料 CSV")
            self.audit_aliases = _line("别名表 CSV")
            self.audit_out = _line("输出 JSON")
            self.audit_mapping = _line("匹配表 CSV")
            self.audit_seconds = _spin(60.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.audit_full = _check("整首分析（--full）")
            self.audit_match = _spin(0.55, 0.0, 1.0, 2, 0.05)
            grid.addRow("音频目录", self._browse_row(self.audit_dir, "选择音频目录", "dir"))
            grid.addRow("语料 CSV", self.audit_corpus)
            grid.addRow("别名表", self._browse_row(self.audit_aliases, "选择别名 CSV", "open", "CSV (*.csv);;所有文件 (*)"))
            grid.addRow("审计 JSON", self._browse_row(self.audit_out, "保存审计 JSON", "save", JSON_FILTER))
            grid.addRow("匹配表", self._browse_row(self.audit_mapping, "保存匹配表", "save", "CSV (*.csv);;所有文件 (*)"))
            grid.addRow("分析时长", self.audit_seconds)
            grid.addRow("", self.audit_full)
            grid.addRow("匹配门槛", self.audit_match)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("运行语料审计")
            run.setDefault(True)
            run.clicked.connect(self._run_corpus_audit)
            row.addWidget(run)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.audit_pane = _pane()
            layout.addWidget(self._split(controls, self.audit_pane))
            return page

        def _run_corpus_audit(self):
            directory = self.audit_dir.text().strip()
            if not directory:
                QtWidgets.QMessageBox.warning(self, "缺少输入", "先选择音频目录。")
                return
            corpus = [item.strip() for item in self.audit_corpus.text().split(";") if item.strip()]
            args = build_corpus_audit_args(
                directory, corpus=corpus or None,
                out=self.audit_out.text().strip() or None,
                mapping=self.audit_mapping.text().strip() or None,
                aliases=self.audit_aliases.text().strip() or None,
                seconds=self.audit_seconds.value(),
                full=self.audit_full.isChecked(),
                match=self.audit_match.value())
            self._start(args, self.audit_pane, "语料审计")

        def _demo_audio_page(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, group_layout = self._group("make_demo_audio.py")
            note = QtWidgets.QLabel("示例素材：data/sample_audio、data/sample_sections（确定性重建）")
            note.setWordWrap(True)
            group_layout.addRow(note)
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            run = QtWidgets.QPushButton("重建示例素材")
            run.clicked.connect(self._run_make_demo_audio)
            row.addWidget(run)
            row.addStretch(1)
            form.addLayout(row)
            form.addStretch(1)
            self.demo_pane = _pane()
            layout.addWidget(self._split(controls, self.demo_pane))
            return page

        def _run_make_demo_audio(self):
            self._start(build_demo_audio_args(), self.demo_pane, "make_demo_audio")

        # ------------------------------------------------------------ 6 网页工具
        def _tab_web(self):
            page, layout = self._page()
            controls = QtWidgets.QWidget()
            form = QtWidgets.QVBoxLayout(controls)
            group, grid = self._group("网页工具")
            self.web_report = _line("报告 JSON")
            self.web_audio = _line("音频")
            grid.addRow("报告 JSON", self._browse_row(self.web_report, "选择报告 JSON", "open", JSON_FILTER))
            grid.addRow("音频文件", self._browse_row(self.web_audio, "选择音频", "open", AUDIO_FILTER))
            form.addWidget(group)
            row = QtWidgets.QHBoxLayout()
            viewer = QtWidgets.QPushButton("用查看器打开报告")
            viewer.clicked.connect(lambda: self.open_viewer(self.web_report.text().strip()))
            player = QtWidgets.QPushButton("用播放器打开（音频 + 报告）")
            player.clicked.connect(lambda: self.open_player(self.web_audio.text().strip(),
                                                            self.web_report.text().strip()))
            editor = QtWidgets.QPushButton("打开分段草稿编辑器")
            editor.clicked.connect(self.open_editor)
            row.addWidget(viewer)
            row.addWidget(player)
            row.addWidget(editor)
            row.addStretch(1)
            form.addLayout(row)
            group, group_layout = self._group("直接打开 HTML / 文档")
            row = QtWidgets.QHBoxLayout()
            for text, rel in (("viewer.html", "lib/tools/viewer.html"),
                              ("player.html", "lib/tools/player.html"),
                              ("sections_editor.html", "lib/tools/sections_editor.html"),
                              ("README.md", "README.md"),
                              ("API.md", "API.md"),
                              ("CHANGELOG.md", "CHANGELOG.md")):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(lambda _checked=False, path=rel: self._open_file(path))
                row.addWidget(button)
            row.addStretch(1)
            group_layout.addRow(row)
            form.addWidget(group)
            hint = QtWidgets.QLabel("本地预览服务：127.0.0.1；关闭窗口自动停止。")
            hint.setWordWrap(True)
            form.addWidget(hint)
            form.addStretch(1)
            layout.addWidget(_scroll(controls))
            return page

        def _open_file(self, relative):
            path = os.path.join(ROOT, relative)
            if not os.path.isfile(path):
                QtWidgets.QMessageBox.warning(self, "文件不存在", path)
                return
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(path))

        def _preview(self):
            if self.preview is None:
                self.preview = PreviewServer(ROOT)
            return self.preview

        def open_viewer(self, report=None, report_text=None):
            preview = self._preview()
            if report_text is not None:
                preview.report_bytes = str(report_text).encode("utf-8")
                preview.report_path = None
                label = "内存报告"
            else:
                report = (report or "").strip()
                if not report or not os.path.isfile(report):
                    QtWidgets.QMessageBox.warning(self, "缺少报告", "先选择一份存在的报告 JSON（单曲 / 分段文档都行）。")
                    return False
                preview.report_bytes = None
                preview.report_path = os.path.abspath(report)
                label = os.path.basename(report)
            url = viewer_url(preview.port)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
            self._update_status("已在浏览器打开查看器：%s" % label)
            return True

        def open_player(self, audio, report=None, report_text=None):
            audio = (audio or "").strip()
            if not audio or not os.path.isfile(audio):
                QtWidgets.QMessageBox.warning(self, "缺少输入", "播放器需要同时提供存在的音频文件和报告。")
                return False
            preview = self._preview()
            if report_text is not None:
                preview.report_bytes = str(report_text).encode("utf-8")
                preview.report_path = None
                label = "内存报告"
            else:
                report = (report or "").strip()
                if not report or not os.path.isfile(report):
                    QtWidgets.QMessageBox.warning(self, "缺少输入", "播放器需要同时提供存在的音频文件和报告 JSON。")
                    return False
                preview.report_bytes = None
                preview.report_path = os.path.abspath(report)
                label = os.path.basename(report)
            preview.audio_path = os.path.abspath(audio)
            url = player_url(preview.port)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
            self._update_status("已在浏览器打开播放器：%s（%s）" % (os.path.basename(audio), label))
            return True

        def open_editor(self):
            preview = self._preview()
            url = editor_url(preview.port)
            QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))
            self._update_status("已在浏览器打开分段草稿编辑器")
            return True

        # ------------------------------------------------------------ 流水线（主入口）
        def _tab_pipeline(self):
            self.pipe_step_titles = ["1 选音频", "2 分段草稿", "3 分析", "4 查看结果", "5 提纯 / 导出"]
            page = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout(page)
            bar = QtWidgets.QHBoxLayout()
            self.pipe_step_buttons = []
            self.pipe_step_group = QtWidgets.QButtonGroup(self)
            self.pipe_step_group.setExclusive(True)
            for index, title in enumerate(self.pipe_step_titles):
                button = QtWidgets.QPushButton(title)
                button.setCheckable(True)
                button.clicked.connect(lambda _checked=False, idx=index: self._pipe_goto(idx))
                self.pipe_step_group.addButton(button, index)
                self.pipe_step_buttons.append(button)
                bar.addWidget(button)
                if index < len(self.pipe_step_titles) - 1:
                    bar.addWidget(QtWidgets.QLabel("→"))
            layout.addLayout(bar)

            self.pipe_stack = QtWidgets.QStackedWidget()
            self.pipe_stack.addWidget(self._pipe_step_audio())
            self.pipe_stack.addWidget(self._pipe_step_sections())
            self.pipe_stack.addWidget(self._pipe_step_analyze())
            self.pipe_stack.addWidget(self._pipe_step_result())
            self.pipe_stack.addWidget(self._pipe_step_finish())
            layout.addWidget(self.pipe_stack, 1)

            nav = QtWidgets.QHBoxLayout()
            self.pipe_step_label = QtWidgets.QLabel()
            self.pipe_step_label.setMinimumWidth(80)
            self.pipe_back = QtWidgets.QPushButton("← 上一步")
            self.pipe_back.clicked.connect(self._pipe_back)
            self.pipe_next = QtWidgets.QPushButton("下一步 →")
            self.pipe_next.setDefault(True)
            self.pipe_next.clicked.connect(self._pipe_next)
            nav.addWidget(self.pipe_step_label)
            nav.addStretch(1)
            nav.addWidget(self.pipe_back)
            nav.addWidget(self.pipe_next)
            layout.addLayout(nav)

            self.pipe_step = 0
            self.pipe_mode = "struct"
            self.pipe_result = ""
            self.pipe_report_text = ""
            self.pipe_exported = ""
            self.pipe_compact_result = ""
            self.pipe_busy = False
            self._pipe_refresh()
            return page

        def _pipe_step_audio(self):
            page, layout = self._page()
            box = QtWidgets.QGroupBox("步骤 1 · 选择要分析的音频")
            box.setToolTip(_help_tip("overview"))
            v = QtWidgets.QVBoxLayout(box)
            self.pipe_audio = _line("音频文件")
            v.addWidget(self._browse_row(self.pipe_audio, "选择音频", "open", AUDIO_FILTER))
            self.pipe_audio_info = QtWidgets.QLabel("还没有选择音频。")
            self.pipe_audio_info.setWordWrap(True)
            v.addWidget(self.pipe_audio_info)
            self.pipe_audio.textChanged.connect(self._pipe_audio_changed)
            row = QtWidgets.QHBoxLayout()
            sample = QtWidgets.QPushButton("用示例跑一遍（demo.wav + 3 段草稿）")
            sample.clicked.connect(self._pipe_load_sample)
            row.addWidget(sample)
            row.addStretch(1)
            v.addLayout(row)
            layout.addWidget(box)
            hint = QtWidgets.QLabel("步骤：选音频 → 分段草稿 → 分析 → 查看结果 → 提纯/导出")
            hint.setWordWrap(True)
            layout.addWidget(hint)
            layout.addStretch(1)
            return page

        def _pipe_step_sections(self):
            page, layout = self._page()
            self.pipe_no_sections = _check("不分段（整首分析）")
            self.pipe_no_sections.toggled.connect(self._pipe_sections_toggled)
            layout.addWidget(self.pipe_no_sections)
            box = QtWidgets.QGroupBox("步骤 2 · 分段草稿")
            box.setToolTip(_help_tip("sections"))
            v = QtWidgets.QVBoxLayout(box)
            mode_row = QtWidgets.QHBoxLayout()
            mode_row.addWidget(QtWidgets.QLabel("生成方式"))
            self.pipe_gen_mode = _combo(
                ["自动分段（auto_sections）", "按乐段生成（sections_gen）",
                 "补全已有草稿（auto_sections --draft）", "手写 / 编辑草稿"])
            mode_row.addWidget(self.pipe_gen_mode, 1)
            self.pipe_gen_btn = QtWidgets.QPushButton("生成草稿")
            self.pipe_gen_btn.clicked.connect(self._pipe_generate_draft)
            mode_row.addWidget(self.pipe_gen_btn)
            v.addLayout(mode_row)

            self.pipe_auto_version_row = QtWidgets.QWidget()
            version_row = QtWidgets.QHBoxLayout(self.pipe_auto_version_row)
            version_row.setContentsMargins(0, 0, 0, 0)
            version_row.addWidget(QtWidgets.QLabel("自动分段版本"))
            self.pipe_auto_version = _combo(
                ["标准版（auto_sections.py）", "高精度版（auto_sections_high_precision.py）"])
            version_row.addWidget(self.pipe_auto_version, 1)
            v.addWidget(self.pipe_auto_version_row)

            self.pipe_auto_meta_row = QtWidgets.QWidget()
            meta_row = QtWidgets.QHBoxLayout(self.pipe_auto_meta_row)
            meta_row.setContentsMargins(0, 0, 0, 0)
            self.pipe_auto_bpm = _check("补充 BPM（关闭用 --no-bpm）")
            self.pipe_auto_bpm.setChecked(True)
            self.pipe_auto_key = _check("算法补充 key（关闭用 --no-key）")
            self.pipe_auto_key.setChecked(True)
            meta_row.addWidget(self.pipe_auto_bpm)
            meta_row.addWidget(self.pipe_auto_key)
            meta_row.addStretch(1)
            v.addWidget(self.pipe_auto_meta_row)

            self.pipe_gen_stack = QtWidgets.QStackedWidget()
            auto_page = QtWidgets.QWidget()
            auto_layout = QtWidgets.QFormLayout(auto_page)
            auto_layout.setLabelAlignment(QtCore.Qt.AlignRight)
            self.pipe_auto_min = _spin(8.0, 1.0, 100000.0, 1, 1.0, suffix=" 秒")
            # 自动分段版本（标准版 / 高精度版）见上方 pipe_auto_version
            self.pipe_auto_threshold = _spin(1.0, 0.1, 5.0, 2, 0.1)
            self.pipe_auto_conf = _spin(0.15, 0.0, 1.0, 2, 0.05)
            auto_layout.addRow("最短段长", self.pipe_auto_min)
            auto_layout.addRow("新颖度门槛", self.pipe_auto_threshold)
            auto_layout.addRow("边界置信门槛", self.pipe_auto_conf)
            self.pipe_gen_stack.addWidget(auto_page)

            gen_page = QtWidgets.QWidget()
            gen_layout = QtWidgets.QFormLayout(gen_page)
            gen_layout.setLabelAlignment(QtCore.Qt.AlignRight)
            self.pipe_gen_duration = _spin(96.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            self.pipe_gen_bpm = _spin(120.0, 20.0, 400.0, 1, 1.0)
            self.pipe_gen_time = _combo(["4/4", "3/4", "6/8", "2/4"], editable=True)
            self.pipe_gen_bars = _line("如 4,4,8,8,8 或 8x4,16x2")
            self.pipe_gen_names = _line("引子,主歌,副歌（可留空）")
            gen_layout.addRow("音频时长", self.pipe_gen_duration)
            gen_layout.addRow("BPM", self.pipe_gen_bpm)
            gen_layout.addRow("拍号", self.pipe_gen_time)
            gen_layout.addRow("小节数", self.pipe_gen_bars)
            gen_layout.addRow("乐段标题", self.pipe_gen_names)
            self.pipe_gen_stack.addWidget(gen_page)

            refine_page = QtWidgets.QWidget()
            refine_layout = QtWidgets.QVBoxLayout(refine_page)
            refine_layout.addWidget(QtWidgets.QLabel(
                "半成品草稿：保留标签、区间与已有 bpm/key，只补缺失字段。"))
            refine_layout.addStretch(1)
            self.pipe_gen_stack.addWidget(refine_page)

            manual_page = QtWidgets.QWidget()
            manual_layout = QtWidgets.QVBoxLayout(manual_page)
            manual_layout.addWidget(QtWidgets.QLabel(
                "每行：标题=起始-结束[, bpm=N][, key=Gm]"))
            manual_layout.addStretch(1)
            self.pipe_gen_stack.addWidget(manual_page)
            self.pipe_gen_mode.currentIndexChanged.connect(self._pipe_gen_mode_changed)
            v.addWidget(self.pipe_gen_stack)
            # 补全模式（索引 2）复用步骤 2 的草稿框作为输入，不再单独加控件

            self.pipe_draft = QtWidgets.QPlainTextEdit()
            self.pipe_draft.setPlaceholderText("引子=0-12\n主歌=12-32\n尾声=32-48")
            self.pipe_draft.setMinimumHeight(120)
            self.pipe_draft.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
            v.addWidget(self.pipe_draft)
            row = QtWidgets.QHBoxLayout()
            for text, handler in (("加载草稿…", self._pipe_pick_draft),
                                  ("保存草稿…", self._pipe_save_draft),
                                  ("载入示例草稿", self._pipe_sample_draft),
                                  ("清空草稿", self.pipe_draft.clear)):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(handler)
                row.addWidget(button)
            row.addStretch(1)
            v.addLayout(row)
            layout.addWidget(box, 1)

            self.pipe_gen_pane = _pane()
            self.pipe_gen_pane.setMaximumHeight(130)
            layout.addWidget(self.pipe_gen_pane)
            self._pipe_gen_mode_changed()
            return page

        def _pipe_step_analyze(self):
            page, layout = self._page()
            self.pipe_summary = QtWidgets.QLabel()
            self.pipe_summary.setWordWrap(True)
            layout.addWidget(self.pipe_summary)
            box = QtWidgets.QGroupBox("步骤 3 · 分析")
            grid = QtWidgets.QFormLayout(box)
            grid.setLabelAlignment(QtCore.Qt.AlignRight)
            self.pipe_out = _line("输出 JSON（可留空）")
            self.pipe_out.textChanged.connect(self._pipe_refresh)
            grid.addRow("输出 JSON（可选）", self._browse_row(self.pipe_out, "保存分析 JSON", "save", JSON_FILTER))
            self.pipe_bpm = _line("自动 / 如 96")
            self.pipe_key = _line("自动 / 如 Am")
            grid.addRow("BPM", self.pipe_bpm)
            grid.addRow("调性", self.pipe_key)
            self.pipe_struct_row = QtWidgets.QWidget()
            struct_row = QtWidgets.QHBoxLayout(self.pipe_struct_row)
            struct_row.setContentsMargins(0, 0, 0, 0)
            self.pipe_whole = _check("整曲对账（--whole）")
            self.pipe_strict = _check("严格分区（--strict-sections）")
            struct_row.addWidget(self.pipe_whole)
            struct_row.addWidget(self.pipe_strict)
            struct_row.addStretch(1)
            grid.addRow("分段选项", self.pipe_struct_row)
            self.pipe_single_row = QtWidgets.QWidget()
            single_row = QtWidgets.QHBoxLayout(self.pipe_single_row)
            single_row.setContentsMargins(0, 0, 0, 0)
            self.pipe_full = _check("整首分析（--full）")
            self.pipe_instruments = _check("器乐识别（--instruments）")
            self.pipe_instrument_whitelist = _instrument_list_combo("器乐白名单：选择或输入，逗号分隔")
            self.pipe_instrument_blacklist = _instrument_list_combo("器乐黑名单：选择或输入，逗号分隔")
            self.pipe_instrument_support = _spin(0.5, 0.0, 1.0, 2, 0.05)
            self.pipe_instrument_support.setToolTip("整曲器乐组合所需的最低窗口支持率，默认 0.5")
            self.pipe_seconds = _spin(60.0, 0.0, 100000.0, 1, 1.0, suffix=" 秒")
            single_row.addWidget(self.pipe_full)
            single_row.addWidget(QtWidgets.QLabel("或最多分析"))
            single_row.addWidget(self.pipe_seconds)
            single_row.addStretch(1)
            grid.addRow("单曲选项", self.pipe_single_row)
            grid.addRow("", self.pipe_instruments)
            grid.addRow("器乐白名单", self.pipe_instrument_whitelist)
            grid.addRow("器乐黑名单", self.pipe_instrument_blacklist)
            grid.addRow("器乐支持率", self.pipe_instrument_support)
            layout.addWidget(box)
            self.pipe_pane = _pane()
            layout.addWidget(self._pane_box(self.pipe_pane), 1)
            return page

        def _pipe_step_result(self):
            page, layout = self._page()
            self.pipe_result_label = QtWidgets.QLabel("还没有分析结果。")
            self.pipe_result_label.setWordWrap(True)
            layout.addWidget(self.pipe_result_label)
            row = QtWidgets.QHBoxLayout()
            for text, handler in (
                    ("在查看器中打开", self._pipe_open_viewer),
                    ("用播放器跟播（音频 + 报告）", self._pipe_open_player),
                    ("打开分段草稿编辑器", self.open_editor),
                    ("打开输出所在文件夹", self._pipe_open_folder)):
                button = QtWidgets.QPushButton(text)
                button.clicked.connect(handler)
                row.addWidget(button)
            row.addStretch(1)
            layout.addLayout(row)
            self.pipe_result_pane = _pane()
            self.pipe_result_pane.setPlaceholderText("报告 JSON")
            layout.addWidget(self._pane_box(self.pipe_result_pane, save_label="保存 JSON…",
                                            default_name="报告.json"), 1)
            return page

        def _pipe_step_finish(self):
            page, layout = self._page()
            export_box = QtWidgets.QGroupBox("步骤 5 · 导出报告 JSON（可选）")
            export_layout = QtWidgets.QVBoxLayout(export_box)
            self.pipe_export_path = _line("导出路径")
            export_layout.addWidget(self._browse_row(
                self.pipe_export_path, "导出报告 JSON", "save", JSON_FILTER))
            row = QtWidgets.QHBoxLayout()
            self.pipe_export_btn = QtWidgets.QPushButton("导出当前报告")
            self.pipe_export_btn.clicked.connect(self._pipe_export_clicked)
            row.addWidget(self.pipe_export_btn)
            row.addStretch(1)
            export_layout.addLayout(row)
            export_layout.addWidget(QtWidgets.QLabel("报告仅在内存中；导出后写文件。"))
            layout.addWidget(export_box)

            box = QtWidgets.QGroupBox("步骤 5 · JSON 提纯 / 压缩（可选）")
            grid = QtWidgets.QFormLayout(box)
            grid.setLabelAlignment(QtCore.Qt.AlignRight)
            self.pipe_compact_profile = _combo(["lean（默认）", "full（只去空白）", "mini（只要结论）"])
            self.pipe_compact_gzip = _check("gzip 压缩（--gzip）")
            self.pipe_compact_pretty = _check("保留缩进（--pretty）")
            self.pipe_compact_out = _line("输出路径")
            grid.addRow("档位", self.pipe_compact_profile)
            grid.addRow("", self.pipe_compact_gzip)
            grid.addRow("", self.pipe_compact_pretty)
            grid.addRow("输出路径", self._browse_row(self.pipe_compact_out, "保存提纯结果", "save", JSON_FILTER))
            row = QtWidgets.QHBoxLayout()
            self.pipe_compact_btn = QtWidgets.QPushButton("提纯 / 压缩")
            self.pipe_compact_btn.clicked.connect(self._pipe_run_compact)
            self.pipe_compact_view = QtWidgets.QPushButton("在查看器中打开提纯结果")
            self.pipe_compact_view.clicked.connect(lambda: self.open_viewer(self.pipe_compact_result))
            row.addWidget(self.pipe_compact_btn)
            row.addWidget(self.pipe_compact_view)
            row.addStretch(1)
            grid.addRow("", row)
            layout.addWidget(box)
            self.pipe_finish_label = QtWidgets.QLabel(
                "分析完成后可提纯 JSON。")
            self.pipe_finish_label.setWordWrap(True)
            layout.addWidget(self.pipe_finish_label)
            self.pipe_compact_pane = _pane()
            layout.addWidget(self._pane_box(self.pipe_compact_pane), 1)
            return page

        def _pipe_default_out(self, mode=None):
            audio = self.pipe_audio.text().strip() if hasattr(self, "pipe_audio") else ""
            if not audio:
                return ""
            if mode is None:
                mode = "single" if self.pipe_no_sections.isChecked() else "struct"
            base, _ext = os.path.splitext(audio)
            return base + (".report.json" if mode == "single" else ".sections.json")

        def _pipe_refresh(self, *_args):
            if not hasattr(self, "pipe_step"):
                return
            step = self.pipe_step
            self.pipe_stack.setCurrentIndex(step)
            for index, button in enumerate(self.pipe_step_buttons):
                button.setChecked(index == step)
                button.setEnabled(not self.pipe_busy)
            self.pipe_step_label.setText("步骤 %d / %d" % (step + 1, len(self.pipe_step_titles)))
            self.pipe_back.setEnabled(not self.pipe_busy and step > 0)
            self.pipe_next.setEnabled(not self.pipe_busy)
            self.pipe_next.setText({0: "下一步：分段 →", 1: "下一步：分析 →", 2: "开始分析 ▶",
                                    3: "下一步：提纯 / 导出 →", 4: "重新开始"}[step])
            single = self.pipe_no_sections.isChecked()
            self.pipe_struct_row.setVisible(not single)
            self.pipe_single_row.setVisible(single)
            self.pipe_gen_mode.setEnabled(not single and not self.pipe_busy)
            self.pipe_gen_btn.setEnabled(
                not self.pipe_busy and not single and self.pipe_gen_mode.currentIndex() in (0, 1, 2))
            self.pipe_draft.setEnabled(not single and not self.pipe_busy)
            self.pipe_compact_btn.setEnabled(
                not self.pipe_busy and bool(self.pipe_result or self.pipe_report_text))
            self.pipe_compact_view.setEnabled(bool(self.pipe_compact_result))
            self.pipe_export_btn.setEnabled(
                not self.pipe_busy and bool(self.pipe_result or self.pipe_report_text))
            if step == 2:
                audio = self.pipe_audio.text().strip()
                if audio:
                    lines = [line for line in self.pipe_draft.toPlainText().splitlines() if line.strip()]
                    output = self.pipe_out.text().strip() or "内存（第 5 步再导出）"
                    self.pipe_summary.setText(
                        "音频：%s\n模式：%s\n输出：%s" % (
                            audio,
                            "整首不分段（单曲报告）" if single else "分段草稿（%d 行）" % len(lines),
                            output))
                else:
                    self.pipe_summary.setText("还没有选择音频，请回到第 1 步。")
            if step == 3:
                if self.pipe_result:
                    size = os.path.getsize(self.pipe_result) / 1024.0 if os.path.isfile(self.pipe_result) else 0.0
                    self.pipe_result_label.setText(
                        "报告已写入：%s（%.1f KB）" % (os.path.basename(self.pipe_result), size))
                elif self.pipe_report_text:
                    self.pipe_result_label.setText(
                        "报告在内存中（约 %.1f KB）" % (
                            len(self.pipe_report_text.encode("utf-8")) / 1024.0))
                else:
                    self.pipe_result_label.setText("还没有分析结果：先在第 3 步点「开始分析」。")

        def _pipe_goto(self, step):
            self.pipe_step = max(0, min(len(self.pipe_step_titles) - 1, int(step)))
            self._pipe_refresh()

        def _pipe_back(self):
            if self.pipe_busy:
                return
            self._pipe_goto(self.pipe_step - 1)

        def _pipe_next(self):
            if self.pipe_busy:
                return
            step = self.pipe_step
            if step == 0:
                audio = self.pipe_audio.text().strip()
                if not audio or not os.path.isfile(audio):
                    QtWidgets.QMessageBox.warning(self, "缺少音频", "请先选择一个存在的音频文件。")
                    return
                self._pipe_goto(1)
            elif step == 1:
                if not self.pipe_no_sections.isChecked() and not self.pipe_draft.toPlainText().strip():
                    QtWidgets.QMessageBox.warning(
                        self, "缺少草稿",
                        "分段草稿是空的：点「生成草稿」/「载入示例草稿」，或勾选「不分段，整首分析」。")
                    return
                self._pipe_goto(2)
            elif step == 2:
                self._pipe_run_analyze()
            elif step == 3:
                if not (self.pipe_result or self.pipe_report_text):
                    QtWidgets.QMessageBox.warning(self, "还没有结果", "先在第 3 步运行分析。")
                    return
                self._pipe_goto(4)
            else:
                self._pipe_reset()

        def _pipe_set_busy(self, flag):
            self.pipe_busy = bool(flag)
            self._pipe_refresh()

        def _pipe_audio_changed(self, *_args):
            audio = self.pipe_audio.text().strip()
            if not audio:
                self.pipe_audio_info.setText("还没有选择音频。")
                return
            if not os.path.isfile(audio):
                self.pipe_audio_info.setText("文件不存在：" + audio)
            else:
                self.pipe_audio_info.setText("%s · %.1f KB" % (
                    os.path.basename(audio), os.path.getsize(audio) / 1024.0))
            self._pipe_refresh()

        def _pipe_sections_toggled(self, *_args):
            if not hasattr(self, "pipe_out"):
                return
            self._pipe_refresh()

        def _pipe_gen_mode_changed(self, *_args):
            if not hasattr(self, "pipe_gen_stack"):
                return
            index = self.pipe_gen_mode.currentIndex()
            self.pipe_gen_stack.setCurrentIndex(index)
            self.pipe_gen_btn.setVisible(index in (0, 1, 2))
            self.pipe_gen_btn.setText("补全草稿" if index == 2 else "生成草稿")
            if hasattr(self, "pipe_auto_version_row"):
                self.pipe_auto_version_row.setVisible(index in (0, 2))
            if hasattr(self, "pipe_auto_meta_row"):
                self.pipe_auto_meta_row.setVisible(index in (0, 2))
            self._pipe_refresh()

        def _pipe_load_sample(self):
            audio = os.path.join(ROOT, "examples", "audio", "demo.wav")
            draft_path = os.path.join(ROOT, "examples", "drafts", "01-basic.sections.txt")
            if not os.path.isfile(audio):
                QtWidgets.QMessageBox.warning(
                    self, "示例不存在", "缺少 %s（先跑 examples/run_examples.py 或 examples/make_assets.py）。" % audio)
                return
            self.pipe_no_sections.setChecked(False)
            self.pipe_audio.setText(audio)
            try:
                with open(draft_path, encoding="utf-8") as handle:
                    self.pipe_draft.setPlainText(handle.read())
            except OSError:
                pass
            self.pipe_out.setText("")
            self.pipe_compact_out.setText("")
            self.pipe_compact_result = ""
            self.pipe_result = ""
            self.pipe_report_text = ""
            self.pipe_exported = ""
            self.pipe_export_path.setText("")
            self.pipe_result_pane.clear()
            self.pipe_compact_pane.clear()
            self._pipe_goto(1)
            self._update_status("已填入示例音频与草稿（草稿留在内存里），可点「下一步：分析」")

        def _pipe_pick_draft(self):
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, "打开分段草稿", os.path.join(ROOT, "examples", "drafts"), TEXT_FILTER)
            if not path:
                return
            try:
                with open(path, encoding="utf-8") as handle:
                    self.pipe_draft.setPlainText(handle.read())
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "读取失败", str(exc))

        def _pipe_save_draft(self):
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, "保存分段草稿", os.path.join(ROOT, "draft.sections.txt"), TEXT_FILTER)
            if not path:
                return
            try:
                with open(path, "w", encoding="utf-8", newline="\n") as handle:
                    handle.write(self.pipe_draft.toPlainText())
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "保存失败", str(exc))

        def _pipe_sample_draft(self):
            path = os.path.join(ROOT, "examples", "drafts", "01-basic.sections.txt")
            try:
                with open(path, encoding="utf-8") as handle:
                    self.pipe_draft.setPlainText(handle.read())
            except OSError as exc:
                QtWidgets.QMessageBox.warning(self, "读取失败", str(exc))

        def _pipe_generate_draft(self):
            audio = self.pipe_audio.text().strip()
            if not audio or not os.path.isfile(audio):
                QtWidgets.QMessageBox.warning(self, "缺少音频", "请先在步骤 1 选择存在的音频文件。")
                return
            index = self.pipe_gen_mode.currentIndex()
            stdin_text = None
            high_precision = self.pipe_auto_version.currentIndex() == 1
            if index == 0:
                # --out -：草稿文本走标准输出，留在内存里，不写临时文件
                args = build_auto_sections_args(
                    audio, out="-", min_seconds=self.pipe_auto_min.value(),
                    threshold=self.pipe_auto_threshold.value(),
                    min_confidence=self.pipe_auto_conf.value(),
                    high_precision=high_precision,
                    no_bpm=not self.pipe_auto_bpm.isChecked(),
                    no_key=not self.pipe_auto_key.isChecked())
                label = "流水线 · 自动分段草稿" + ("（高精度版）" if high_precision else "")
            elif index == 1:
                bars = self.pipe_gen_bars.text().strip()
                if not bars:
                    QtWidgets.QMessageBox.warning(
                        self, "缺少小节数", "按乐段生成需要小节数（--bars），如 4,4,8,8,8 或 8x4,16x2。")
                    return
                # 不给 --out：sections_gen 会把文本打印到标准输出
                args = build_sections_gen_args(
                    self.pipe_gen_duration.value(), self.pipe_gen_bpm.value(), bars,
                    time=self.pipe_gen_time.currentText(), names=self.pipe_gen_names.text())
                label = "流水线 · 按乐段生成草稿"
            elif index == 2:
                stdin_text = self.pipe_draft.toPlainText()
                if not stdin_text.strip():
                    QtWidgets.QMessageBox.warning(
                        self, "缺少草稿", "先在下方草稿框里放一份半成品草稿（标题=起始-结束，可带部分 bpm/key）。")
                    return
                # --draft -：草稿经标准输入传入；--out -：结果从标准输出回到草稿框
                args = build_auto_sections_args(
                    audio, out="-", draft="-", min_seconds=self.pipe_auto_min.value(),
                    threshold=self.pipe_auto_threshold.value(),
                    min_confidence=self.pipe_auto_conf.value(),
                    high_precision=high_precision,
                    no_bpm=not self.pipe_auto_bpm.isChecked(),
                    no_key=not self.pipe_auto_key.isChecked())
                label = "流水线 · 补全已有草稿" + ("（高精度版）" if high_precision else "")
            else:
                return
            self._pipe_set_busy(True)
            if not self._start(args, self.pipe_gen_pane, label, self._pipe_gen_done,
                                stdin_text=stdin_text):
                self._pipe_set_busy(False)

        def _pipe_gen_done(self, code, output):
            self._pipe_set_busy(False)
            if code != 0:
                return
            text = output.strip("\n") + "\n" if output.strip() else ""
            if not text:
                QtWidgets.QMessageBox.warning(self, "草稿为空", "生成工具没有在标准输出里给出草稿文本。")
                return
            self.pipe_draft.setPlainText(text)
            self._update_status("草稿已生成并留在内存里，可继续修改后点「下一步：分析」")
            self._pipe_refresh()

        def _pipe_run_analyze(self):
            audio = self.pipe_audio.text().strip()
            if not audio or not os.path.isfile(audio):
                QtWidgets.QMessageBox.warning(self, "缺少音频", "请先在第 1 步选择存在的音频文件。")
                return
            mode = "single" if self.pipe_no_sections.isChecked() else "struct"
            out = self.pipe_out.text().strip() or None
            stdin_text = None
            if mode == "struct":
                text = self.pipe_draft.toPlainText()
                if not text.strip():
                    QtWidgets.QMessageBox.warning(self, "缺少草稿", "草稿是空的：先生成草稿或勾选「不分段，整首分析」。")
                    return
                # --struct - 从标准输入读草稿；没填输出路径时 --out - 把 JSON 写到标准输出
                args = build_struct_args(
                    audio, "-", out_path=(out or "-"), whole=self.pipe_whole.isChecked(),
                    strict=self.pipe_strict.isChecked(), bpm=self.pipe_bpm.text(), key=self.pipe_key.text(),
                    instruments=self.pipe_instruments.isChecked(),
                    instrument_whitelist=self.pipe_instrument_whitelist.text(),
                    instrument_blacklist=self.pipe_instrument_blacklist.text(),
                    instrument_min_window_support=self.pipe_instrument_support.value())
                stdin_text = text
                label = "流水线 · 分段分析"
            else:
                args = build_analyze_args(
                    [audio], output="json", full=self.pipe_full.isChecked(),
                    seconds=self.pipe_seconds.value(), bpm=self.pipe_bpm.text(), key=self.pipe_key.text(),
                    instruments=self.pipe_instruments.isChecked(),
                    instrument_whitelist=self.pipe_instrument_whitelist.text(),
                    instrument_blacklist=self.pipe_instrument_blacklist.text(),
                    instrument_min_window_support=self.pipe_instrument_support.value())
                label = "流水线 · 单曲分析"
            self.pipe_mode = mode
            self.pipe_result = ""
            self.pipe_report_text = ""
            self.pipe_exported = ""
            self.pipe_result_pane.clear()
            self._pipe_set_busy(True)
            if not self._start(args, self.pipe_pane, label, self._pipe_analyze_done,
                               stdin_text=stdin_text):
                self._pipe_set_busy(False)

        def _pipe_analyze_done(self, code, output):
            self._pipe_set_busy(False)
            if code != 0:
                self._update_status("流水线分析失败（退出码 %d），详情见输出" % code)
                return
            out = self.pipe_out.text().strip()
            audio = self.pipe_audio.text().strip()
            if self.pipe_mode == "single":
                try:
                    json.loads(output)
                except ValueError as exc:
                    QtWidgets.QMessageBox.warning(self, "报告不是有效 JSON", str(exc))
                    return
                if out:
                    try:
                        with open(out, "w", encoding="utf-8", newline="\n") as handle:
                            handle.write(output)
                    except OSError as exc:
                        QtWidgets.QMessageBox.warning(self, "写入报告失败", str(exc))
                        return
                    self.pipe_result = out
                    self._remember(report=out, audio=audio)
                    display_text = output
                else:
                    self.pipe_report_text = output
                    display_text = output
            else:
                if out:
                    if not os.path.isfile(out):
                        QtWidgets.QMessageBox.warning(self, "结果文件不存在", out)
                        return
                    self.pipe_result = out
                    self._remember(report=out, audio=audio)
                    try:
                        with open(out, encoding="utf-8") as handle:
                            display_text = handle.read()
                    except OSError as exc:
                        display_text = ""
                        QtWidgets.QMessageBox.warning(self, "读取报告失败", str(exc))
                else:
                    try:
                        json.loads(output)
                    except ValueError as exc:
                        QtWidgets.QMessageBox.warning(self, "报告不是有效 JSON", str(exc))
                        return
                    self.pipe_report_text = output
                    display_text = output
            self.pipe_result_pane.setPlainText(display_text)
            self.pipe_export_path.setText("")
            self.pipe_compact_out.setText("")
            self.pipe_compact_result = ""
            self.pipe_compact_pane.clear()
            self.pipe_finish_label.setText("分析完成后可提纯 JSON。")
            self._pipe_goto(3)

        def _pipe_open_viewer(self):
            return self.open_viewer(
                self.pipe_result or None,
                report_text=None if self.pipe_result else self.pipe_report_text)

        def _pipe_open_player(self):
            return self.open_player(
                self.pipe_audio.text().strip(), self.pipe_result or None,
                report_text=None if self.pipe_result else self.pipe_report_text)

        def _pipe_open_folder(self):
            result = self.pipe_result or self.pipe_exported or self.last_report
            if not result or not os.path.isfile(result):
                QtWidgets.QMessageBox.warning(
                    self, "没有文件", "报告还在内存里；先在第 5 步导出，或回到第 3 步指定输出路径。")
                return
            QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(os.path.dirname(os.path.abspath(result))))

        def _pipe_export_report(self, show_message=True):
            """导出报告 JSON 到文件。"""
            audio = self.pipe_audio.text().strip()
            if self.pipe_report_text:
                path = self.pipe_export_path.text().strip() or self._pipe_default_out()
                if not path or path == "-":
                    if show_message:
                        QtWidgets.QMessageBox.warning(self, "缺少路径", "请填写导出路径（或确认第 1 步的音频路径）。")
                    return None
                try:
                    with open(path, "w", encoding="utf-8", newline="\n") as handle:
                        handle.write(self.pipe_report_text)
                except OSError as exc:
                    QtWidgets.QMessageBox.warning(self, "导出失败", str(exc))
                    return None
                self.pipe_exported = path
                self.pipe_export_path.setText(path)
                self._remember(report=path, audio=audio)
                self._update_status("已导出报告：%s" % path)
                self.pipe_finish_label.setText(
                    "已导出报告：%s（%.1f KB）" % (path, os.path.getsize(path) / 1024.0))
                return path
            if self.pipe_result and os.path.isfile(self.pipe_result):
                target = self.pipe_export_path.text().strip()
                if target and os.path.abspath(target) != os.path.abspath(self.pipe_result):
                    try:
                        with open(self.pipe_result, "rb") as source:
                            payload = source.read()
                        with open(target, "wb") as handle:
                            handle.write(payload)
                    except OSError as exc:
                        QtWidgets.QMessageBox.warning(self, "导出失败", str(exc))
                        return None
                    self.pipe_exported = target
                    self.pipe_export_path.setText(target)
                    self._remember(report=target, audio=audio)
                    self._update_status("已导出报告：%s" % target)
                    self.pipe_finish_label.setText(
                        "已导出报告：%s（%.1f KB）" % (target, os.path.getsize(target) / 1024.0))
                    return target
                self.pipe_exported = self.pipe_result
                if show_message:
                    self._update_status("报告已在文件里：%s" % self.pipe_result)
                return self.pipe_result
            if show_message:
                QtWidgets.QMessageBox.warning(self, "没有报告", "先在第 3 步完成分析。")
            return None

        def _pipe_export_clicked(self):
            self._pipe_export_report(show_message=True)
            self._pipe_refresh()

        def _pipe_run_compact(self):
            if self.pipe_report_text:
                source = "-"
                stdin_text = self.pipe_report_text
                base = self._pipe_default_out()
            elif self.pipe_result and os.path.isfile(self.pipe_result):
                source = self.pipe_result
                stdin_text = None
                base = self.pipe_result
            else:
                QtWidgets.QMessageBox.warning(self, "没有报告", "先在第 3 步完成分析。")
                return
            profile = ["lean", "full", "mini"][self.pipe_compact_profile.currentIndex()]
            gz = self.pipe_compact_gzip.isChecked()
            out = self.pipe_compact_out.text().strip()
            if not out:
                if not base:
                    QtWidgets.QMessageBox.warning(self, "缺少路径", "请填写提纯输出路径。")
                    return
                out = os.path.splitext(base)[0] + (".compact.json.gz" if gz else ".compact.json")
                self.pipe_compact_out.setText(out)
            args = build_compact_args(source, out=out, profile=profile, use_gzip=gz,
                                      pretty=self.pipe_compact_pretty.isChecked())
            self.pipe_compact_result = ""
            self.pipe_compact_pane.clear()
            self._pipe_set_busy(True)
            if not self._start(args, self.pipe_compact_pane, "流水线 · JSON 提纯",
                               lambda code, _output, path=out: self._pipe_compact_done(code, path),
                               stdin_text=stdin_text):
                self._pipe_set_busy(False)

        def _pipe_compact_done(self, code, path):
            self._pipe_set_busy(False)
            if code == 0 and os.path.isfile(path):
                self.pipe_compact_result = path
                self.pipe_finish_label.setText(
                    "提纯结果：%s（%.1f KB）" % (path, os.path.getsize(path) / 1024.0))
                self._update_status("提纯完成：%s" % path)
            self._pipe_refresh()

        def _pipe_reset(self):
            self.pipe_audio.setText("")
            self.pipe_out.setText("")
            self.pipe_draft.clear()
            self.pipe_pane.clear()
            self.pipe_result_pane.clear()
            self.pipe_compact_pane.clear()
            self.pipe_gen_pane.clear()
            self.pipe_no_sections.setChecked(False)
            self.pipe_whole.setChecked(False)
            self.pipe_strict.setChecked(False)
            self.pipe_full.setChecked(False)
            self.pipe_bpm.clear()
            self.pipe_key.clear()
            self.pipe_compact_out.setText("")
            self.pipe_export_path.setText("")
            self.pipe_result = ""
            self.pipe_report_text = ""
            self.pipe_exported = ""
            self.pipe_compact_result = ""
            self.pipe_finish_label.setText(
                "分析完成后可提纯 JSON。")
            self.pipe_result_label.setText("还没有分析结果。")
            self._pipe_goto(0)

        # ------------------------------------------------------------ 收尾
        def closeEvent(self, event):
            if self.runner.busy():
                self.runner.terminate()
                if self.runner._thread is not None:
                    self.runner._thread.join(timeout=1.5)
            if self.preview is not None:
                try:
                    self.preview.close()
                except Exception:
                    pass
            super().closeEvent(event)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if QtWidgets is None:
        sys.stderr.write(
            "gui.py 需要 PyQt5（项目核心分析仍只用标准库）。\n"
            "安装：python -m pip install PyQt5\n")
        return 2
    app = QtWidgets.QApplication(argv or [sys.argv[0]])
    app.setApplicationName("音乐情绪分析")
    window = MainWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
