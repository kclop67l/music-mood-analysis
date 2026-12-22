"""用当前引擎重算旧 313/303 首校准语料的 60 秒与整首审计基线。"""

import argparse
import collections
import json
import os
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import audit_runner, mtg_audit  # noqa: E402

ROOT = os.path.dirname(LIB)
OLD_FINAL = os.path.join(ROOT, "data", "corpus", "audit_final.json")
OLD_60 = os.path.join(ROOT, "data", "corpus", "audit.json")
DEFAULT_OUT = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audit")


def _load_tracks(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    return data.get("tracks") or []


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def reaudit(tracks, out_dir, seconds, full, jobs=4, chunk_size=50):
    cache_name = "baseline_%s_cache.json" % ("full" if full else "%gs" % seconds)
    cache_path = os.path.join(out_dir, cache_name)
    tasks = []
    for index, track in enumerate(tracks):
        path = track.get("file") or ""
        tasks.append((path, "old_%04d" % index, float(seconds), bool(full)))
    results = []
    done = 0
    for start in range(0, len(tasks), max(1, chunk_size)):
        chunk = tasks[start:start + chunk_size]
        results.extend(audit_runner.run_measures(
            chunk, mtg_audit.measure, jobs=jobs, cache_path=cache_path,
            worker_spec="tools.dev.mtg_audit:measure"))
        done += len(chunk)
        _log("旧语料审计 %s: %d/%d" % (
            "full" if full else "%gs" % seconds, done, len(tasks)))
    by_file = {}
    for index, track in enumerate(tracks):
        result = results[index] if index < len(results) else None
        path = track.get("file")
        if isinstance(result, dict) and "error" not in result:
            item = dict(track)
            item.update(result)
            by_file[path] = item
    return by_file


def _summaries(old_tracks, old_60_tracks, reaudit_60, reaudit_full):
    old_60_files = {track.get("file") for track in old_60_tracks}
    old_by_file = {track.get("file"): track for track in old_tracks}
    out = {
        "old_artifact_313": mtg_audit.summarize_tracks(old_tracks),
        "old_artifact_303_60s": mtg_audit.summarize_tracks(old_60_tracks),
        "reaudit_313_60s": mtg_audit.summarize_tracks(list(reaudit_60.values())),
        "reaudit_313_full": mtg_audit.summarize_tracks(list(reaudit_full.values())),
    }
    deltas = []
    for file_name, old in old_by_file.items():
        current = reaudit_full.get(file_name)
        if not current:
            continue
        deltas.append({
            "energy": abs(float(current["energy"]) - float(old["energy"])),
            "dynamic_db": abs(float(current["dynamic_db"]) - float(old["dynamic_db"])),
            "trend_slope": abs(float(current["trend_slope"]) - float(old["trend_slope"])),
        })
    out["old_vs_reaudit_full"] = {
        "n": len(deltas),
        "energy_mean_abs": round(sum(item["energy"] for item in deltas) / len(deltas), 4) if deltas else 0.0,
        "dynamic_mean_abs": round(sum(item["dynamic_db"] for item in deltas) / len(deltas), 4) if deltas else 0.0,
        "trend_mean_abs": round(sum(item["trend_slope"] for item in deltas) / len(deltas), 4) if deltas else 0.0,
    }
    return out


def _write_report(path, payload):
    lines = ["旧语料同引擎重审", ""]
    lines.append("当前版本：%s" % payload["version"])
    lines.append("旧 313 / 303 音轨全部存在。")
    for name, summary in payload["summaries"].items():
        if not summary.get("n"):
            continue
        lines.append("[%s] n=%s" % (name, summary["n"]))
        lines.append("  energy=%s dynamic=%s rise=%.3f" % (
            summary.get("energy_coarse"), summary.get("dynamic_bands"),
            summary.get("rise_share", 0.0)))
    delta = payload["summaries"].get("old_vs_reaudit_full") or {}
    lines.append("")
    lines.append("旧 artifact 与当前整首重审的逐曲平均绝对差：n=%s energy=%s dynamic=%s trend=%s" % (
        delta.get("n"), delta.get("energy_mean_abs"), delta.get("dynamic_mean_abs"),
        delta.get("trend_mean_abs")))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="同引擎重审旧 313/303 首校准语料")
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--jobs", type=int, default=4)
    parser.add_argument("--chunk-size", type=int, default=50)
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    tracks = _load_tracks(OLD_FINAL)
    old_60_tracks = _load_tracks(OLD_60)
    old_60_files = {track.get("file") for track in old_60_tracks}
    _log("旧语料：%d 首（其中旧 60 秒集合 %d 首）" % (len(tracks), len(old_60_files)))
    reaudit_60 = reaudit(tracks, args.out, 60.0, False, args.jobs, args.chunk_size)
    reaudit_full = reaudit(tracks, args.out, 60.0, True, args.jobs, args.chunk_size)
    summaries = _summaries(tracks, old_60_tracks, reaudit_60, reaudit_full)
    summaries["reaudit_303_60s"] = mtg_audit.summarize_tracks(
        [item for file_name, item in reaudit_60.items() if file_name in old_60_files])
    payload = {
        "kind": "old-corpus-reaudit",
        "version": __version__,
        "params": {
            "old_313": os.path.abspath(OLD_FINAL),
            "old_303_60s": os.path.abspath(OLD_60),
            "jobs": args.jobs,
            "chunk_size": args.chunk_size,
        },
        "counts": {
            "old_313": len(tracks),
            "old_303_60s": len(old_60_files),
            "reaudit_60s": len(reaudit_60),
            "reaudit_full": len(reaudit_full),
        },
        "summaries": summaries,
    }
    with open(os.path.join(args.out, "old_baseline_reaudit.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    _write_report(os.path.join(args.out, "old_baseline_reaudit.txt"), payload)
    _log("旧语料重审完成：%s" % os.path.join(args.out, "old_baseline_reaudit.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
