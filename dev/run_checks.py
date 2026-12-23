#!/usr/bin/env python3
"""一条命令跑完这个项目的全部测试。

    python dev/run_checks.py                 # 全部（单元测试 → 示例 → 三个浏览器冒烟 + Qt GUI 冒烟）
    python dev/run_checks.py --only unittest,editor,player
    python dev/run_checks.py --quiet         # 只打印汇总表

分六层，缺一不可：

| 层 | 跑什么 | 覆盖 |
| --- | --- | --- |
| `unittest` | `python -m unittest discover -s tests -t .` | 分析、解析、分段、CLI、库模式…… 562 项 |
| `examples` | `python examples/run_examples.py` | 37 条真实命令 + 产物断言（含一条预期失败） |
| `viewer` | `node dev/viewer_smoke.js result3.json` | 查看器在最小 DOM 里渲染真实产物 |
| `editor` | `node dev/sections_editor_smoke.js` | 分段编辑器 `#core` 纯逻辑 + 静态检查，116 项 |
| `player` | `node dev/player_smoke.js result3.json` | 跟播播放器 `#core` 纯逻辑 + 静态检查，78 项 |
| `gui` | `python dev/gui_smoke.py` | PyQt5 桌面 GUI：拼参 + 流水线 5 步 + 工具箱 6 页 + 不落盘的端到端分析、提纯与草稿补全 + 预览服务，144 项 |

没有 Node.js 时 viewer / editor / player 记为 SKIP；没有 PyQt5 时 gui 记为 SKIP
（都不算失败，但会在汇总里写明）。
"""

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
NODE = shutil.which("node")
QT = importlib.util.find_spec("PyQt5") is not None

CHECKS = [
    {
        "id": "unittest",
        "title": "单元测试（562 项）",
        "cmd": [PY, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
        "timeout": 900,
    },
    {
        "id": "examples",
        "title": "功能示例（37 条）",
        "cmd": [PY, "examples/run_examples.py"],
        "timeout": 900,
    },
    {
        "id": "viewer",
        "title": "viewer 冒烟（Node）",
        "cmd": [NODE, "dev/viewer_smoke.js", "result3.json"],
        "timeout": 300,
        "needs_node": True,
    },
    {
        "id": "editor",
        "title": "编辑器冒烟（Node，116 项）",
        "cmd": [NODE, "dev/sections_editor_smoke.js"],
        "timeout": 300,
        "needs_node": True,
    },
    {
        "id": "player",
        "title": "播放器冒烟（Node，78 项）",
        "cmd": [NODE, "dev/player_smoke.js", "result3.json"],
        "timeout": 300,
        "needs_node": True,
    },
    {
        "id": "gui",
        "title": "GUI 冒烟（Qt5，144 项）",
        "cmd": [PY, "dev/gui_smoke.py"],
        "timeout": 300,
        "needs_qt": True,
    },
]

TAIL_LINES = 12


def run_one(check, quiet):
    if check.get("needs_node") and not NODE:
        return "SKIP", 0.0, "没有 Node.js，跳过"
    if check.get("needs_qt") and not QT:
        return "SKIP", 0.0, "没有 PyQt5，跳过"
    started = time.time()
    try:
        result = subprocess.run(
            check["cmd"], cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=check["timeout"],
        )
    except subprocess.TimeoutExpired:
        return "TIMEOUT", time.time() - started, "超过 %d 秒" % check["timeout"]
    elapsed = time.time() - started
    output = ((result.stdout or "") + (result.stderr or "")).strip()
    if result.returncode == 0:
        tail = output.splitlines()[-1] if output else ""
        return "PASS", elapsed, tail
    if not quiet:
        lines = output.splitlines()[-TAIL_LINES:]
        print("\n--- %s 失败（退出码 %d）---" % (check["id"], result.returncode))
        for line in lines:
            print("    " + line)
        print("--- 以上是最后 %d 行 ---\n" % len(lines))
    return "FAIL", elapsed, "退出码 %d" % result.returncode


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python dev/run_checks.py",
        description="一条命令跑完单元测试、功能示例、三个浏览器冒烟与 Qt GUI 冒烟。",
    )
    parser.add_argument("--only", default=None,
                        help="只跑某几层，逗号分隔：unittest,examples,viewer,editor,player,gui")
    parser.add_argument("--quiet", action="store_true", help="失败时不打印输出尾部")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)),
                        help="unittest/examples 的并行进程数（1=串行，默认最多 4）")
    args = parser.parse_args(argv)

    wanted = None
    if args.only:
        wanted = {part.strip() for part in args.only.split(",") if part.strip()}
        unknown = wanted - {check["id"] for check in CHECKS}
        if unknown:
            parser.error("不认识的测试层：%s（可选 %s）"
                         % (", ".join(sorted(unknown)), ",".join(c["id"] for c in CHECKS)))

    selected = [check for check in CHECKS if wanted is None or check["id"] in wanted]
    rows = []
    failures = 0
    started_all = time.time()
    for original in selected:
        check = dict(original)
        if check["id"] == "unittest":
            check["cmd"] = [PY, "dev/run_unittest_parallel.py",
                            "--jobs", str(max(1, args.jobs))]
        elif check["id"] == "examples":
            check["cmd"] = [PY, "examples/run_examples.py",
                            "--jobs", str(max(1, args.jobs))]
        print("▶ %s …" % check["title"], flush=True)
        status, elapsed, note = run_one(check, args.quiet)
        if status == "FAIL" or status == "TIMEOUT":
            failures += 1
        rows.append((check["id"], check["title"], status, elapsed, note))
        print("  %-7s %6.1fs  %s" % (status, elapsed, note))

    width = max([len("测试层")] + [len(row[1]) for row in rows])
    print("\n%-10s %-*s %-7s %8s" % ("测试层", width, "内容", "结果", "耗时"))
    print("-" * (12 + width + 20))
    for check_id, title, status, elapsed, _note in rows:
        print("%-10s %-*s %-7s %7.1fs" % (check_id, width, title, status, elapsed))
    total = time.time() - started_all
    print("\n%d/%d 通过，共 %.0f 秒" % (len(rows) - failures, len(rows), total))
    if failures:
        print("有失败项：见上方输出（或用 --only 单独复跑某一层）。")
        return 1
    if any(row[2] == "SKIP" for row in rows):
        print("注意：有测试层被 SKIP（缺少 Node.js 或 PyQt5）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
