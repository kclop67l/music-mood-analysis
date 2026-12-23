"""器乐新思路原型：在现有 20 类概率上做“逐层剥离 + 最终残余组”路由。

这是独立分叉实验，不接入生产推理；benchmark v1 不参与本原型的阈值选择。
"""

import argparse
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "instrument_model.json")
DEFAULT_CACHE = os.path.join(ROOT, "data", "open_datasets", "instrument_external",
                             "calibration", "dev_probability_cache.json")

DEFAULT_TREE = {
    "keyboard_mallet": {
        "members": ["piano", "organ", "accordion", "mallet_percussion"],
        "levels": [
            {"resolve": ["piano"], "residual": ["organ", "accordion", "mallet_percussion"]},
            {"resolve": ["organ"], "residual": ["accordion", "mallet_percussion"]},
        ],
    },
    "plucked_strings": {
        "members": ["guitar", "banjo", "mandolin", "ukulele"],
        "levels": [
            {"resolve": ["guitar"], "residual": ["banjo", "mandolin", "ukulele"]},
            {"resolve": ["banjo"], "residual": ["mandolin", "ukulele"]},
        ],
    },
}


def route_cluster(probs, classes, cluster, cluster_min=0.5,
                  resolve_min=0.6, margin=0.1):
    members = set(cluster["members"])
    member_probs = {name: probs[classes.index(name)] for name in members}
    if max(member_probs.values()) < cluster_min:
        return {"cluster": None, "state": "none", "detected": False,
                "depth": 0, "group": [], "scores": member_probs}
    residual = list(cluster["members"])
    for depth, level in enumerate(cluster.get("levels") or [], start=1):
        resolve = [name for name in level["resolve"] if name in residual]
        residual_set = [name for name in level["residual"] if name in residual]
        if not resolve or not residual_set:
            break
        resolve_score = max(probs[classes.index(name)] for name in resolve)
        residual_score = max(probs[classes.index(name)] for name in residual_set)
        if resolve_score >= resolve_min and resolve_score >= residual_score + margin:
            return {"cluster": None, "state": "resolved", "detected": True,
                    "depth": depth, "group": resolve, "scores": member_probs}
        residual = residual_set
    return {"cluster": None, "state": "ambiguous", "detected": True,
            "depth": len(cluster.get("levels") or []), "group": residual,
            "scores": member_probs}


def flat_predictions(probs, classes, thresholds):
    return {name for index, name in enumerate(classes)
            if probs[index] >= thresholds[index]}


def evaluate(items, classes, tree, model_thresholds, cluster_min=0.5,
             resolve_min=0.6, margin=0.1):
    flat_thresholds = [max(float(threshold), 0.5) for threshold in model_thresholds]
    report = {"settings": {"cluster_min": cluster_min, "resolve_min": resolve_min,
                           "margin": margin},
              "clusters": {}}
    for cluster_name, cluster in tree.items():
        members = set(cluster["members"])
        expected_labels = 0
        expected_resolved = 0
        expected_ambiguous = 0
        expected_missed = 0
        resolved_groups = 0
        resolved_group_purity = []
        resolved_exact_hit = 0
        detected_positive = 0
        detected_negative = 0
        expected_samples = 0
        ambiguous_outputs = 0
        flat_tp = flat_fp = flat_fn = 0
        for item in items:
            expected = set(item.get("expected") or [])
            expected_cluster = expected & members
            predicted_flat = flat_predictions(item["probs"], classes, flat_thresholds)
            predicted_flat_cluster = predicted_flat & members
            for name in members:
                target = name in expected_cluster
                guess = name in predicted_flat_cluster
                if target and guess:
                    flat_tp += 1
                elif guess:
                    flat_fp += 1
                elif target:
                    flat_fn += 1
            routed = route_cluster(item["probs"], classes, cluster, cluster_min,
                                   resolve_min, margin)
            if expected_cluster:
                expected_samples += 1
            if routed["state"] != "none":
                if expected_cluster:
                    detected_positive += 1
                else:
                    detected_negative += 1
            if routed["state"] == "resolved":
                resolved_groups += 1
                group = set(routed["group"])
                purity = len(group & expected_cluster) / float(len(group))
                resolved_group_purity.append(purity)
                if expected_cluster and group <= expected_cluster:
                    resolved_exact_hit += 1
                expected_resolved += len(expected_cluster & (group | set()))
            elif routed["state"] == "ambiguous":
                ambiguous_outputs += 1
                expected_ambiguous += len(expected_cluster & set(routed["group"]))
            expected_labels += len(expected_cluster)
            expected_missed += len(expected_cluster - set(routed["group"]))
        precision = flat_tp / float(flat_tp + flat_fp) if flat_tp + flat_fp else 0.0
        recall = flat_tp / float(flat_tp + flat_fn) if flat_tp + flat_fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        report["clusters"][cluster_name] = {
            "members": cluster["members"],
            "expected_samples": expected_samples,
            "detected_positive": detected_positive,
            "detected_negative": detected_negative,
            "resolved_groups": resolved_groups,
            "ambiguous_outputs": ambiguous_outputs,
            "resolved_group_purity": round(
                sum(resolved_group_purity) / len(resolved_group_purity), 4)
            if resolved_group_purity else None,
            "resolved_exact_hit": resolved_exact_hit,
            "expected_labels": expected_labels,
            "expected_resolved_labels": expected_resolved,
            "expected_ambiguous_labels": expected_ambiguous,
            "expected_missed_labels": expected_missed,
            "flat_micro_f1": round(f1, 4),
            "flat_precision": round(precision, 4),
            "flat_recall": round(recall, 4),
        }
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐新思路层级路由原型（实验）")
    parser.add_argument("--cache", default=DEFAULT_CACHE)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=os.path.join(
        ROOT, "data", "open_datasets", "instrument_external", "calibration"))
    parser.add_argument("--cluster-min", type=float, default=0.5)
    parser.add_argument("--resolve-min", type=float, default=0.6)
    parser.add_argument("--margin", type=float, default=0.1)
    args = parser.parse_args(argv)
    with open(args.cache, encoding="utf-8") as handle:
        cache = json.load(handle)
    with open(args.model, encoding="utf-8") as handle:
        model = json.load(handle)
    classes = model["classes"]
    class_set = set(classes)
    items = [item for item in cache["items"]
             if set(item.get("expected") or []) & class_set]
    report = evaluate(items, classes, DEFAULT_TREE, model.get("thresholds", []),
                      cluster_min=args.cluster_min, resolve_min=args.resolve_min,
                      margin=args.margin)
    report["excluded_oov"] = len(cache["items"]) - len(items)
    report["version"] = __version__
    report["model"] = args.model
    report["cache"] = args.cache
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_hierarchy_v0.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐新思路层级路由原型 v0", ""]
    for name, item in report["clusters"].items():
        lines.append("[%s]" % name)
        lines.append("  members=%s" % ",".join(item["members"]))
        lines.append("  expected_samples=%d resolved_groups=%d ambiguous_outputs=%d "
                     "flat_f1=%.4f flat_precision=%.4f flat_recall=%.4f" % (
                         item["expected_samples"], item["resolved_groups"],
                         item["ambiguous_outputs"], item["flat_micro_f1"],
                         item["flat_precision"], item["flat_recall"]))
        lines.append("  expected_labels=%d resolved=%d ambiguous=%d missed=%d "
                     "group_purity=%s exact_hit=%d" % (
                         item["expected_labels"], item["expected_resolved_labels"],
                         item["expected_ambiguous_labels"], item["expected_missed_labels"],
                         item["resolved_group_purity"], item["resolved_exact_hit"]))
    with open(os.path.join(args.out, "instrument_hierarchy_v0.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
