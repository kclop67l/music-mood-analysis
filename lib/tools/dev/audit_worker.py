"""审计分片 worker：按 --index/--total 处理任务子集，结果写入 JSON。"""

import argparse
import importlib
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python lib/tools/dev/audit_worker.py")
    parser.add_argument("--worker", required=True, help="模块:函数，如 tools.dev.corpus_audit:measure")
    parser.add_argument("--tasks", required=True, help="任务 JSON（[(path,title,seconds,full), ...]）")
    parser.add_argument("--out", required=True, help="本分片结果 JSON")
    parser.add_argument("--index", type=int, required=True, help="分片序号（0 起）")
    parser.add_argument("--total", type=int, required=True, help="分片总数")
    parser.add_argument("--quiet", action="store_true", help="不打印每项进度")
    args = parser.parse_args(argv)

    module_name, function_name = args.worker.split(":", 1)
    function = getattr(importlib.import_module(module_name), function_name)
    with open(args.tasks, encoding="utf-8") as handle:
        tasks = json.load(handle)

    results = []
    for index in range(args.index, len(tasks), args.total):
        path, title, seconds, full = tasks[index]
        try:
            result = function(path, title, seconds, full)
        except (ValueError, OSError, RuntimeError) as exc:
            result = {"error": str(exc)}
        results.append([index, result])
        if not args.quiet:
            sys.stderr.write("  [分片 %d] %d/%d %s\n" % (
                args.index + 1, len(results),
                (len(tasks) + args.total - 1 - args.index) // args.total,
                os.path.basename(path)))

    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(results, handle, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
