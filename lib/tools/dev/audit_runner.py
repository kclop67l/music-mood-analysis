"""审计执行器：子进程分片并行 + 按文件缓存（corpus_audit 共用）。

使用普通子进程而非 multiprocessing：N 个 worker 各算一段并写独立 JSON，
父进程按索引合并。缓存键含绝对路径、大小、mtime、窗口、full、版本和 worker。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

DEV_DIR = os.path.dirname(os.path.abspath(__file__))


def cache_key(path, seconds, full):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return "%s|%d|%d|%.3f|%s" % (
        os.path.abspath(path), stat.st_size, stat.st_mtime_ns, float(seconds), bool(full)
    )


def load_cache(path):
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            payload = json.load(handle)
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(path, cache):
    if not path:
        return
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    target = os.path.abspath(path)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False,
                                         dir=directory or None, suffix=".tmp")
    try:
        json.dump(cache, handle, ensure_ascii=False)
        handle.close()
        os.replace(handle.name, target)
    except OSError:
        handle.close()
        try:
            os.unlink(handle.name)
        except OSError:
            pass
        raise


def _call(task):
    worker, args = task
    try:
        return worker(*args)
    except (ValueError, OSError, RuntimeError) as exc:
        return {"error": str(exc)}


def _run_shards(tasks, worker_spec, jobs, results, source_indices):
    total = min(jobs, len(tasks))
    tmpdir = tempfile.mkdtemp(prefix="mood-audit-")
    tasks_path = os.path.join(tmpdir, "tasks.json")
    with open(tasks_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(tasks, handle, ensure_ascii=False)

    processes = []
    for index in range(total):
        out_path = os.path.join(tmpdir, "out-%d.json" % index)
        command = [
            sys.executable, os.path.join(DEV_DIR, "audit_worker.py"),
            "--worker", worker_spec, "--tasks", tasks_path, "--out", out_path,
            "--index", str(index), "--total", str(total),
        ]
        processes.append((subprocess.Popen(command), out_path))

    merged = {}
    for process, out_path in processes:
        process.wait()
        if process.returncode == 0 and os.path.isfile(out_path):
            try:
                with open(out_path, encoding="utf-8") as handle:
                    payload = json.load(handle)
                for local_index, result in payload:
                    merged[int(local_index)] = result
            except (OSError, ValueError):
                pass
    shutil.rmtree(tmpdir, ignore_errors=True)

    for local_index, _task in enumerate(tasks):
        target = source_indices[local_index]
        results[target] = merged.get(
            local_index, {"error": "分片 worker 未返回结果（可能被中断）"}
        )


def run_measures(tasks, worker, jobs=1, cache_path=None, progress=None, worker_spec=None):
    """按 tasks=[(path, title, seconds, full), ...] 测量，返回同序结果列表。"""
    cache = load_cache(cache_path) if cache_path else {}
    results = [None] * len(tasks)
    worker_spec = worker_spec or ("%s:%s" % (worker.__module__, worker.__name__))
    prefix = "%s|%s|" % (__version__, worker_spec)
    keys = []
    for task in tasks:
        raw = cache_key(task[0], task[2], task[3]) if cache_path else None
        keys.append(prefix + raw if raw else None)

    pending = []
    done = 0
    for index, key in enumerate(keys):
        if key and key in cache:
            results[index] = cache[key]
            done += 1
            if progress:
                progress(done, len(tasks), tasks[index][0], True)
        else:
            pending.append(index)

    if pending:
        if jobs <= 1 or len(pending) == 1:
            for index in pending:
                results[index] = _call((worker, tasks[index]))
                done += 1
                if progress:
                    progress(done, len(tasks), tasks[index][0], False)
        else:
            _run_shards([tasks[index] for index in pending], worker_spec, jobs,
                        results, pending)
            done += len(pending)

    if cache_path:
        for index, key in enumerate(keys):
            if key and results[index] is not None and "error" not in results[index]:
                cache[key] = results[index]
        save_cache(cache_path, cache)
    return results
