#!/usr/bin/env python3
"""并行运行 tests/ 下的 unittest 模块；默认按 CPU 数限制并发。"""

import argparse
import concurrent.futures
import glob
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable


def discover_modules():
    modules = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        name = os.path.splitext(os.path.basename(path))[0]
        modules.append("tests." + name)
    return modules


def run_module(module, timeout):
    started = time.time()
    try:
        result = subprocess.run(
            [PY, "-m", "unittest", module], cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        output = ((result.stdout or "") + (result.stderr or "")).strip()
        match = re.search(r"Ran (\d+) tests?", output)
        count = int(match.group(1)) if match else 0
        return {"module": module, "returncode": result.returncode,
                "count": count, "elapsed": time.time() - started, "output": output}
    except subprocess.TimeoutExpired:
        return {"module": module, "returncode": 124, "count": 0,
                "elapsed": time.time() - started, "output": "timeout after %ss" % timeout}


def main(argv=None):
    parser = argparse.ArgumentParser(description="并行运行全部 unittest 模块")
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args(argv)
    modules = discover_modules()
    jobs = max(1, min(args.jobs, len(modules)))
    started = time.time()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(run_module, module, args.timeout): module for module in modules}
        for future in concurrent.futures.as_completed(futures):
            result = future.result()
            results.append(result)
            status = "PASS" if result["returncode"] == 0 else "FAIL"
            print("  %-7s %6.1fs  %s (%d tests)" % (
                status, result["elapsed"], result["module"], result["count"]), flush=True)
    results.sort(key=lambda item: item["module"])
    failures = [item for item in results if item["returncode"] != 0]
    total = sum(item["count"] for item in results)
    elapsed = time.time() - started
    if failures:
        for item in failures:
            print("\n--- %s 失败（退出码 %s）---" % (item["module"], item["returncode"]))
            for line in item["output"].splitlines()[-20:]:
                print("    " + line)
        print("\nFAILED (failures=%d, total=%d tests, %.1fs, jobs=%d)" % (
            len(failures), total, elapsed, jobs))
        return 1
    print("\nOK (%d tests, %.1fs, jobs=%d)" % (total, elapsed, jobs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
