#!/usr/bin/env python3
"""按 mood/theme 标签均衡挑选并下载 MTG-Jamendo 的公开 CC 曲目。"""

import argparse
import collections
import csv
import datetime
import html
import http.client
import os
import re
import ssl
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
RAW_BASE = "https://raw.githubusercontent.com/MTG/mtg-jamendo-dataset/master/"
CDN_BASE = "https://cdn.jsdelivr.net/gh/MTG/mtg-jamendo-dataset@master/"
META_FILES = {
    "mood": ("autotagging_moodtheme.tsv", (
        RAW_BASE + "data/autotagging_moodtheme.tsv",
        CDN_BASE + "data/autotagging_moodtheme.tsv")),
    "full": ("raw_30s_cleantags_50artists.tsv", (
        RAW_BASE + "data/raw_30s_cleantags_50artists.tsv",
        CDN_BASE + "data/raw_30s_cleantags_50artists.tsv")),
    "meta": ("raw.meta.tsv", (
        CDN_BASE + "data/raw.meta.tsv",
        RAW_BASE + "data/raw.meta.tsv")),
    "licenses": ("audio_licenses.txt", (
        CDN_BASE + "audio_licenses.txt",
        RAW_BASE + "audio_licenses.txt")),
}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
MANIFEST_FIELDS = (
    "track_id", "artist_id", "album_id", "title", "artist", "duration",
    "target_tag", "tags", "jamendo_url", "audio_path", "license", "license_url",
    "status", "error",
)
_AUDIO_RE = re.compile(
    r'<meta[^>]+(?:property|name)=["\']og:audio(?::secure_url)?["\'][^>]+'
    r'content=["\']([^"\']+)["\']', re.IGNORECASE)


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return None


def _mkdir(path):
    if path:
        os.makedirs(path, exist_ok=True)


def _download_file(urls, path, refresh=False, timeout=120.0):
    if path and os.path.isfile(path) and os.path.getsize(path) > 0 and not refresh:
        return path
    _mkdir(os.path.dirname(os.path.abspath(path)))
    last_error = None
    for url in urls:
        target = os.path.abspath(path)
        temp = target + ".part"
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=timeout,
                                        context=_ssl_context()) as response, \
                    open(temp, "wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
            if os.path.getsize(temp) == 0:
                raise ValueError("空文件")
            os.replace(temp, target)
            return target
        except (OSError, urllib.error.URLError, ValueError) as exc:
            last_error = exc
            if os.path.isfile(temp):
                try:
                    os.remove(temp)
                except OSError:
                    pass
    raise last_error or OSError("元数据下载失败")


def load_meta_files(meta_dir, refresh=False, timeout=120.0, keys=None):
    paths = {}
    wanted = keys or ("mood", "meta", "licenses")
    for key in wanted:
        local, urls = META_FILES[key]
        try:
            paths[key] = _download_file(urls, os.path.join(meta_dir, local),
                                        refresh=refresh, timeout=timeout)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            if key == "mood":
                raise
            paths[key] = None
            sys.stderr.write("提示：%s 元数据暂不可用（%s），继续使用其余信息。\n" % (key, exc))
    return paths


def load_titles(path):
    titles = {}
    if not path:
        return titles
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            track_id = (row.get("TRACK_ID") or "").strip()
            if not track_id:
                continue
            titles[track_id] = {
                "title": (row.get("TRACK_NAME") or "").strip(),
                "artist": (row.get("ARTIST_NAME") or "").strip(),
                "url": (row.get("URL") or "").strip().replace("http://", "https://"),
            }
    return titles


def load_licenses(path):
    licenses = {}
    if not path:
        return licenses
    current = None
    pattern = re.compile(r"Available under (?:a (.+?) license|License (.+?)):\s*(\S+)")
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                current = None
                continue
            if text.lower().endswith(".mp3"):
                current = text
                continue
            match = pattern.search(text)
            if current and match:
                licenses[current] = {
                    "license": (match.group(1) or match.group(2)).strip(),
                    "license_url": match.group(3).strip(),
                }
    return licenses


def row_tags(row):
    values = []
    if row.get("TAGS"):
        values.append(row["TAGS"])
    values.extend(value for value in (row.get(None) or []) if value)
    tags = []
    for value in values:
        tags.extend(tag.strip() for tag in value.split("|") if tag.strip())
    return tags


def load_tracks(mood_path, meta_path, license_path, min_duration=30.0,
                tag_prefix=None, min_tags=1):
    titles = load_titles(meta_path)
    licenses = load_licenses(license_path)
    tracks = []
    with open(mood_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            track_id = (row.get("TRACK_ID") or "").strip()
            if not track_id:
                continue
            try:
                duration = float(row.get("DURATION") or 0.0)
            except ValueError:
                duration = 0.0
            if duration < min_duration:
                continue
            tags = row_tags(row)
            if tag_prefix:
                tags = [tag for tag in tags if tag.startswith(tag_prefix)]
            if len(tags) < max(1, int(min_tags)):
                continue
            extra = titles.get(track_id, {})
            path = (row.get("PATH") or "").strip()
            license_info = licenses.get(path, {})
            tracks.append({
                "track_id": track_id,
                "artist_id": (row.get("ARTIST_ID") or "").strip(),
                "album_id": (row.get("ALBUM_ID") or "").strip(),
                "title": extra.get("title", ""),
                "artist": extra.get("artist", ""),
                "duration": duration,
                "tags": tags,
                "jamendo_url": extra.get("url", ""),
                "license": license_info.get("license", ""),
                "license_url": license_info.get("license_url", ""),
                "path": path,
            })
    return tracks


def _normalize_tags(tags, available):
    if not tags:
        return sorted(available)
    wanted = []
    for value in tags:
        value = value.strip()
        if not value:
            continue
        if value not in available and not value.startswith("mood/theme---"):
            value = "mood/theme---" + value
        if value in available:
            wanted.append(value)
    return sorted(set(wanted))


def build_tag_quotas(tracks, tags=None, target_total=1500, min_per_tag=20, max_per_tag=100):
    available = collections.Counter()
    for row in tracks:
        for tag in row["tags"]:
            available[tag] += 1
    target_tags = _normalize_tags(tags, available)
    if not target_tags:
        return {}
    total = sum(available[tag] for tag in target_tags)
    if total <= 0:
        return {}
    floor = max(0, int(min_per_tag))
    cap = max(floor, int(max_per_tag))
    target_total = max(0, int(target_total))
    base = min(target_total, floor * len(target_tags))
    remaining = max(0, target_total - base)
    quotas = {}
    for tag in target_tags:
        quota = floor + round(remaining * available[tag] / float(total))
        quotas[tag] = min(cap, available[tag], max(0, quota))
    return quotas


def select_tracks(tracks, tags=None, per_tag=20, max_per_artist=2, limit=0,
                  tag_quotas=None):
    tag_rows = collections.defaultdict(list)
    all_tags = set()
    for row in tracks:
        for tag in row["tags"]:
            all_tags.add(tag)
            tag_rows[tag].append(row)
    target_tags = _normalize_tags(tags, tag_rows)
    goals = {}
    for tag in target_tags:
        goals[tag] = max(0, int(tag_quotas.get(tag, 0))) if tag_quotas else per_tag
    pointers = {tag: 0 for tag in target_tags}
    quotas = {tag: 0 for tag in target_tags}
    selected = {}
    selected_tags = {}
    artist_counts = collections.Counter()
    while len(selected) < limit if limit else True:
        progressed = False
        for tag in target_tags:
            if quotas[tag] >= goals[tag]:
                continue
            candidates = tag_rows[tag]
            while pointers[tag] < len(candidates):
                row = candidates[pointers[tag]]
                pointers[tag] += 1
                if row["track_id"] in selected:
                    continue
                if artist_counts[row["artist_id"]] >= max_per_artist:
                    continue
                selected[row["track_id"]] = row
                selected_tags[row["track_id"]] = tag
                artist_counts[row["artist_id"]] += 1
                quotas[tag] += 1
                progressed = True
                break
            if limit and len(selected) >= limit:
                break
        if not progressed:
            break
    if limit:
        chosen_ids = sorted(selected)[:limit]
    else:
        chosen_ids = sorted(selected)
    result = []
    for track_id in chosen_ids:
        row = dict(selected[track_id])
        row["target_tag"] = selected_tags[track_id]
        result.append(row)
    return result, quotas


def _track_page_url(row):
    if row.get("jamendo_url"):
        return row["jamendo_url"]
    suffix = row.get("track_id", "").rsplit("_", 1)[-1]
    return "https://www.jamendo.com/track/%d" % int(suffix)


def _safe_filename(text):
    text = re.sub(r'[\\/:*?"<>|\r\n]+', "_", text or "").strip(" .")
    return text[:180] or "track"


def _fetch_page(page_url, timeout=30.0):
    request = urllib.request.Request(page_url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=timeout,
                                context=_ssl_context()) as response:
        return response.read().decode("utf-8", "replace")


def _audio_url_from_html(page):
    match = re.search(
        r'<meta[^>]+(?:property|name)=["\']og:audio:secure_url["\'][^>]+'
        r'content=["\']([^"\']+)["\']', page, re.IGNORECASE)
    if not match:
        match = _AUDIO_RE.search(page)
    if not match:
        raise ValueError("页面中未找到 og:audio 地址")
    return html.unescape(match.group(1))


def audio_url_from_page(page_url, timeout=30.0):
    return _audio_url_from_html(_fetch_page(page_url, timeout=timeout))


def _page_info(page):
    meta = re.search(
        r'<meta[^>]+(?:property|name)=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        page, re.IGNORECASE)
    title_tag = re.search(r"<title>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    candidates = []
    if meta:
        candidates.append(html.unescape(meta.group(1)))
    if title_tag:
        candidates.append(html.unescape(title_tag.group(1)))
    for text in candidates:
        text = re.sub(r"\s*\|\s*Jamendo.*$", "", text, flags=re.IGNORECASE).strip()
        if " - " in text:
            artist, title = text.split(" - ", 1)
            return artist.strip(), title.strip()
    text = re.sub(r"\s*\|\s*Jamendo.*$", "", candidates[0], flags=re.IGNORECASE).strip() \
        if candidates else ""
    return "", text


def _find_existing_audio(directory, track_id, min_bytes):
    suffix = "[%s].mp3" % track_id
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return None
    for name in names:
        if not name.endswith(suffix):
            continue
        path = os.path.join(directory, name)
        if os.path.isfile(path) and os.path.getsize(path) >= min_bytes:
            return path
    return None


def download_track(row, directory, timeout=30.0, min_bytes=20000):
    existing = _find_existing_audio(directory, row["track_id"], min_bytes)
    if existing:
        return existing, "exists", ""
    page_url = _track_page_url(row)
    page = _fetch_page(page_url, timeout=timeout)
    audio_url = _audio_url_from_html(page)
    if not row.get("artist") or not row.get("title"):
        artist, title = _page_info(page)
        if not row.get("artist"):
            row["artist"] = artist
        if not row.get("title"):
            row["title"] = title
    name = _safe_filename("%s - %s [%s].mp3" % (
        row.get("artist") or "unknown", row.get("title") or row.get("track_id"),
        row.get("track_id")))
    target = os.path.join(directory, name)
    if os.path.isfile(target) and os.path.getsize(target) >= min_bytes:
        return target, "exists", ""
    request = urllib.request.Request(audio_url, headers={"User-Agent": UA, "Referer": page_url})
    temp = target + ".part"
    try:
        with urllib.request.urlopen(request, timeout=timeout,
                                    context=_ssl_context()) as response:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "audio" not in content_type and "octet-stream" not in content_type:
                raise ValueError("非音频响应：%s" % content_type)
            with open(temp, "wb") as out:
                while True:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
        if os.path.getsize(temp) < min_bytes:
            raise ValueError("音频文件过小")
        os.replace(temp, target)
        return target, "downloaded", ""
    finally:
        if os.path.isfile(temp):
            try:
                os.remove(temp)
            except OSError:
                pass


def write_manifest(path, rows):
    _mkdir(os.path.dirname(os.path.abspath(path)))
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _manifest_row(row, status="selected", error="", audio_path=""):
    return {
        "track_id": row["track_id"],
        "artist_id": row["artist_id"],
        "album_id": row["album_id"],
        "title": row["title"],
        "artist": row["artist"],
        "duration": "%.1f" % row["duration"],
        "target_tag": row["target_tag"],
        "tags": "|".join(row["tags"]),
        "jamendo_url": _track_page_url(row),
        "audio_path": audio_path,
        "license": row["license"],
        "license_url": row["license_url"],
        "status": status,
        "error": error,
    }


def _format_duration(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return "%d:%02d:%02d" % (hours, minutes, secs) if hours else "%02d:%02d" % (minutes, secs)


def _progress_line(index, total, completed, elapsed, current):
    percent = 100.0 * index / total if total else 100.0
    remaining = max(0, total - index)
    eta = (elapsed / index) * remaining if index else 0.0
    return ("[%d/%d] %5.1f%% | 下载 %d | 已存在 %d | 失败 %d | "
            "已用 %s | 预计剩余 %s | %s" % (
                index, total, percent, completed.get("downloaded", 0),
                completed.get("exists", 0), completed.get("failed", 0),
                _format_duration(elapsed), _format_duration(eta), current))


_LOG_LOCK = threading.Lock()


def _log_line(handle, level, message):
    if handle is None:
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with _LOG_LOCK:
        handle.write("[%s] %-5s %s\n" % (stamp, level, message))
        handle.flush()


def _emit(text, tty):
    if tty:
        sys.stderr.write("\r" + text + "\x1b[K")
    else:
        sys.stderr.write(text + "\n")
    sys.stderr.flush()


def _download_task(row, directory, timeout, min_bytes, retries, delay):
    last_error = ""
    attempts = 0
    for attempt in range(max(1, retries + 1)):
        attempts += 1
        try:
            audio_path, status, error = download_track(
                row, directory, timeout=timeout, min_bytes=min_bytes)
            if status in ("downloaded", "exists"):
                if delay:
                    time.sleep(delay)
                return status, audio_path, "", attempts
            last_error = error
        except Exception as exc:
            last_error = str(exc)
        if attempt < retries:
            time.sleep(max(1.0, delay))
    if delay:
        time.sleep(delay)
    return "failed", "", last_error or "download failed", attempts


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="按 mood/theme 标签均衡挑选 MTG-Jamendo 曲目并从公开 Jamendo 页面下载。")
    parser.add_argument("--dir", default=os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audio"),
                        help="音频与 manifest 输出目录")
    parser.add_argument("--meta-dir", default=os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_meta"),
                        help="元数据缓存目录")
    parser.add_argument("--balance-mode", choices=("proportional", "uniform"),
                        default="proportional",
                        help="proportional=最低配额+近似原池比例；uniform=每标签相同数量")
    parser.add_argument("--target-total", type=int, default=1500,
                        help="proportional 模式的目标总曲目数（默认 1500）")
    parser.add_argument("--per-tag", type=int, default=20,
                        help="uniform 模式下每个 mood/theme 标签选多少首（默认 20）")
    parser.add_argument("--min-per-tag", type=int, default=20,
                        help="proportional 模式下每个标签的最低配额（默认 20）")
    parser.add_argument("--max-per-tag", type=int, default=100,
                        help="proportional 模式下每个标签的最高配额（默认 100）")
    parser.add_argument("--tags", default="",
                        help="只选这些标签，逗号分隔；留空表示全部标签")
    parser.add_argument("--max-per-artist", type=int, default=3,
                        help="同一歌手最多选多少首（默认 3）")
    parser.add_argument("--metadata", choices=("moodtheme", "full"), default="moodtheme",
                        help="元数据粒度：moodtheme=单一 mood/theme 标签；full=完整多标签 autotagging")
    parser.add_argument("--tag-prefix", default="mood/theme---",
                        help="只使用该前缀的标签；full 下传空字符串可用全部 195 个标签")
    parser.add_argument("--min-tags", type=int, default=1,
                        help="每首曲目至少要求的标签数（full 多标签选曲建议 2）")
    parser.add_argument("--min-duration", type=float, default=30.0)
    parser.add_argument("--limit", type=int, default=0,
                        help="只保留前 N 首（0 表示不限制）")
    parser.add_argument("--select-only", action="store_true",
                        help="只生成选集 manifest，不下载音频")
    parser.add_argument("--refresh-meta", action="store_true",
                        help="重新下载元数据")
    parser.add_argument("--delay", type=float, default=0.5,
                        help="每个下载任务完成后的间隔（秒）")
    parser.add_argument("--workers", type=int, default=4,
                        help="并发下载线程数（默认 4；1 为串行）")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--meta-timeout", type=float, default=180.0,
                        help="元数据下载超时（秒）")
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--min-bytes", type=int, default=20000)
    parser.add_argument("--manifest", default=None,
                        help="manifest 路径（默认 <dir>/manifest.csv）")
    parser.add_argument("--log", default=None,
                        help="日志路径（默认 <dir>/download.log；传 - 关闭日志）")
    args = parser.parse_args(argv)

    _mkdir(args.dir)
    _mkdir(args.meta_dir)
    log_path = None if args.log == "-" else (args.log or os.path.join(args.dir, "download.log"))
    log_handle = open(log_path, "a", encoding="utf-8", newline="\n") if log_path else None
    tty = sys.stderr.isatty()
    started = time.time()
    manifest_path = args.manifest or os.path.join(args.dir, "manifest.csv")
    completed = {"downloaded": 0, "exists": 0, "failed": 0}
    try:
        _log_line(log_handle, "INFO", "start dir=%s metadata=%s tag_prefix=%s min_tags=%s per_tag=%s tags=%s limit=%s workers=%s" % (
            args.dir, args.metadata, args.tag_prefix or "all", args.min_tags,
            args.per_tag, args.tags or "all", args.limit, args.workers))
        sys.stderr.write("正在准备 MTG-Jamendo 元数据（首次运行需下载，可能耗时）...\n")
        sys.stderr.flush()
        meta_key = "full" if args.metadata == "full" else "mood"
        paths = load_meta_files(args.meta_dir, refresh=args.refresh_meta,
                                timeout=args.meta_timeout,
                                keys=(meta_key, "meta", "licenses"))
        if not paths.get(meta_key):
            sys.stderr.write("%s 元数据不可用。\n" % meta_key)
            return 2
        tracks = load_tracks(paths[meta_key], paths.get("meta"), paths.get("licenses"),
                             min_duration=args.min_duration,
                             tag_prefix=args.tag_prefix or None,
                             min_tags=args.min_tags)
        if not tracks:
            sys.stderr.write("没有符合标签条件的目标曲目（metadata=%s min_tags=%d）。\n" % (
                args.metadata, args.min_tags))
            return 2
        wanted_tags = [item.strip() for item in args.tags.split(",") if item.strip()]
        target_tags = wanted_tags or None
        if args.balance_mode == "proportional":
            quota_plan = build_tag_quotas(
                tracks, tags=target_tags, target_total=args.target_total,
                min_per_tag=args.min_per_tag, max_per_tag=args.max_per_tag)
            selected, quotas = select_tracks(
                tracks, tags=target_tags, tag_quotas=quota_plan,
                max_per_artist=args.max_per_artist, limit=args.limit)
            mode_text = "proportional target=%d min=%d max=%d" % (
                args.target_total, args.min_per_tag, args.max_per_tag)
        else:
            quota_plan = {}
            selected, quotas = select_tracks(
                tracks, tags=target_tags, per_tag=args.per_tag,
                max_per_artist=args.max_per_artist, limit=args.limit)
            mode_text = "uniform per_tag=%d" % args.per_tag
        if not selected:
            sys.stderr.write("按当前标签/配额没有选出曲目。\n")
            return 2
        manifest = [_manifest_row(row) for row in selected]
        write_manifest(manifest_path, manifest)
        print("已选 %d 首，覆盖 %d 个标签（%s，歌手上限 %d）→ %s" % (
            len(selected), len(quotas), mode_text, args.max_per_artist, manifest_path))
        if quota_plan and not args.limit:
            under = [(tag.replace("mood/theme---", ""), quotas.get(tag, 0), goal)
                     for tag, goal in sorted(quota_plan.items()) if quotas.get(tag, 0) < goal]
            if under:
                print("未达配额标签：%s" % "、".join(
                    "%s %d/%d" % item for item in under[:12]))
        print("日志：%s" % (log_path or "已关闭"))
        _log_line(log_handle, "INFO", "selected=%d tags=%d mode=%s manifest=%s" % (
            len(selected), len(quotas), mode_text, manifest_path))
        if args.select_only:
            print("仅生成清单；去掉 --select-only 后开始下载音频。")
            return 0

        total = len(selected)
        workers = max(1, int(args.workers))
        sys.stderr.write("开始下载 %d 首，并发 %d，音频目录：%s\n" % (total, workers, args.dir))
        sys.stderr.flush()
        executor = ThreadPoolExecutor(max_workers=workers)
        pending = {}
        next_index = 0
        processed = 0
        try:
            while next_index < total or pending:
                while next_index < total and len(pending) < workers * 2:
                    index = next_index
                    next_index += 1
                    row = selected[index]
                    future = executor.submit(
                        _download_task, row, args.dir, args.timeout,
                        args.min_bytes, args.retries, args.delay)
                    pending[future] = (index, row)
                done, _ = wait(pending, return_when=FIRST_COMPLETED)
                for future in done:
                    index, row = pending.pop(future)
                    try:
                        status, audio_path, error, attempts = future.result()
                    except Exception as exc:
                        status, audio_path, error, attempts = "failed", "", str(exc), 0
                    item = manifest[index]
                    current = ("%s - %s" % (row.get("artist") or "unknown",
                                             row.get("title") or row["track_id"]))[:60]
                    if status in ("downloaded", "exists"):
                        item.update({"audio_path": audio_path, "status": status,
                                     "error": "", "title": row.get("title", ""),
                                     "artist": row.get("artist", "")})
                        completed[status] += 1
                        _log_line(log_handle, "INFO", "[%d/%d] %s %s -> %s" % (
                            processed + 1, total, status, row["track_id"], audio_path))
                        if attempts > 1:
                            _log_line(log_handle, "WARN", "retried %d times %s" % (
                                attempts - 1, row["track_id"]))
                    else:
                        item.update({"status": "failed", "error": error})
                        completed["failed"] += 1
                        _log_line(log_handle, "ERROR", "failed %s %s: %s" % (
                            row["track_id"], current, error))
                        if tty:
                            sys.stderr.write("\n")
                        sys.stderr.write("  ! 失败 %s %s：%s\n" % (
                            row["track_id"], current, error))
                        sys.stderr.flush()
                    processed += 1
                    if processed % 25 == 0 or processed == total:
                        write_manifest(manifest_path, manifest)
                    elapsed = time.time() - started
                    _emit(_progress_line(processed, total, completed, elapsed, current), tty)
            executor.shutdown(wait=True)
        except KeyboardInterrupt:
            executor.shutdown(wait=False)
            raise
        if tty:
            sys.stderr.write("\n")
            sys.stderr.flush()
        write_manifest(manifest_path, manifest)
        print("完成：下载 %d，已存在 %d，失败 %d；manifest=%s；日志=%s" % (
            completed["downloaded"], completed["exists"], completed["failed"],
            manifest_path, log_path or "已关闭"))
        _log_line(log_handle, "INFO", "done downloaded=%d exists=%d failed=%d" % (
            completed["downloaded"], completed["exists"], completed["failed"]))
        return 0 if completed["failed"] == 0 else 1
    except (OSError, urllib.error.URLError) as exc:
        _log_line(log_handle, "ERROR", "metadata/io error: %s" % exc)
        sys.stderr.write("下载失败：%s\n" % exc)
        return 2
    except KeyboardInterrupt:
        if tty:
            sys.stderr.write("\n")
        if manifest_path and 'manifest' in locals():
            write_manifest(manifest_path, manifest)
        _log_line(log_handle, "WARN", "interrupted")
        sys.stderr.write("已中断；manifest 已保存。\n")
        return 130
    finally:
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    sys.exit(main())
