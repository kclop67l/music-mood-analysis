#!/usr/bin/env python3
"""批量解析网易云 song_id，并用最低音质外链下载音频。"""

import argparse
import csv
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from tools.dev import netease  # noqa: E402

OUTER_URL = "https://music.163.com/song/media/outer/url?id=%s.mp3"
WEB_URL = "https://music.163.com/song?id=%s"
RESOLVE_FIELDS = (
    "song_id", "song_name", "song_artists", "duration_s", "fee", "album",
    "match", "status", "platform", "netease_url", "download_url",
)


def _row_key(query, artist):
    return "%s|%s" % (netease._norm(query), netease._norm(artist))


def _result_for(hit, score):
    if hit is None:
        return {
            "song_id": "", "song_name": "", "song_artists": "", "duration_s": "",
            "fee": "", "album": "", "match": "0.00", "status": "missing",
            "platform": "netease", "netease_url": "", "download_url": "",
        }
    song_id = str(hit.get("id") or "")
    return {
        "song_id": song_id,
        "song_name": hit.get("name") or "",
        "song_artists": "/".join(hit.get("artists") or []),
        "duration_s": "%.0f" % ((hit.get("duration_ms") or 0) / 1000.0),
        "fee": hit.get("fee") if hit.get("fee") is not None else "",
        "album": hit.get("album") or "",
        "match": "%.2f" % score,
        "status": netease.status_of(score),
        "platform": "netease",
        "netease_url": WEB_URL % song_id if song_id else "",
        "download_url": OUTER_URL % song_id if song_id else "",
    }


def resolve_row(row, limit=10):
    name, artist = netease.row_query(row)
    best_hit, best_score = None, 0.0
    queries = [("%s %s" % (name, artist)).strip()]
    if name and name not in queries:
        queries.append(name)
    for keyword in queries:
        hits = netease.search(keyword, limit=limit)
        hit, score = netease.best_match(name, artist, hits)
        if score > best_score:
            best_hit, best_score = hit, score
        if best_score >= netease.OK_SCORE:
            break
    if best_hit is not None and best_score < netease.RESOLVE_MIN_SCORE:
        best_hit, best_score = None, 0.0
    return _result_for(best_hit, best_score)


def cmd_resolve(args):
    with open(args.input, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        rows = list(reader)
    if "query" not in fields or "artist" not in fields:
        sys.stderr.write("输入 CSV 需要 query / artist 列。\n")
        return 2
    cache = {}
    if args.cache and os.path.isfile(args.cache):
        try:
            with open(args.cache, encoding="utf-8") as handle:
                cache = json.load(handle)
        except (OSError, ValueError):
            cache = {}
    out_fields = fields + [field for field in RESOLVE_FIELDS if field not in fields]
    out_rows = []
    counts = {"ok": 0, "ambiguous": 0, "missing": 0, "error": 0}
    searched = 0
    for index, row in enumerate(rows, start=1):
        name, artist = netease.row_query(row)
        key = _row_key(name, artist)
        result = cache.get(key)
        if result is None:
            last_error = None
            for attempt in range(4):
                try:
                    result = resolve_row(row, limit=args.limit)
                    last_error = None
                    break
                except (netease.NeteaseError, OSError) as exc:
                    last_error = str(exc)
                    time.sleep(max(2.0, args.delay) * (attempt + 1))
            if result is None:
                result = _result_for(None, 0.0)
                result["status"] = "error"
                result["error"] = last_error or "搜索失败"
            if result["status"] != "error":
                cache[key] = result
                searched += 1
                if args.cache and searched % args.flush_every == 0:
                    _save_json(args.cache, cache)
        merged = dict(row)
        merged.update(result)
        out_rows.append(merged)
        counts[result["status"]] = counts.get(result["status"], 0) + 1
        if index % args.progress_every == 0 or index == len(rows):
            sys.stderr.write("  解析 %d/%d：%s\n" % (index, len(rows), result["status"]))
        if result["status"] in ("missing", "ambiguous", "error"):
            detail = result.get("error") or ""
            if result.get("song_id"):
                detail = "%s / %s" % (result.get("song_name"), result.get("song_artists"))
            sys.stderr.write("  ? %s / %s -> %s %s\n" % (
                name, artist, result["status"], detail))
        if searched and index < len(rows) and args.delay:
            time.sleep(args.delay)
    _write_csv(args.out, out_fields, out_rows)
    if args.cache:
        _save_json(args.cache, cache)
    print("解析 %d 条：ok %d / ambiguous %d / missing %d / error %d -> %s" % (
        len(out_rows), counts["ok"], counts["ambiguous"], counts["missing"],
        counts["error"], args.out))
    return 0


def _save_json(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)


def _write_csv(path, fields, rows):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _safe_name(query, artist):
    raw = "%s - %s" % (artist or "未知歌手", query or "未知曲名")
    raw = re.sub(r'[\\/:*?"<>|\r\n]+', "_", raw).strip(" .")
    return raw[:180] or "track"


def _load_optional_cookies(arg=None):
    raw = arg or os.environ.get("NETEASE_COOKIE", "")
    if not raw and os.path.isfile(netease.DEFAULT_COOKIE_FILE):
        with open(netease.DEFAULT_COOKIE_FILE, encoding="utf-8") as handle:
            raw = handle.read()
    return netease.parse_cookie(raw)


def _fetch_stream(url, cookies):
    headers = {"User-Agent": netease.UA, "Referer": netease.BASE + "/"}
    if cookies:
        headers["Cookie"] = netease.cookie_header(cookies)
    request = urllib.request.Request(url, headers=headers)
    return urllib.request.urlopen(request, timeout=30.0)


def cmd_download(args):
    with open(args.input, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    os.makedirs(args.dir, exist_ok=True)
    cookies = _load_optional_cookies(args.cookie)
    report = []
    done = skipped = failed = 0
    for index, row in enumerate(rows, start=1):
        status = (row.get("status") or "ok").strip()
        song_id = (row.get("song_id") or "").strip()
        query, artist = netease.row_query(row)
        if not song_id or status not in ("ok", "ambiguous") or (
                status == "ambiguous" and not args.include_ambiguous):
            skipped += 1
            continue
        name = _safe_name(query, artist)
        target = os.path.join(args.dir, name + ".mp3")
        if os.path.isfile(target) and os.path.getsize(target) > args.min_bytes and not args.force:
            skipped += 1
            report.append({"query": query, "artist": artist, "song_id": song_id,
                           "status": "exists", "file": target, "error": ""})
            continue
        url = row.get("download_url") or (OUTER_URL % song_id)
        temp = target + ".part"
        error = ""
        try:
            with _fetch_stream(url, cookies) as response:
                content_type = (response.headers.get("Content-Type") or "").lower()
                if "audio" not in content_type and "octet-stream" not in content_type:
                    error = "非音频响应（%s）" % content_type
                else:
                    with open(temp, "wb") as out:
                        while True:
                            chunk = response.read(65536)
                            if not chunk:
                                break
                            out.write(chunk)
                    if os.path.getsize(temp) < args.min_bytes:
                        error = "文件过小"
                    else:
                        os.replace(temp, target)
        except (urllib.error.URLError, OSError) as exc:
            error = str(exc)
        if error:
            failed += 1
            if os.path.isfile(temp):
                try:
                    os.remove(temp)
                except OSError:
                    pass
            report.append({"query": query, "artist": artist, "song_id": song_id,
                           "status": "failed", "file": target, "error": error})
            sys.stderr.write("  ! %s / %s：%s\n" % (query, artist, error))
        else:
            done += 1
            report.append({"query": query, "artist": artist, "song_id": song_id,
                           "status": "downloaded", "file": target, "error": ""})
        if index % args.progress_every == 0 or index == len(rows):
            sys.stderr.write("  下载 %d/%d：完成 %d，跳过 %d，失败 %d\n" % (
                index, len(rows), done, skipped, failed))
        if args.delay:
            time.sleep(args.delay)
    report_path = args.report or os.path.join(args.dir, "_download_report.csv")
    _write_csv(report_path, ("query", "artist", "song_id", "status", "file", "error"), report)
    print("下载完成：成功 %d，跳过 %d，失败 %d；报告 %s" % (done, skipped, failed, report_path))
    return 0 if failed == 0 else 1


def build_parser():
    parser = argparse.ArgumentParser(description="批量解析网易云 ID 并下载最低音质音频。")
    sub = parser.add_subparsers(dest="command", required=True)
    resolve = sub.add_parser("resolve", help="给歌单补充网易云 song_id / 链接")
    resolve.add_argument("input")
    resolve.add_argument("--out", required=True)
    resolve.add_argument("--cache", default=None)
    resolve.add_argument("--limit", type=int, default=netease.SEARCH_LIMIT)
    resolve.add_argument("--delay", type=float, default=0.25)
    resolve.add_argument("--flush-every", type=int, default=20)
    resolve.add_argument("--progress-every", type=int, default=25)
    resolve.set_defaults(func=cmd_resolve)
    download = sub.add_parser("download", help="按网易云外链下载音频（默认最低音质）")
    download.add_argument("input")
    download.add_argument("--dir", required=True)
    download.add_argument("--report", default=None)
    download.add_argument("--cookie", default=None)
    download.add_argument("--include-ambiguous", action="store_true")
    download.add_argument("--force", action="store_true")
    download.add_argument("--min-bytes", type=int, default=20000)
    download.add_argument("--delay", type=float, default=0.2)
    download.add_argument("--progress-every", type=int, default=25)
    download.set_defaults(func=cmd_download)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        sys.stderr.write("已中断\n")
        return 130


if __name__ == "__main__":
    sys.exit(main())
