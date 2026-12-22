"""外部评估样本下载器：单文件 Range 分块多线程、顺序下载多个文件、进度与续传。"""

import argparse
import concurrent.futures
import csv
import json
import math
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

USER_AGENT = "music-mood-analysis/external-download/%s" % __version__


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def plan_ranges(total_size, chunk_size, threads):
    """把文件切成稳定的字节区间，便于断点续传与分块并行。"""
    total_size = int(total_size)
    if total_size <= 0:
        return []
    chunk_size = max(1, int(chunk_size))
    # 控制分块数量，避免小文件被切成过多碎片。
    chunk_size = max(chunk_size, int(math.ceil(total_size / float(max(1, int(threads) * 8)))))
    ranges = []
    start = 0
    while start < total_size:
        end = min(total_size, start + chunk_size) - 1
        ranges.append((start, end))
        start = end + 1
    return ranges


def safe_join(base_dir, relative_path):
    base = os.path.abspath(base_dir)
    target = os.path.abspath(os.path.join(base, relative_path))
    if target != base and not target.startswith(base + os.sep):
        raise ValueError("输出路径越界：%s" % relative_path)
    return target


class Progress(object):
    def __init__(self, label, total, enabled=True):
        self.label = label
        self.total = int(total or 0)
        self.done = 0
        self.enabled = enabled
        self.started = time.time()
        self.last_render = 0.0
        self.lock = threading.Lock()

    def advance(self, amount):
        with self.lock:
            self.done += int(amount)
        self.render(False)

    def render(self, force):
        if not self.enabled:
            return
        now = time.time()
        if not force and now - self.last_render < 0.25:
            return
        self.last_render = now
        elapsed = max(0.001, now - self.started)
        ratio = self.done / float(self.total) if self.total > 0 else 1.0
        speed = self.done / elapsed / (1024.0 * 1024.0)
        mib = 1024.0 * 1024.0
        line = ("[%s] %5.1f%% %7.2f/%7.2f MiB %5.2f MiB/s" % (
            self.label, ratio * 100.0, self.done / mib, self.total / mib, speed))
        stream = sys.stderr
        if getattr(stream, "isatty", lambda: False)():
            stream.write("\r" + line)
        else:
            stream.write(line + "\n")
        stream.flush()

    def finish(self):
        self.render(True)
        if self.enabled and getattr(sys.stderr, "isatty", lambda: False)():
            sys.stderr.write("\n")
            sys.stderr.flush()


def _request(url, headers=None, method="GET"):
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    return urllib.request.Request(url, headers=request_headers, method=method)


def probe(url, timeout):
    """返回 (size, accepts_range, final_url)；优先 GET Range 0-0，规避 HEAD 被拦截/卡住。"""
    try:
        with urllib.request.urlopen(
                _request(url, {"Range": "bytes=0-0"}), timeout=timeout) as response:
            content_range = response.headers.get("Content-Range", "")
            size = 0
            if "/" in content_range:
                try:
                    size = int(content_range.rsplit("/", 1)[1])
                except ValueError:
                    size = 0
            if not size:
                length = response.headers.get("Content-Length", "")
                try:
                    size = int(length)
                except (TypeError, ValueError):
                    size = 0
            accepts = response.status == 206 and bool(size)
            response.read(1)
            return size, accepts, response.geturl()
    except (urllib.error.URLError, OSError, ValueError):
        pass
    try:
        with urllib.request.urlopen(_request(url, method="HEAD"), timeout=timeout) as response:
            headers = response.headers
            size = int(headers.get("Content-Length", "0") or 0)
            accepts = "bytes" in (headers.get("Accept-Ranges", "") or "").lower()
            return size, accepts, response.geturl()
    except (urllib.error.URLError, OSError, ValueError):
        return 0, False, url


def _download_range(url, start, end, part_path, progress, timeout, retries):
    expected = end - start + 1
    target_dir = os.path.dirname(part_path)
    if target_dir and not os.path.isdir(target_dir):
        os.makedirs(target_dir, exist_ok=True)
    for attempt in range(max(1, int(retries) + 1)):
        done = 0
        try:
            request = _request(url, {"Range": "bytes=%d-%d" % (start, end)})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if response.status != 206:
                    raise RuntimeError("服务器未返回 206（收到 %s）" % response.status)
                tmp = part_path + ".tmp"
                with open(tmp, "wb") as handle:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        progress.advance(len(chunk))
                if done != expected:
                    raise RuntimeError("分块长度不符：%d != %d" % (done, expected))
                os.replace(tmp, part_path)
                return
        except Exception:
            # 该分块可能已经写入了部分进度，下一次重试从头下载本分块。
            if done:
                progress.done = max(0, progress.done - done)
            if attempt >= retries:
                raise
            time.sleep(min(5.0, 0.5 * (attempt + 1)))


def _download_stream(url, target, progress, timeout, retries):
    for attempt in range(max(1, int(retries) + 1)):
        done = 0
        try:
            with urllib.request.urlopen(_request(url), timeout=timeout) as response:
                length = int(response.headers.get("Content-Length", "0") or 0)
                if length and not progress.total:
                    progress.total = length
                tmp = target + ".tmp"
                with open(tmp, "wb") as handle:
                    while True:
                        chunk = response.read(64 * 1024)
                        if not chunk:
                            break
                        handle.write(chunk)
                        done += len(chunk)
                        progress.advance(len(chunk))
                os.replace(tmp, target)
                return
        except Exception:
            if done:
                progress.done = max(0, progress.done - done)
            if attempt >= retries:
                raise
            time.sleep(min(5.0, 0.5 * (attempt + 1)))


def download_one(url, target, threads=4, chunk_size=1024 * 1024, timeout=60.0,
                 retries=3, overwrite=False, quiet=False, probe_result=None):
    if os.path.isfile(target) and not overwrite:
        _log("跳过已存在文件：%s" % target)
        return "skipped"
    if probe_result is None:
        size, accepts_range, final_url = probe(url, timeout)
    else:
        size, accepts_range, final_url = probe_result
    if not size:
        _log("无法获取文件大小，回退单线程流式下载：%s" % url)
        progress = Progress(os.path.basename(target), 0, enabled=not quiet)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        _download_stream(url, target, progress, timeout, retries)
        progress.finish()
        _log("完成：%s" % target)
        return "downloaded"
    progress = Progress(os.path.basename(target), size, enabled=not quiet)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if not accepts_range or threads <= 1:
        _download_stream(final_url, target, progress, timeout, retries)
        progress.finish()
        _log("完成（单线程）：%s" % target)
        return "downloaded"
    ranges = plan_ranges(size, chunk_size, threads)
    parts_dir = target + ".parts"
    os.makedirs(parts_dir, exist_ok=True)
    jobs = []
    for index, (start, end) in enumerate(ranges):
        part_path = os.path.join(parts_dir, "%04d" % index)
        expected = end - start + 1
        if os.path.isfile(part_path) and os.path.getsize(part_path) == expected:
            progress.advance(expected)
            continue
        jobs.append((start, end, part_path))

    def worker(job):
        start, end, part_path = job
        _download_range(final_url, start, end, part_path, progress, timeout, retries)

    if jobs:
        with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(max(1, int(threads)), len(jobs))) as pool:
            futures = [pool.submit(worker, job) for job in jobs]
            for future in concurrent.futures.as_completed(futures):
                future.result()
    progress.finish()
    tmp_target = target + ".merge.tmp"
    with open(tmp_target, "wb") as output:
        for index in range(len(ranges)):
            part_path = os.path.join(parts_dir, "%04d" % index)
            with open(part_path, "rb") as source:
                while True:
                    chunk = source.read(1024 * 1024)
                    if not chunk:
                        break
                    output.write(chunk)
    os.replace(tmp_target, target)
    for index in range(len(ranges)):
        try:
            os.remove(os.path.join(parts_dir, "%04d" % index))
        except OSError:
            pass
    try:
        os.rmdir(parts_dir)
    except OSError:
        pass
    _log("完成：%s" % target)
    return "downloaded"


def _fallback_worker(url, target, timeout, retries, overwrite, quiet):
    if os.path.isfile(target) and not overwrite:
        _log("跳过已存在文件：%s" % target)
        return "skipped"
    progress = Progress(os.path.basename(target), 0, enabled=not quiet)
    target_dir = os.path.dirname(target)
    if target_dir:
        os.makedirs(target_dir, exist_ok=True)
    _download_stream(url, target, progress, timeout, retries)
    progress.finish()
    _log("完成（回退多文件线程）：%s" % target)
    return "downloaded"


def load_tasks(manifest_path, out_dir, url_template=None, limit=0):
    tasks = []
    with open(manifest_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            url = (row.get("url") or row.get("download_url") or "").strip()
            if not url and url_template:
                try:
                    url = url_template.format(**row)
                except KeyError as exc:
                    raise ValueError("URL 模板缺少字段：%s" % exc.args[0])
            if not url:
                continue
            relative = (row.get("path") or row.get("audio_expected_path") or
                        row.get("item_id") or "").strip()
            if not relative:
                continue
            if os.path.isabs(relative):
                target = relative
            else:
                target = safe_join(out_dir, relative)
            tasks.append((url, target))
            if limit and len(tasks) >= limit:
                break
    return tasks


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="外部评估样本下载：Range 可用时单文件分块多线程；"
                    "Range 不可用时回退多文件多线程")
    parser.add_argument("--manifest", required=True,
                        help="包含 url/download_url 或可套用 --url-template 的 CSV")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--url-template", default=None,
                        help="例如 https://host/{audio_expected_path}")
    parser.add_argument("--threads", type=int, default=4,
                        help="单文件分块线程数（默认 4；Range 可用时文件之间顺序下载）")
    parser.add_argument("--file-workers", type=int, default=4,
                        help="Range 不可用时的多文件回退线程数（默认 4）")
    parser.add_argument("--chunk-size", type=int, default=1024 * 1024,
                        help="单文件分块大小（字节，默认 1 MiB）")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)
    tasks = load_tasks(args.manifest, args.out_dir, args.url_template, args.limit)
    if not tasks:
        _log("没有可下载任务（请检查 manifest 的 url/path 或 --url-template）")
        return 2
    _log("任务数=%d；Range 可用时单文件 threads=%d、文件顺序；"
         "Range 不可用时回退 file-workers=%d" % (
             len(tasks), args.threads, args.file_workers))
    failed = 0
    processed = 0
    skipped = 0
    fallback_tasks = []
    range_mode = None
    for index, (url, target) in enumerate(tasks, start=1):
        if os.path.isfile(target) and not args.overwrite:
            skipped += 1
            _log("[%d/%d] 跳过已存在：%s" % (index, len(tasks), target))
            continue
        _log("[%d/%d] %s" % (index, len(tasks), url))
        if range_mode is False:
            fallback_tasks.append((index, url, target))
            continue
        probe_result = probe(url, min(args.timeout, 20.0))
        if probe_result[0] and probe_result[1]:
            if range_mode is None:
                range_mode = True
            try:
                download_one(url, target, threads=args.threads,
                             chunk_size=args.chunk_size, timeout=args.timeout,
                             retries=args.retries, overwrite=args.overwrite,
                             quiet=args.quiet, probe_result=probe_result)
                processed += 1
            except Exception as exc:
                failed += 1
                _log("失败：%s" % exc)
        else:
            if range_mode is None:
                range_mode = False
                _log("首个文件不支持 Range，后续任务切换到多文件多线程回退")
            fallback_tasks.append((index, url, target))
    if fallback_tasks:
        _log("Range 不可用任务=%d，切换多文件多线程（file-workers=%d）" % (
            len(fallback_tasks), args.file_workers))

        def fallback(job):
            index, url, target = job
            _log("[%d/%d] 回退多文件：%s" % (index, len(tasks), url))
            return _fallback_worker(url, target, args.timeout, args.retries,
                                    args.overwrite, args.quiet)

        with concurrent.futures.ThreadPoolExecutor(
                max_workers=max(1, int(args.file_workers))) as pool:
            futures = [pool.submit(fallback, job) for job in fallback_tasks]
            for future in concurrent.futures.as_completed(futures):
                try:
                    future.result()
                    processed += 1
                except Exception as exc:
                    failed += 1
                    _log("失败：%s" % exc)
    _log("完成：成功=%d，跳过=%d，失败=%d" % (processed, skipped, failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
