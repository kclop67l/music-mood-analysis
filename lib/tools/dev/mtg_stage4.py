"""MTG 阶段 4：冻结“史诗感”规则的外部构念检验。

规则来自分叉文档的冻结定义：5 项前提满足 4 项才命中。
本脚本不在 MTG 标签上调参，只按预先确定的正/负样本和指标报告命中率。
"""

import argparse
import collections
import csv
import json
import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import train_labels  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_AUDIT = os.path.join(ROOT, "data", "open_datasets", "mtg_jamendo_audit")
DEFAULT_FEATURES = os.path.join(ROOT, "data", "training", "label_system",
                                "features_label-features-v1_full.jsonl")
EPIC = "mood/theme---epic"
HARD_TAGS = {
    "mood/theme---energetic",
    "mood/theme---party",
    "mood/theme---upbeat",
}
OLD_S7 = {
    "positive_hits": 3,
    "positive_total": 14,
    "positive_rate": round(3 / 14.0, 4),
    "other_hit_rate": 0.11,
    "note": "分叉 313 首语料旧 S7 参考；本轮只对照，不调阈值",
}
RULE = {
    "name": "史诗感",
    "required_conditions": 4,
    "conditions": [
        "rise_seconds >= 8 and rise_gain_db >= 6",
        "dynamic_db >= 14",
        "duration >= 120",
        "low_ratio >= 0.30",
        "60 <= tempo_bpm <= 110",
    ],
    "confidence_cap": 0.45,
    "frozen": True,
}


def load_features(path):
    features = {}
    if not os.path.isfile(path):
        return features
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            values = item.get("features") or []
            if not item.get("ok") or len(values) != len(train_labels.FEATURE_NAMES):
                continue
            features[item["track_id"]] = {
                name: float(value)
                for name, value in zip(train_labels.FEATURE_NAMES, values)
            }
    return features


def load_records(master_path, features):
    records = []
    with open(master_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("status") != "success":
                continue
            feature = features.get(row["track_id"])
            if not feature:
                continue
            tags = [tag for tag in (row.get("all_mood_tags") or "").split("|") if tag]
            records.append({
                "track_id": row["track_id"],
                "title": row.get("title", ""),
                "artist": row.get("artist", ""),
                "single_target": (row.get("single_target") or "").strip(),
                "tags": tags,
                "sources": row.get("sources") or "",
                "features": feature,
            })
    return records


def epic_conditions(features):
    rise = (features.get("rise_seconds", 0.0) >= 8.0
            and features.get("rise_gain_db", 0.0) >= 6.0)
    dynamic = features.get("dynamic_db", 0.0) >= 14.0
    duration = features.get("duration", 0.0) >= 120.0
    low = features.get("low_ratio", 0.0) >= 0.30
    tempo = 60.0 <= features.get("tempo_bpm", 0.0) <= 110.0
    conditions = {
        "loudness_rise": rise,
        "dynamic_db": dynamic,
        "duration": duration,
        "low_ratio": low,
        "tempo": tempo,
    }
    return conditions, sum(1 for value in conditions.values() if value)


def _auc(scores):
    """scores = [(score, is_positive), ...]；Mann-Whitney，ties 取 0.5。"""
    if not scores:
        return 0.0
    positives = sum(1 for _, positive in scores if positive)
    negatives = len(scores) - positives
    if not positives or not negatives:
        return 0.0
    ordered = sorted(scores, key=lambda item: item[0])
    rank_sum = 0.0
    index = 0
    while index < len(ordered):
        end = index + 1
        while end < len(ordered) and ordered[end][0] == ordered[index][0]:
            end += 1
        average_rank = (index + 1 + end) / 2.0
        rank_sum += sum(1 for k in range(index, end) if ordered[k][1]) * average_rank
        index = end
    return (rank_sum - positives * (positives + 1) / 2.0) / (positives * negatives)


def _precision_at_recall(records, positive_key, negative_key, min_recall=0.30):
    positives = [record for record in records
                 if positive_key(record) and not negative_key(record)]
    negatives = [record for record in records if negative_key(record)]
    if not positives or not negatives:
        return None
    total_positive = len(positives)
    candidates = sorted(set(record["conditions"] for record in records), reverse=True)
    chosen = None
    for threshold in candidates:
        tp = sum(1 for record in positives if record["conditions"] >= threshold)
        fp = sum(1 for record in negatives if record["conditions"] >= threshold)
        recall = tp / float(total_positive)
        if recall >= min_recall:
            precision = tp / float(tp + fp) if tp + fp else 0.0
            chosen = {
                "threshold_conditions": threshold,
                "recall": round(recall, 4),
                "precision": round(precision, 4),
                "tp": tp,
                "fp": fp,
            }
            break
    return chosen


def evaluate(records, name, positive_key, negative_key, hard_key):
    positives = [record for record in records if positive_key(record) and not negative_key(record)]
    negatives = [record for record in records if negative_key(record)]
    hard = [record for record in records if hard_key(record)]
    pos_hits = sum(1 for record in positives if record["conditions"] >= RULE["required_conditions"])
    neg_hits = sum(1 for record in negatives if record["conditions"] >= RULE["required_conditions"])
    hard_hits = sum(1 for record in hard if record["conditions"] >= RULE["required_conditions"])
    scores = [(record["conditions"] / 5.0, True) for record in positives]
    scores += [(record["conditions"] / 5.0, False) for record in negatives]
    condition_hits = collections.Counter()
    for record in records:
        for key, value in record["rule_conditions"].items():
            if value:
                condition_hits[key] += 1
    return {
        "name": name,
        "positive_total": len(positives),
        "negative_total": len(negatives),
        "hard_negative_total": len(hard),
        "positive_hits": pos_hits,
        "positive_hit_rate": round(pos_hits / float(len(positives)), 4) if positives else 0.0,
        "negative_hits": neg_hits,
        "negative_hit_rate": round(neg_hits / float(len(negatives)), 4) if negatives else 0.0,
        "hard_negative_hits": hard_hits,
        "hard_negative_hit_rate": round(hard_hits / float(len(hard)), 4) if hard else 0.0,
        "auc": round(_auc(scores), 4),
        "precision_at_recall_30": _precision_at_recall(records, positive_key, negative_key),
        "condition_hits": dict(condition_hits),
    }


def _write_report(path, payload):
    lines = ["MTG 阶段 4：史诗感构念的外部验证", ""]
    lines.append("冻结规则：5 项前提满足 4 项命中；不在 MTG 标签上调阈值。")
    lines.append("规则：%s" % "；".join(RULE["conditions"]))
    lines.append("旧 S7 参考：3/14 = 21.4%；其余命中率约 11%。")
    lines.append("")
    for item in payload["evaluations"]:
        lines.append("[%s]" % item["name"])
        lines.append(
            "正样本=%d 命中=%d (%.1f%%)；非 epic 负样本=%d 命中=%d (%.1f%%)；"
            "响亮但不史诗=%d 命中=%d (%.1f%%)；AUC=%.4f" % (
                item["positive_total"], item["positive_hits"],
                item["positive_hit_rate"] * 100.0, item["negative_total"],
                item["negative_hits"], item["negative_hit_rate"] * 100.0,
                item["hard_negative_total"], item["hard_negative_hits"],
                item["hard_negative_hit_rate"] * 100.0, item["auc"]))
        if item.get("precision_at_recall_30"):
            value = item["precision_at_recall_30"]
            lines.append("recall>=0.30 时 precision=%.3f（条件数阈值=%d，TP=%d，FP=%d）" % (
                value["precision"], value["threshold_conditions"], value["tp"], value["fp"]))
        lines.append("各前提命中：%s" % item["condition_hits"])
        lines.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTG 阶段 4：冻结史诗感规则的构念外部验证")
    parser.add_argument("--audit", default=DEFAULT_AUDIT)
    parser.add_argument("--features", default=DEFAULT_FEATURES)
    parser.add_argument("--out", default=DEFAULT_AUDIT)
    args = parser.parse_args(argv)
    features = load_features(args.features)
    records = load_records(os.path.join(args.audit, "master.csv"), features)
    for record in records:
        conditions, count = epic_conditions(record["features"])
        record["rule_conditions"] = conditions
        record["conditions"] = count

    single_positive = lambda record: record["single_target"] == EPIC
    single_negative = lambda record: bool(record["single_target"]) and not single_positive(record)
    single_hard = lambda record: record["single_target"] in HARD_TAGS
    multi_positive = lambda record: EPIC in record["tags"]
    multi_negative = lambda record: bool(record["tags"]) and not multi_positive(record)
    multi_hard = lambda record: bool(set(record["tags"]) & HARD_TAGS) and not multi_positive(record)

    single_records = [record for record in records if "single" in record["sources"]]
    multi_records = [record for record in records if "multi" in record["sources"]]
    evaluations = [
        evaluate(single_records, "单标签集：epic vs 非 epic",
                 single_positive, single_negative, single_hard),
        evaluate(multi_records, "多标签集：含 epic vs 不含 epic",
                 multi_positive, multi_negative, multi_hard),
    ]
    payload = {
        "kind": "mtg-stage4",
        "version": __version__,
        "params": {
            "audit": os.path.abspath(args.audit),
            "features": os.path.abspath(args.features),
            "feature_policy": "full-track",
            "feature_count": len(features),
            "record_count": len(records),
        },
        "preregistration": RULE,
        "old_s7_reference": OLD_S7,
        "label_notes": {
            "single_label": "single_target 是明确单标签；非 epic 可作为负例",
            "multi_label": "多标签为正向标注；未列 epic 不等于可靠负例，结果仅作弱负例参考",
        },
        "evaluations": evaluations,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "stage4_epic.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    _write_report(os.path.join(args.out, "stage4_report.txt"), payload)
    sys.stderr.write("阶段4完成：%s\n" % os.path.join(args.out, "stage4_epic.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
