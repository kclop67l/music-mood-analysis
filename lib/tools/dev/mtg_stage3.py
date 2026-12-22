"""MTG 阶段 3：自动分段 + --whole 对账容差复现（小样本）。"""

import argparse
import collections
import csv
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_AUDIT = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audit")
TOLERANCES = {"valence": 0.30, "arousal": 0.18, "energy": 0.10}
OLD_REFERENCE = {"passed": 14, "total": 20, "rate": 0.70}


def _atomic_json(path, payload):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def load_success(audit_dir):
    rows = []
    with open(os.path.join(audit_dir, "master.csv"), encoding="utf-8-sig",
              newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") != "success":
                continue
            try:
                duration = float(row.get("duration") or 0.0)
            except ValueError:
                duration = 0.0
            rows.append({
                "track_id": row["track_id"],
                "artist_id": row.get("artist_id", ""),
                "title": row.get("title", ""),
                "artist": row.get("artist", ""),
                "single_target": (row.get("single_target") or "").strip(),
                "tags": [tag for tag in (row.get("all_mood_tags") or "").split("|") if tag],
                "duration": duration,
                "audio_path": row.get("audio_path", ""),
                "sources": row.get("sources", ""),
            })
    return rows


def _hash_key(value, seed):
    return hashlib.sha1(("%s|%s" % (seed, value)).encode("utf-8")).hexdigest()


def _pick_diverse(rows, limit, seed, used, reasons, reason):
    chosen = []
    by_tag = collections.defaultdict(list)
    for row in rows:
        if row["track_id"] in used:
            continue
        by_tag[row["single_target"] or "_untagged"].append(row)
    for tag in sorted(by_tag):
        by_tag[tag].sort(key=lambda row: _hash_key(row["track_id"], seed))
    tags = sorted(by_tag)
    cursor = {tag: 0 for tag in tags}
    while len(chosen) < limit and tags:
        progressed = False
        for tag in tags:
            items = by_tag[tag]
            if cursor[tag] >= len(items):
                continue
            row = items[cursor[tag]]
            cursor[tag] += 1
            if row["track_id"] in used:
                continue
            used.add(row["track_id"])
            reasons.setdefault(row["track_id"], []).append(reason)
            chosen.append(row)
            progressed = True
            if len(chosen) >= limit:
                break
        if not progressed:
            break
    return chosen


def select_sample(rows, size=36, seed=42):
    used = set()
    reasons = {}
    short = sorted([row for row in rows if 0 < row["duration"] < 60],
                   key=lambda row: _hash_key(row["track_id"], seed))
    chosen = _pick_diverse(short, 4, seed, used, reasons, "short_lt_60")
    long_rows = sorted([row for row in rows if row["duration"] > 600],
                       key=lambda row: _hash_key(row["track_id"], seed))
    chosen += _pick_diverse(long_rows, 6, seed, used, reasons, "long_gt_600")
    cross = sorted([
        row for row in rows
        if len(row["tags"]) >= 3 or ("single" in row["sources"] and "multi" in row["sources"])
    ], key=lambda row: _hash_key(row["track_id"], seed))
    chosen += _pick_diverse(cross, 6, seed, used, reasons, "multi_or_overlap")
    remaining = size - len(chosen)
    if remaining > 0:
        base = [row for row in rows if row["track_id"] not in used]
        chosen += _pick_diverse(base, remaining, seed, used, reasons, "tag_stratified")
    for row in chosen:
        row["strata"] = reasons.get(row["track_id"], [])
    return chosen[:size]


def write_sample(rows, path):
    fields = ["track_id", "artist_id", "title", "artist", "single_target",
              "tags", "duration", "audio_path", "sources", "strata"]
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            out = dict(row)
            out["tags"] = "|".join(row["tags"])
            out["strata"] = "|".join(row["strata"])
            writer.writerow(out)


def _run(command, log_path):
    with open(log_path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("$ %s\n" % " ".join(command))
        handle.flush()
        process = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8", errors="replace")
        handle.write(process.stdout or "")
        handle.write("\n[exit %d]\n" % process.returncode)
        handle.flush()
    return process.returncode, process.stdout or ""


def run_track(row, out_dir, no_metadata=False):
    track_id = row["track_id"]
    track_dir = os.path.join(out_dir, "tracks", track_id)
    os.makedirs(track_dir, exist_ok=True)
    draft = os.path.join(track_dir, "draft.txt")
    result = os.path.join(track_dir, "result.json")
    log = os.path.join(track_dir, "run.log")
    if os.path.isfile(result):
        try:
            with open(result, encoding="utf-8") as handle:
                data = json.load(handle)
            if data.get("reconcile"):
                return data
        except (OSError, ValueError):
            pass
    if not os.path.isfile(draft):
        command = [sys.executable, os.path.join(ROOT, "lib", "tools", "auto_sections.py"),
                   row["audio_path"], "--out", draft]
        if no_metadata:
            command.extend(["--no-bpm", "--no-key"])
        code, _text = _run(command, log)
        if code != 0:
            raise RuntimeError("auto_sections exit %d" % code)
    command = [sys.executable, os.path.join(ROOT, "lib", "main.py"),
               row["audio_path"], "--struct", draft, "--whole", "--out", result]
    code, _text = _run(command, log)
    if code != 0:
        raise RuntimeError("sections --whole exit %d" % code)
    with open(result, encoding="utf-8") as handle:
        return json.load(handle)


def summarize(rows, results, tolerances):
    records = []
    for row in rows:
        result = results.get(row["track_id"])
        if not result or not result.get("reconcile"):
            continue
        delta = result["reconcile"]["delta"]
        absolute = {key: abs(float(delta.get(key, 0.0)))
                    for key in ("valence", "arousal", "energy")}
        axis_pass = {key: absolute[key] <= tolerances[key]
                     for key in ("valence", "arousal", "energy")}
        records.append({
            "track_id": row["track_id"],
            "title": row["title"],
            "single_target": row["single_target"],
            "duration": row["duration"],
            "strata": row.get("strata", []),
            "sections": result.get("section_count"),
            "delta": delta,
            "abs_delta": absolute,
            "axis_pass": axis_pass,
            "pass_all": all(axis_pass.values()),
            "reconcile_agreement": result["reconcile"].get("agreement"),
        })
    if not records:
        return {"completed": 0}
    axis = {}
    for key in ("valence", "arousal", "energy"):
        values = [record["abs_delta"][key] for record in records]
        axis[key] = {
            "passed": sum(1 for record in records if record["axis_pass"][key]),
            "mean_abs": round(statistics.mean(values), 4),
            "median_abs": round(statistics.median(values), 4),
            "max_abs": round(max(values), 4),
        }
    strata = {}
    for name in ("short_lt_60", "long_gt_600", "multi_or_overlap", "tag_stratified"):
        subset = [record for record in records if name in record["strata"]]
        if subset:
            strata[name] = {
                "n": len(subset),
                "passed": sum(1 for record in subset if record["pass_all"]),
                "rate": round(sum(1 for record in subset if record["pass_all"]) / len(subset), 4),
            }
    return {
        "completed": len(records),
        "pass_all": sum(1 for record in records if record["pass_all"]),
        "pass_rate": round(sum(1 for record in records if record["pass_all"]) / len(records), 4),
        "axis": axis,
        "strata": strata,
        "records": records,
    }


def _write_report(path, payload):
    summary = payload["summary"]
    lines = ["MTG 阶段 3：自动分段 + --whole 对账容差复现", ""]
    lines.append("样本：%d；完成：%d；失败：%d" % (
        payload["params"]["sample_size"], summary.get("completed", 0),
        len(payload.get("failures", []))))
    lines.append("容差：效价 %.2f / 唤醒 %.2f / 能量 %.2f" % (
        payload["tolerances"]["valence"], payload["tolerances"]["arousal"],
        payload["tolerances"]["energy"]))
    lines.append("旧参考：14/20 = 70.0%")
    lines.append("本次通过：%s/%s = %.1f%%" % (
        summary.get("pass_all", 0), summary.get("completed", 0),
        summary.get("pass_rate", 0.0) * 100.0))
    for key in ("valence", "arousal", "energy"):
        item = summary.get("axis", {}).get(key, {})
        lines.append("  %s: pass=%s mean_abs=%s median_abs=%s max_abs=%s" % (
            key, item.get("passed"), item.get("mean_abs"),
            item.get("median_abs"), item.get("max_abs")))
    lines.append("")
    lines.append("分层：")
    for name, item in sorted((summary.get("strata") or {}).items()):
        lines.append("  %s: %s/%s (%s)" % (
            name, item["passed"], item["n"], item["rate"]))
    if payload.get("failures"):
        lines.append("")
        lines.append("失败：")
        for failure in payload["failures"]:
            lines.append("  %s: %s" % (failure["track_id"], failure["error"]))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTG 阶段 3：自动分段 + 整首对账容差复现")
    parser.add_argument("--audit", default=DEFAULT_AUDIT)
    parser.add_argument("--out", default=DEFAULT_AUDIT)
    parser.add_argument("--sample-size", type=int, default=36)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--no-metadata", action="store_true",
                        help="自动分段不附加 BPM/key（减少运行时间，口径会变化）")
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    rows = load_success(args.audit)
    sample = select_sample(rows, size=args.sample_size, seed=args.seed)
    sample_path = os.path.join(args.out, "stage3_sample.csv")
    write_sample(sample, sample_path)
    sys.stderr.write("阶段3 样本：%d 首 -> %s\n" % (len(sample), sample_path))
    if args.prepare_only:
        return 0
    results = {}
    failures = []
    started = time.time()
    for index, row in enumerate(sample, 1):
        try:
            result = run_track(row, args.out, no_metadata=args.no_metadata)
            results[row["track_id"]] = result
            status = "ok"
        except Exception as exc:
            failures.append({"track_id": row["track_id"], "error": str(exc)})
            status = "FAILED: %s" % exc
        sys.stderr.write("[%d/%d] %s %s\n" % (
            index, len(sample), row["track_id"], status))
        sys.stderr.flush()
    summary = summarize(sample, results, TOLERANCES)
    payload = {
        "kind": "mtg-stage3",
        "version": __version__,
        "params": {
            "audit": os.path.abspath(args.audit),
            "sample_size": len(sample),
            "seed": args.seed,
            "no_metadata": bool(args.no_metadata),
            "elapsed_seconds": round(time.time() - started, 1),
        },
        "tolerances": TOLERANCES,
        "old_reference": OLD_REFERENCE,
        "summary": summary,
        "failures": failures,
    }
    _atomic_json(os.path.join(args.out, "stage3_results.json"), payload)
    _write_report(os.path.join(args.out, "stage3_report.txt"), payload)
    sys.stderr.write("阶段3 完成：passed=%s/%s failures=%d\n" % (
        summary.get("pass_all", 0), summary.get("completed", 0), len(failures)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
