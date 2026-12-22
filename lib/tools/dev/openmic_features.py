"""OpenMIC 特征提取：10 秒窗口特征缓存（可断点续跑）。"""

import argparse
import concurrent.futures
import json
import os
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_OUT = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def extract_one(task):
    sample_key, path, window_seconds, hop_seconds, max_windows = task
    try:
        document = instrument_features.extract_file(
            path, window_seconds=window_seconds,
            hop_seconds=hop_seconds, max_windows=max_windows)
        return {"sample_key": sample_key, "ok": True, "features": document}
    except Exception as exc:
        return {"sample_key": sample_key, "ok": False, "error": str(exc)}


def load_cache(path, version, window, hop):
    cache = {}
    if not os.path.isfile(path):
        return cache
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            document = item.get("features") or {}
            if (item.get("ok") and item.get("sample_key")
                    and document.get("feature_version") == version
                    and abs(float(document.get("window_seconds", 0.0)) - window) < 1e-6
                    and abs(float(document.get("hop_seconds", 0.0)) - hop) < 1e-6):
                cache[item["sample_key"]] = item
    return cache


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenMIC 10 秒窗口特征提取")
    parser.add_argument("--manifest", default=os.path.join(DEFAULT_OUT, "openmic_manifest.csv"))
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--window-seconds", type=float, default=10.0)
    parser.add_argument("--hop-seconds", type=float, default=5.0)
    parser.add_argument("--max-windows", type=int, default=0)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    import csv
    rows = []
    with open(args.manifest, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if not row.get("audio_path"):
                continue
            rows.append((row["sample_key"], row["audio_path"]))
            if args.limit and len(rows) >= args.limit:
                break
    cache_path = os.path.join(args.out, "openmic_features.jsonl")
    cache = load_cache(cache_path, instrument_features.FEATURE_VERSION,
                       args.window_seconds, args.hop_seconds)
    pending = [task for task in rows if task[0] not in cache]
    _log("OpenMIC 特征：总 %d，已缓存 %d，待提取 %d" % (
        len(rows), len(rows) - len(pending), len(pending)))
    if pending:
        os.makedirs(args.out, exist_ok=True)
        handle = open(cache_path, "a", encoding="utf-8", newline="\n")
        done = len(rows) - len(pending)
        errors = 0
        started = time.time()
        try:
            def accept(result):
                nonlocal done, errors
                done += 1
                if result.get("ok"):
                    cache[result["sample_key"]] = result
                    handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                    handle.flush()
                else:
                    errors += 1
                    if errors <= 20:
                        _log("特征失败 %s: %s" % (
                            result.get("sample_key"), result.get("error")))
                if done % 25 == 0 or done == len(rows):
                    elapsed = time.time() - started
                    _log("进度 %d/%d 错误=%d 已用 %.0fs" % (
                        done, len(rows), errors, elapsed))
            tasks = [(key, path, args.window_seconds, args.hop_seconds, args.max_windows)
                     for key, path in pending]
            if args.jobs <= 1 or len(tasks) == 1:
                for task in tasks:
                    accept(extract_one(task))
            else:
                try:
                    with concurrent.futures.ProcessPoolExecutor(
                            max_workers=args.jobs) as pool:
                        futures = {pool.submit(extract_one, task): task for task in tasks}
                        for future in concurrent.futures.as_completed(futures):
                            try:
                                accept(future.result())
                            except Exception as exc:
                                task = futures[future]
                                accept({"sample_key": task[0], "ok": False,
                                        "error": str(exc)})
                except (PermissionError, OSError) as exc:
                    _log("多进程不可用（%s），回退串行" % exc)
                    for task in tasks:
                        accept(extract_one(task))
        finally:
            handle.close()
    _log("OpenMIC 特征完成：缓存=%d，路径=%s" % (len(cache), cache_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
