"""标签审计。"""

import argparse
import json
import os
import sys

# 脚本路径引导
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from mood import emotion


def load_document(path):
    """返回 (reports, final)；分段文档会额外给出 finalReport。"""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise SystemExit("无法读取 %s：%s" % (path, exc))
    except ValueError as exc:
        raise SystemExit("%s 不是合法 JSON：%s" % (path, exc))

    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)], None
    if isinstance(data, dict) and "analysis" in data and isinstance(data["analysis"], dict):
        reports = [
            entry.get("report", {})
            for entry in data["analysis"].values()
            if isinstance(entry, dict)
        ]
        return reports, data.get("finalReport")
    if isinstance(data, dict) and "finalReport" in data:
        return [data["finalReport"]], data["finalReport"]
    if isinstance(data, dict):
        return [data], None
    raise SystemExit("无法识别的 JSON 结构：%s" % path)


def load_reports(path):
    """只要报告列表的便捷入口（保留给旧调用）。"""
    return load_document(path)[0]


def _scene_stats(reports):
    votes = {name: [] for name in emotion.SCENE_TAGS}
    tagged = {name: 0 for name in emotion.SCENE_TAGS}
    for report in reports:
        groups = report.get("tag_groups") or emotion.tag_groups(
            report.get("tags") or [], scope=report.get("tag_scope") or "track")
        for name in groups.get("scene") or []:
            tagged[name] = tagged.get(name, 0) + 1
        scores = emotion.scene_scores(
            report.get("valence", 0.0),
            report.get("arousal", 0.0),
            report.get("intensity", 0.0),
        )
        for name in votes:
            votes[name].append(scores.get(name, 0.0))

    scenes = []
    for name in emotion.SCENE_TAGS:
        values = votes[name] or [0.0]
        scenes.append({
            "tag": name,
            "max": round(max(values), 3),
            "mean": round(sum(values) / len(values), 3),
            "active": sum(1 for value in values if value >= emotion.SCENE_FLOOR),
            "tagged": tagged[name],
        })
    scenes.sort(key=lambda item: (-item["active"], -item["mean"]))
    return scenes


def audit(reports, final=None):
    """统计局部标签覆盖率、场景隶属度与全局标签。"""
    total = len(reports)
    tag_counts = {}
    combos = {}
    with_tags = 0
    without_tags = 0
    with_scene = 0

    for report in reports:
        tags = list(report.get("tags") or [])
        groups = report.get("tag_groups") or emotion.tag_groups(
            tags, scope=report.get("tag_scope") or "track")
        if tags:
            with_tags += 1
        else:
            without_tags += 1
        if groups.get("scene"):
            with_scene += 1
        for tag in tags:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
        key = tuple(tags)
        combos[key] = combos.get(key, 0) + 1

    global_tags = []
    global_scene = []
    if isinstance(final, dict):
        global_tags = list(final.get("tags") or [])
        groups = final.get("tag_groups") or emotion.tag_groups(global_tags)
        global_scene = list(groups.get("scene") or [])

    top_combos = sorted(combos.items(), key=lambda item: (-item[1], item[0]))[:5]
    return {
        "total": total,
        "scene_floor": emotion.SCENE_FLOOR,
        "scene_track_share": 0.40,
        "coverage": {
            "with_tags": with_tags,
            "without_tags": without_tags,
            "with_scene": with_scene,
        },
        "scenes": _scene_stats(reports),
        "global": {"tags": global_tags, "scene": global_scene} if final is not None else None,
        "tag_counts": dict(sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))),
        "top_combos": [
            {"tags": list(tags), "count": count} for tags, count in top_combos
        ],
    }


def render_text(result, source=""):
    lines = ["标签审计 · %s%s" % (source, "（%d 段）" % result["total"])]
    lines.append("场景隶属度（段落阈值 %.2f）" % result["scene_floor"])
    lines.append("  %-6s %6s %6s %8s %8s" % ("场景", "最高", "均值", "达标段", "段落标签"))
    for item in result["scenes"]:
        lines.append("  %-6s %6.2f %6.2f %8d %8d" % (
            item["tag"], item["max"], item["mean"], item["active"], item["tagged"]))
    coverage = result["coverage"]
    lines.append("段落标签覆盖：有局部标签 %d 段 · 无标签 %d 段" % (
        coverage["with_tags"], coverage["without_tags"]))
    if result.get("global") is not None:
        global_tags = result["global"]["tags"]
        scene = result["global"]["scene"]
        lines.append("整曲标签：%s%s" % (
            " · ".join(global_tags) if global_tags else "无",
            "｜场景：" + " · ".join(scene) if scene else "",
        ))
    lines.append("标签频次：" + " · ".join(
        "%s %d" % (tag, count) for tag, count in list(result["tag_counts"].items())[:12]))
    if result["top_combos"]:
        lines.append("常见组合：")
        for item in result["top_combos"]:
            lines.append("  %2d× %s" % (item["count"], " / ".join(item["tags"])))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/dev/tag_audit.py",
        description="统计场景隶属度、局部/全局标签覆盖率与频次（分段文档 / 单曲报告 / 报告数组）。",
    )
    parser.add_argument("path", help="分析结果 JSON")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = parser.parse_args(argv)

    reports, final = load_document(args.path)
    result = audit(reports, final)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(render_text(result, args.path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
