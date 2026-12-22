#!/usr/bin/env python3
"""用同标签未使用候选替换 MTG-Jamendo 下载失败的曲目。"""

import argparse
import collections
import csv
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from tools.dev import mtg_jamendo as base  # noqa: E402


def load_manifest(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def plan_repair(rows, tracks, max_per_artist=3):
    """按标签统计缺口，并准备未使用且带许可的候选池。"""
    target = collections.Counter()
    ok = collections.Counter()
    failed_slots = collections.defaultdict(list)
    used = set()
    artist_counts = collections.Counter()
    for index, row in enumerate(rows):
        tag = row.get("target_tag", "")
        track_id = row.get("track_id", "")
        target[tag] += 1
        used.add(track_id)
        if row.get("status") in ("downloaded", "exists"):
            ok[tag] += 1
            artist_counts[row.get("artist_id", "")] += 1
        else:
            failed_slots[tag].append(index)
    pools = collections.defaultdict(list)
    for track in sorted(tracks, key=lambda item: item.get("track_id", "")):
        if not track.get("license") or track.get("track_id") in used:
            continue
        for tag in track.get("tags", []):
            if tag in target:
                pools[tag].append(track)
    gaps = {tag: max(0, target[tag] - ok[tag]) for tag in target}
    return {
        "target": target, "ok": ok, "gaps": gaps,
        "failed_slots": failed_slots, "pools": pools,
        "artist_counts": artist_counts,
    }


def take_candidates(tag, gap, pool, pointer, used, artist_counts, max_per_artist):
    chosen = []
    index = pointer
    while index < len(pool) and len(chosen) < gap:
        track = pool[index]
        index += 1
        if track.get("track_id") in used:
            continue
        artist = track.get("artist_id", "")
        if artist_counts[artist] >= max_per_artist:
            continue
        used.add(track.get("track_id"))
        artist_counts[artist] += 1
        row = dict(track)
        row["target_tag"] = tag
        chosen.append(row)
    return chosen, index


def repair_progress_line(replaced, initial_gaps, failed_attempts, elapsed, round_index, current):
    percent = 100.0 * replaced / initial_gaps if initial_gaps else 100.0
    remaining = max(0, initial_gaps - replaced)
    eta = (elapsed / replaced) * remaining if replaced else 0.0
    return ("[修复 %d/%d] %5.1f%% | 成功替换 %d | 候选失败 %d | 剩余缺口 %d | "
            "第 %d 轮 | 已用 %s | 预计剩余 %s | %s" % (
                replaced, initial_gaps, percent, replaced, failed_attempts, remaining,
                round_index, base._format_duration(elapsed), base._format_duration(eta),
                current))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="用同标签未使用候选替换 MTG-Jamendo 下载失败曲目。")
    parser.add_argument("--dir", default=os.path.join(
        base.ROOT, "data", "open_datasets", "mtg_jamendo_audio"),
        help="下载目录（含 manifest.csv）")
    parser.add_argument("--manifest", default=None,
                        help="manifest 路径（默认 <dir>/manifest.csv）")
    parser.add_argument("--meta-dir", default=os.path.join(
        base.ROOT, "data", "open_datasets", "mtg_jamendo_meta"),
        help="元数据缓存目录")
    parser.add_argument("--metadata", choices=("moodtheme", "full"), default="moodtheme",
                        help="与生成 manifest 时一致：moodtheme=单一标签；full=完整多标签")
    parser.add_argument("--tag-prefix", default="mood/theme---",
                        help="只使用该前缀的标签；full 下传空字符串可用全部标签")
    parser.add_argument("--min-tags", type=int, default=1,
                        help="每首候选曲目至少要求的标签数（full 多标签建议 2）")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--delay", type=float, default=0.3)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--meta-timeout", type=float, default=180.0)
    parser.add_argument("--retries", type=int, default=2)
    parser.add_argument("--min-bytes", type=int, default=20000)
    parser.add_argument("--max-per-artist", type=int, default=3)
    parser.add_argument("--max-rounds", type=int, default=8)
    parser.add_argument("--log", default=None,
                        help="日志路径（默认 <dir>/repair.log；传 - 关闭）")
    parser.add_argument("--dry-run", action="store_true",
                        help="只报告缺口和可用候选数，不下载、不改 manifest")
    args = parser.parse_args(argv)

    manifest_path = args.manifest or os.path.join(args.dir, "manifest.csv")
    if not os.path.isfile(manifest_path):
        sys.stderr.write("manifest 不存在：%s\n" % manifest_path)
        return 2
    try:
        rows = load_manifest(manifest_path)
        meta_key = "full" if args.metadata == "full" else "mood"
        paths = base.load_meta_files(args.meta_dir, timeout=args.meta_timeout,
                                     keys=(meta_key, "meta", "licenses"))
        if not paths.get(meta_key):
            sys.stderr.write("%s 元数据不可用。\n" % meta_key)
            return 2
        tracks = base.load_tracks(paths[meta_key], paths.get("meta"), paths.get("licenses"),
                                  min_duration=30.0,
                                  tag_prefix=args.tag_prefix or None,
                                  min_tags=args.min_tags)
    except (OSError, ValueError) as exc:
        sys.stderr.write("读取元数据或 manifest 失败：%s\n" % exc)
        return 2
    plan = plan_repair(rows, tracks, max_per_artist=args.max_per_artist)
    gaps = dict(plan["gaps"])
    if args.dry_run:
        print("manifest=%s 总曲目=%d 成功=%d 缺口=%d" % (
            manifest_path, len(rows), sum(plan["ok"].values()), sum(gaps.values())))
        for tag in sorted(gaps):
            if gaps[tag] <= 0:
                continue
            print("%s: gap=%d available=%d" % (
                tag.replace("mood/theme---", ""), gaps[tag], len(plan["pools"].get(tag, []))))
        return 0

    total = len(rows)
    log_path = None if args.log == "-" else (args.log or os.path.join(args.dir, "repair.log"))
    log_handle = open(log_path, "a", encoding="utf-8", newline="\n") if log_path else None
    tty = sys.stderr.isatty()
    used = {row.get("track_id", "") for row in rows}
    artist_counts = plan["artist_counts"]
    pools = plan["pools"]
    failed_slots = plan["failed_slots"]
    pointers = {tag: 0 for tag in gaps}
    workers = max(1, int(args.workers))
    replaced = 0
    failed_replacements = 0
    initial_gaps = sum(gaps.values())
    started = time.time()
    try:
        base._log_line(log_handle, "INFO", "repair start manifest=%s workers=%s gaps=%d" % (
            manifest_path, workers, initial_gaps))
        for round_index in range(1, max(1, args.max_rounds) + 1):
            batch = []
            for tag in sorted(gaps):
                if gaps[tag] <= 0:
                    continue
                chosen, pointers[tag] = take_candidates(
                    tag, gaps[tag], pools.get(tag, []), pointers.get(tag, 0),
                    used, artist_counts, args.max_per_artist)
                batch.extend(chosen)
            if not batch:
                break
            print("修复第 %d 轮：待下载 %d 首（剩余缺口 %d）" % (
                round_index, len(batch), sum(gaps.values())))
            if tty:
                sys.stderr.write("\n")
            sys.stderr.flush()
            executor = ThreadPoolExecutor(max_workers=workers)
            futures = {}
            for row in batch:
                futures[executor.submit(
                    base._download_task, row, args.dir, args.timeout,
                    args.min_bytes, args.retries, args.delay)] = row
            processed = 0
            for future in as_completed(futures):
                row = futures[future]
                tag = row["target_tag"]
                try:
                    status, audio_path, error, attempts = future.result()
                except Exception as exc:
                    status, audio_path, error, attempts = "failed", "", str(exc), 0
                processed += 1
                if status in ("downloaded", "exists"):
                    slots = failed_slots.get(tag, [])
                    if slots:
                        slot = slots.pop(0)
                        new_row = base._manifest_row(row, status=status,
                                                     audio_path=audio_path)
                        rows[slot] = new_row
                    else:
                        rows.append(base._manifest_row(row, status=status,
                                                      audio_path=audio_path))
                    plan["ok"][tag] += 1
                    replaced += 1
                    base._log_line(log_handle, "INFO", "round=%d %s %s -> %s" % (
                        round_index, status, row["track_id"], audio_path))
                else:
                    artist_counts[row.get("artist_id", "")] = max(
                        0, artist_counts[row.get("artist_id", "")] - 1)
                    failed_replacements += 1
                    base._log_line(log_handle, "WARN", "round=%d failed %s %s" % (
                        round_index, row["track_id"], error))
                    if tty:
                        sys.stderr.write("\n")
                    sys.stderr.write("  ! 候选失败 %s：%s\n" % (row["track_id"], error))
                    sys.stderr.flush()
                if processed % 10 == 0 or processed == len(batch):
                    base.write_manifest(manifest_path, rows)
                current = ("%s - %s" % (
                    row.get("artist") or "unknown",
                    row.get("title") or row["track_id"]))[:60]
                base._emit(repair_progress_line(
                    replaced, initial_gaps, failed_replacements,
                    time.time() - started, round_index, current), tty)
            executor.shutdown(wait=True)
            if tty:
                sys.stderr.write("\n")
                sys.stderr.flush()
            gaps = {tag: max(0, capacity - plan["ok"].get(tag, 0))
                    for tag, capacity in plan["target"].items()}
            print("第 %d 轮结束：已替换 %d，剩余缺口 %d（候选失败 %d）" % (
                round_index, replaced, sum(gaps.values()), failed_replacements))
            base._log_line(log_handle, "INFO", "round=%d done replaced=%d gaps=%d" % (
                round_index, replaced, sum(gaps.values())))
            if not any(gaps.values()):
                break
        base.write_manifest(manifest_path, rows)
        remaining = sum(1 for row in rows if row.get("status") not in ("downloaded", "exists"))
        print("修复完成：成功 %d，剩余失败 %d，成功总数 %d" % (
            replaced, remaining, total - remaining))
        remaining_tags = sorted((tag.replace("mood/theme---", ""), gaps[tag])
                                for tag in gaps if gaps[tag] > 0)
        if remaining_tags:
            print("仍有缺口的标签：%s" % "、".join(
                "%s %d" % item for item in remaining_tags))
        base._log_line(log_handle, "INFO", "repair done replaced=%d remaining=%d" % (
            replaced, remaining))
        return 0 if remaining == 0 else 1
    except KeyboardInterrupt:
        if tty:
            sys.stderr.write("\n")
        base.write_manifest(manifest_path, rows)
        base._log_line(log_handle, "WARN", "repair interrupted")
        sys.stderr.write("修复已中断；manifest 已保存。\n")
        return 130
    finally:
        if log_handle is not None:
            log_handle.close()


if __name__ == "__main__":
    sys.exit(main())
