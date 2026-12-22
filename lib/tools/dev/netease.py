#!/usr/bin/env python3
"""网易云采集工具：解析 song id、创建/写入歌单、导出导入清单。"""

import argparse
import csv
import json
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
DEFAULT_COOKIE_FILE = os.path.join(ROOT, "data", "corpus", ".netease_cookie")

BASE = "https://music.163.com"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
TIMEOUT = 20.0
DEFAULT_DELAY = 0.35          # 每次搜索之间的间隔（秒），别把接口当免费计算资源
ADD_BATCH = 100               # 一次加多少首，太大的 trackIds 会被拒
SEARCH_LIMIT = 10
RESOLVE_MIN_SCORE = 0.6       # 低于这个分数不算命中，进 ambiguous/missing
OK_SCORE = 0.85               # 高于这个分数直接记 ok

RESOLVED_FIELDS = ("stratum", "query", "artist", "song_id", "name", "artists",
                   "duration_s", "fee", "album", "match", "status")


class NeteaseError(Exception):
    pass


# ---------- 纯函数（离线可测） ----------

def parse_cookie(text):
    """把复制来的整串 Cookie（可带 "Cookie:" 前缀、可含换行）解析成字典。"""
    if not text:
        return {}
    text = text.strip()
    if text.lower().startswith("cookie:"):
        text = text.split(":", 1)[1]
    out = {}
    for part in text.replace("\n", ";").replace("\r", ";").split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        if key:
            out[key] = value.strip()
    return out


def csrf_of(cookies):
    return (cookies or {}).get("__csrf", "")


def cookie_header(cookies):
    return "; ".join("%s=%s" % (k, v) for k, v in cookies.items())


def chunks(items, size):
    size = max(1, int(size))
    return [items[i:i + size] for i in range(0, len(items), size)]


def _norm(text):
    text = unicodedata.normalize("NFKD", text or "").lower()
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return "".join(ch for ch in text if ch.isalnum())


def _artist_norm(text):
    value = _norm(text)
    return value[3:] if value.startswith("the") and len(value) > 3 else value


def score_match(query_name, query_artist, hit):
    """0~1 的匹配分：歌名占 0.6，歌手占 0.4；没给歌手就只看歌名。"""
    want, got = _norm(query_name), _norm(hit.get("name"))
    if not want:
        return 0.0
    if want == got:
        name_score = 1.0
    elif want in got or got in want:
        name_score = 0.7
    else:
        name_score = 0.0
    if not query_artist:
        return round(name_score, 3)
    qa = _artist_norm(query_artist)
    names = [_artist_norm(a) for a in (hit.get("artists") or []) if a]
    joined = "".join(names)
    artist_score = 0.0
    if qa and (qa == joined or any(qa == n for n in names)):
        artist_score = 1.0
    elif qa and any(n and n in qa for n in names):
        artist_score = 0.8
    elif qa and any(n and qa in n for n in names):
        artist_score = 0.6
    return round(0.6 * name_score + 0.4 * artist_score, 3)


def best_match(query_name, query_artist, hits):
    """返回 (hit, score)。同分时取搜索结果里更靠前的那个。"""
    best, best_score = None, 0.0
    for hit in hits:
        got = score_match(query_name, query_artist, hit)
        if got > best_score:
            best, best_score = hit, got
    return best, round(best_score, 3)


def status_of(score):
    if score >= OK_SCORE:
        return "ok"
    if score >= RESOLVE_MIN_SCORE:
        return "ambiguous"
    return "missing"


def export_lines(rows, only_ok=True, artist_first=False):
    """给官方「导入歌单」用的「歌名 - 歌手」文本行。"""
    lines = []
    for row in rows:
        if only_ok and (row.get("status") or "").strip() != "ok":
            continue
        fallback_name, fallback_artist = row_query(row)
        name = (row.get("name") or fallback_name).strip()
        artist = (row.get("artists") or fallback_artist).strip()
        if not name:
            continue
        first, second = (artist, name) if artist_first else (name, artist)
        lines.append(("%s - %s" % (first, second)).strip(" -"))
    return lines


def export_rows(rows, only_ok=True):
    """给客户端「从文件导入」用的两列 CSV。"""
    out = []
    for row in rows:
        if only_ok and (row.get("status") or "").strip() != "ok":
            continue
        fallback_name, fallback_artist = row_query(row)
        name = (row.get("name") or fallback_name).strip()
        artist = (row.get("artists") or fallback_artist).strip()
        if not name:
            continue
        out.append({"歌曲": name, "歌手": artist})
    return out


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def row_query(row):
    """候选清单里歌名/歌手列名允许几种写法。"""
    name = row.get("query") or row.get("歌名") or row.get("name") or ""
    artist = row.get("artist") or row.get("歌手") or ""
    return name.strip(), artist.strip()


# ---------- HTTP ----------

def _request(path, params=None, data=None, cookies=None):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    body = urllib.parse.urlencode(data).encode("utf-8") if data else None
    headers = {"User-Agent": UA, "Referer": BASE + "/", "Accept": "*/*"}
    if cookies:
        headers["Cookie"] = cookie_header(cookies)
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    request = urllib.request.Request(url, data=body, headers=headers,
                                     method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:200].decode("utf-8", "replace")
        if exc.code == 403:
            raise NeteaseError("HTTP 403（多为 Cookie 不完整或已过期）：%s" % detail)
        raise NeteaseError("HTTP %s %s：%s" % (exc.code, path, detail))
    except urllib.error.URLError as exc:
        raise NeteaseError("连不上 %s：%s" % (BASE, exc.reason))
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise NeteaseError("%s 返回的不是 JSON（前 120 字节：%r）" % (path, raw[:120]))


def load_cookies(arg=None):
    raw = arg or os.environ.get("NETEASE_COOKIE", "")
    if not raw and os.path.exists(DEFAULT_COOKIE_FILE):
        with open(DEFAULT_COOKIE_FILE, encoding="utf-8") as fh:
            raw = fh.read()
    cookies = parse_cookie(raw)
    if not cookies.get("MUSIC_U"):
        raise NeteaseError(
            "没有可用的 MUSIC_U。把整串 Cookie 存进 %s（一行）、或设环境变量 "
            "NETEASE_COOKIE、或用 --cookie 传入。" % DEFAULT_COOKIE_FILE)
    return cookies


def me(cookies):
    payload = _request("/api/nuser/account/get", cookies=cookies)
    return (payload or {}).get("profile"), (payload or {}).get("account")


SEARCH_PATHS = ("/api/search/get", "/api/cloudsearch/pc", "/api/search/get/web")


def search(keyword, limit=SEARCH_LIMIT, cookies=None):
    params = {"s": keyword, "type": 1, "limit": limit, "offset": 0}
    payload = None
    for path in SEARCH_PATHS:
        payload = _request(path, params, cookies=cookies)
        message = str((payload or {}).get("msg") or "")
        if (payload or {}).get("code") in (405, -462) or "操作频繁" in message:
            payload = None
            continue
        if (payload or {}).get("result") is not None:
            break
    if payload is None:
        raise NeteaseError("搜索接口限流或暂不可用：请稍后再试或降低请求频率")
    songs = ((payload or {}).get("result") or {}).get("songs") or []
    hits = []
    for song in songs:
        hits.append({
            "id": song.get("id"),
            "name": song.get("name") or "",
            "artists": [a.get("name") or "" for a in (song.get("artists") or [])],
            "duration_ms": song.get("duration") or 0,
            "fee": song.get("fee"),
            "album": (song.get("album") or {}).get("name") or "",
            "status": song.get("status"),
        })
    return hits


def song_details(ids):
    ids = [int(i) for i in ids if str(i).isdigit()]
    if not ids:
        return {}
    payload = _request("/api/song/detail",
                       {"ids": json.dumps(ids, separators=(",", ":"))})
    out = {}
    for song in (payload or {}).get("songs") or []:
        out[song.get("id")] = song
    return out


def my_playlists(uid, cookies):
    payload = _request("/api/user/playlist",
                       {"uid": uid, "limit": 1000, "offset": 0}, cookies=cookies)
    return (payload or {}).get("playlist") or []


def create_playlist(name, cookies, description="", privacy=0):
    payload = _request("/api/playlist/create",
                       data={"name": name, "tags": "", "description": description,
                             "privacy": privacy, "type": "NORMAL",
                             "csrf_token": csrf_of(cookies)},
                       cookies=cookies)
    if (payload or {}).get("code") != 200:
        raise NeteaseError("建歌单被拒：%s" % (payload,))
    playlist = (payload or {}).get("playlist") or {}
    pid = (payload or {}).get("id") or playlist.get("id")
    if not pid:
        raise NeteaseError("建歌单返回里没有 id：%s" % (payload,))
    return pid


def add_tracks(pid, track_ids, cookies, op="add"):
    track_ids = [int(i) for i in track_ids if str(i).isdigit()]
    if not track_ids:
        return {"code": 200, "added": 0}
    payload = _request("/api/playlist/manipulate/tracks",
                       data={"pid": pid,
                             "trackIds": json.dumps(track_ids, separators=(",", ":")),
                             "op": op, "csrf_token": csrf_of(cookies)},
                       cookies=cookies)
    return payload or {}


# ---------- 子命令 ----------

def cmd_doctor(args):
    cookies = load_cookies(args.cookie)
    print("Cookie 键：%d 个，MUSIC_U %s，__csrf %s" % (
        len(cookies), "有" if cookies.get("MUSIC_U") else "缺",
        "有" if csrf_of(cookies) else "缺"))
    if not csrf_of(cookies):
        print("  ! 缺 __csrf：建歌单/加曲大概率 403，请复制整串 Cookie")
    profile, account = me(cookies)
    if not profile:
        print("登录态：无效（接口通了，但账号没登录）")
        return 1
    uid = profile.get("userId")
    print("登录态：%s（uid=%s）" % (profile.get("nickname"), uid))
    playlists = my_playlists(uid, cookies)
    print("我的歌单：%d 个" % len(playlists))
    for item in playlists[:5]:
        print("  pid=%-12s %-28s %s 首" % (
            item.get("id"), (item.get("name") or "")[:26], item.get("trackCount")))
    hits = search("Time Hans Zimmer", limit=1)
    print("搜索接口：%s" % ("通，命中 %s" % hits[0]["name"] if hits else "通，但没结果"))
    print("写通道：%s" % ("跳过（--no-probe）" if args.no_probe else _probe_write(cookies)))
    return 0


def _probe_write(cookies):
    """用必然失败的 pid=0 探一下 POST 通道，不改动任何东西。"""
    try:
        payload = _request("/api/playlist/manipulate/tracks",
                           data={"pid": 0, "trackIds": "[]", "op": "add",
                                 "csrf_token": csrf_of(cookies)},
                           cookies=cookies)
    except NeteaseError as exc:
        return "不通（%s）" % exc
    code = (payload or {}).get("code")
    if code in (400, 404, 405, 200, 302):
        return "通（探测返回 code=%s，属预期的参数错误）" % code
    return "可疑（code=%s，可能 Cookie 权限不足）" % code


def cmd_search(args):
    hits = search(args.keyword, limit=args.limit)
    if not hits:
        print("没搜到：%s" % args.keyword)
        return 1
    print("%-12s %-32s %-24s %6s %4s" % ("id", "歌名", "歌手", "时长", "fee"))
    for hit in hits:
        print("%-12s %-32s %-24s %5.0fs %4s" % (
            hit["id"], hit["name"][:30], "/".join(hit["artists"])[:22],
            hit["duration_ms"] / 1000.0, hit["fee"]))
    return 0


def row_from_resolution(row, hit, score):
    name, artist = row_query(row)
    return {
        "stratum": row.get("stratum", ""),
        "query": name,
        "artist": artist,
        "song_id": hit["id"] if hit else "",
        "name": hit["name"] if hit else "",
        "artists": "/".join(hit["artists"]) if hit else "",
        "duration_s": ("%.0f" % (hit["duration_ms"] / 1000.0)) if hit else "",
        "fee": hit["fee"] if hit else "",
        "album": hit["album"] if hit else "",
        "match": "%.2f" % score if hit else "0.00",
        "status": status_of(score) if hit else "missing",
    }


def cmd_resolve(args):
    rows = read_rows(args.input)
    out_rows, counts = [], {"ok": 0, "ambiguous": 0, "missing": 0}
    for index, row in enumerate(rows, 1):
        name, artist = row_query(row)
        if not name:
            continue
        query = ("%s %s" % (name, artist)).strip()
        hits = search(query, limit=args.limit)
        hit, score = best_match(name, artist, hits)
        if hit and score < RESOLVE_MIN_SCORE:
            hit, score = None, 0.0
        out_rows.append(row_from_resolution(row, hit, score))
        counts[out_rows[-1]["status"]] += 1
        if out_rows[-1]["status"] != "ok" and hit is not None:
            print("  ? %s / %s → 最高分 %.2f：%s / %s" % (
                name, artist, score, hit["name"], "/".join(hit["artists"])))
        elif hit is None:
            print("  ! %s / %s → 没搜到" % (name, artist))
        if index < len(rows) and args.delay:
            time.sleep(args.delay)
    with open(args.out, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(RESOLVED_FIELDS))
        writer.writeheader()
        writer.writerows(out_rows)
    print("解析 %d 条：ok %d / 待确认 %d / 没搜到 %d → %s" % (
        len(out_rows), counts["ok"], counts["ambiguous"], counts["missing"], args.out))
    if counts["ambiguous"] or counts["missing"]:
        print("待确认与没搜到的行不会进歌单；改完 query/artist 再跑一次 resolve。")
    return 0 if counts["ok"] else 1


def cmd_export(args):
    rows = read_rows(args.input)
    only_ok = not args.all_rows
    if args.format == "txt":
        lines = export_lines(rows, only_ok=only_ok, artist_first=args.artist_first)
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            fh.write("\n".join(lines) + ("\n" if lines else ""))
        print("导出 %d 行 → %s" % (len(lines), args.out))
    else:
        items = export_rows(rows, only_ok=only_ok)
        with open(args.out, "w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=["歌曲", "歌手"])
            writer.writeheader()
            writer.writerows(items)
        print("导出 %d 行 → %s" % (len(items), args.out))
    print("在客户端「我的音乐 → 导入歌单」里选「从文件/从文本」，指向这个文件。")
    print("平台自己匹配：条数多时容易失败，建议一次不超过 100 首。")
    return 0


def _plan_track_ids(rows, args):
    track_ids, skipped = [], []
    for row in rows:
        status = (row.get("status") or "").strip()
        song_id = (row.get("song_id") or "").strip()
        if status == "ok" and song_id.isdigit():
            track_ids.append(int(song_id))
        else:
            skipped.append(row)
    return track_ids, skipped


def cmd_push(args):
    rows = read_rows(args.input)
    track_ids, skipped = _plan_track_ids(rows, args)
    if args.limit:
        track_ids = track_ids[:args.limit]
    if not track_ids:
        print("没有可加曲目：先跑 resolve，把 status=ok 的行补齐。")
        return 1
    print("计划：歌单「%s」，加入 %d 首，跳过 %d 行（非 ok）" % (
        args.playlist, len(track_ids), len(skipped)))
    for row in skipped[:10]:
        print("  跳过 %s / %s（%s）" % (
            row.get("query", ""), row.get("artist", ""), row.get("status", "?")))
    if not args.yes:
        print("这是预览。加 --yes 才会真的建歌单并写入你的账号。")
        return 0
    cookies = load_cookies(args.cookie)
    profile, _ = me(cookies)
    if not profile:
        raise NeteaseError("登录态无效，先跑 doctor")
    uid = profile.get("userId")
    pid = None
    if args.reuse:
        for item in my_playlists(uid, cookies):
            if (item.get("name") or "").strip() == args.playlist.strip():
                pid = item.get("id")
                print("复用已有歌单 pid=%s（当前 %s 首）" % (pid, item.get("trackCount")))
                break
    if pid is None:
        pid = create_playlist(args.playlist, cookies, description=args.description)
        print("已建歌单 pid=%s" % pid)
    added = 0
    for chunk in chunks(track_ids, args.batch):
        payload = add_tracks(pid, chunk, cookies)
        code = payload.get("code")
        if code != 200:
            print("  批量加曲返回 code=%s：%s" % (code, payload))
            break
        added += len(chunk)
        print("  已加入 %d/%d" % (added, len(track_ids)))
        if args.delay:
            time.sleep(args.delay)
    print("完成：%d 首进了「%s」（pid=%s）。" % (added, args.playlist, pid))
    print("下一步：客户端里打开这个歌单 → 全选 → 下载，然后把下载目录交给分析工具。")
    return 0


def cmd_lists(args):
    cookies = load_cookies(args.cookie)
    profile, _ = me(cookies)
    if not profile:
        raise NeteaseError("登录态无效，先跑 doctor")
    for item in my_playlists(profile.get("userId"), cookies):
        print("pid=%-12s %-30s %5s 首  创建者=%s" % (
            item.get("id"), (item.get("name") or "")[:28],
            item.get("trackCount"), item.get("creator", {}).get("nickname", "")))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="把候选清单搬进网易云歌单（建歌单 + 批量加曲），供客户端批量下载。")
    parser.add_argument("--cookie", help="整串 Cookie；不传则读环境变量或 data/corpus/.netease_cookie")
    sub = parser.add_subparsers(dest="command", required=True)

    doctor = sub.add_parser("doctor", help="检查 Cookie 与四个接口是否可用")
    doctor.add_argument("--no-probe", action="store_true", help="跳过写通道探测")
    doctor.set_defaults(func=cmd_doctor)

    find = sub.add_parser("search", help="按关键词搜歌，看 song id")
    find.add_argument("keyword")
    find.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    find.set_defaults(func=cmd_search)

    resolve = sub.add_parser("resolve", help="候选清单 → song id（低分标注出来）")
    resolve.add_argument("input")
    resolve.add_argument("--out", required=True)
    resolve.add_argument("--limit", type=int, default=SEARCH_LIMIT)
    resolve.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    resolve.set_defaults(func=cmd_resolve)

    push = sub.add_parser("push", help="建/复用歌单并批量加曲（默认只预览）")
    push.add_argument("input")
    push.add_argument("--playlist", required=True)
    push.add_argument("--description", default="mood 校准语料")
    push.add_argument("--batch", type=int, default=ADD_BATCH)
    push.add_argument("--limit", type=int, default=0, help="只推前 N 首，便于先试水")
    push.add_argument("--reuse", action="store_true", help="同名歌单已存在时复用，不新建")
    push.add_argument("--yes", action="store_true", help="确认写入账号")
    push.add_argument("--delay", type=float, default=DEFAULT_DELAY)
    push.set_defaults(func=cmd_push)

    lists = sub.add_parser("lists", help="列出我的歌单与 pid")
    lists.set_defaults(func=cmd_lists)

    export = sub.add_parser("export", help="导出官方「导入歌单」用的文本/CSV（API 写不进去时走这条）")
    export.add_argument("input")
    export.add_argument("--out", required=True)
    export.add_argument("--format", choices=("txt", "csv"), default="txt")
    export.add_argument("--all", dest="all_rows", action="store_true",
                        help="连 ambiguous/missing 也导出")
    export.add_argument("--artist-first", action="store_true", help="写成「歌手 - 歌名」")
    export.set_defaults(func=cmd_export)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except NeteaseError as exc:
        print("错误：%s" % exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
