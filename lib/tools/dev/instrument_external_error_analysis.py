"""FSD50K / Slakh 外部 benchmark 错误分析。"""

import argparse
import collections
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import instrument_external_benchmark as benchmark  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external")


def _mean(values):
    return round(sum(values) / len(values), 4) if values else None


def analyze_dataset(details, metric, mask_classes, limit=8):
    mask = set(mask_classes)
    fp_classes = collections.Counter()
    fn_classes = collections.Counter()
    tp_conf = []
    fp_conf = []
    fn_rows = []
    fp_rows = []
    for row in details:
        expected = set(row["expected"]) & mask
        predicted = set(row["predicted"]) & mask
        items = row.get("predicted_items") or []
        confidence = {item["name"]: item.get("confidence", 0.0) for item in items}
        for name in predicted - expected:
            fp_classes[name] += 1
            value = confidence.get(name, 0.0)
            fp_conf.append(value)
            fp_rows.append({
                "id": row["id"], "class": name,
                "confidence": value, "expected": sorted(expected),
            })
        for name in expected - predicted:
            fn_classes[name] += 1
            fn_rows.append({
                "id": row["id"], "class": name,
                "expected": sorted(expected), "predicted": sorted(predicted),
            })
        for name in expected & predicted:
            if name in confidence:
                tp_conf.append(confidence[name])
    fp_rows.sort(key=lambda item: (-item["confidence"], item["id"]))
    return {
        "top_false_positive_classes": [
            {"class": name, "count": count}
            for name, count in fp_classes.most_common(limit)
        ],
        "top_false_negative_classes": [
            {"class": name, "count": count}
            for name, count in fn_classes.most_common(limit)
        ],
        "top_high_confidence_false_positives": fp_rows[:limit],
        "false_negative_examples": fn_rows[:limit],
        "confidence": {
            "mean_true_positive": _mean(tp_conf),
            "mean_false_positive": _mean(fp_conf),
            "true_positive_count": len(tp_conf),
            "false_positive_count": len(fp_conf),
        },
        "per_class": metric.get("per_class", {}),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="FSD50K / Slakh 外部 benchmark 错误分析")
    parser.add_argument("--input", default=os.path.join(
        DEFAULT_DIR, "instrument_external_benchmark.json"))
    parser.add_argument("--out", default=DEFAULT_DIR)
    args = parser.parse_args(argv)
    with open(args.input, encoding="utf-8") as handle:
        report = json.load(handle)
    classes = set()
    for name in ("fsd50k", "slakh2100"):
        classes.update(report.get(name, {}).get("mask_classes", []))
    classes.update(report.get("fsd50k", {}).get("metrics", {}).get("per_class", {}))
    classes.update(report.get("slakh2100", {}).get("metrics", {}).get("per_class", {}))
    result = {
        "version": __version__,
        "source": args.input,
        "fsd50k": analyze_dataset(
            report["fsd50k"].get("details", []),
            report["fsd50k"]["metrics"],
            report["fsd50k"].get("mask_classes", []),
        ),
        "slakh2100": analyze_dataset(
            report["slakh2100"].get("details", []),
            report["slakh2100"]["metrics"],
            report["slakh2100"].get("mask_classes", []),
        ),
        "label_audit": {
            "fsd50k": {
                "mask_classes": report["fsd50k"].get("mask_classes", []),
                "missing_current_classes": sorted(set(benchmark_classes()) -
                                                   set(report["fsd50k"].get("mask_classes", []))),
                "note": "FSD50K eval labels are smeared; only classes represented in FSD eval are evaluated",
            },
            "slakh2100": {
                "mask_classes": report["slakh2100"].get("mask_classes", []),
                "skipped_no_midi": report["slakh2100"].get("skipped_no_midi", []),
                "note": "Slakh labels are derived from all_src.mid GM program numbers; mapping is approximate",
            },
        },
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_external_error_analysis.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["FSD50K / Slakh2100 外部错误分析", ""]
    for name in ("fsd50k", "slakh2100"):
        item = result[name]
        lines.append("[%s]" % name)
        lines.append("  top FP classes: %s" % ", ".join(
            "%s=%d" % (entry["class"], entry["count"])
            for entry in item["top_false_positive_classes"]))
        lines.append("  top FN classes: %s" % ", ".join(
            "%s=%d" % (entry["class"], entry["count"])
            for entry in item["top_false_negative_classes"]))
        lines.append("  confidence TP=%s FP=%s" % (
            item["confidence"]["mean_true_positive"],
            item["confidence"]["mean_false_positive"]))
        for sample in item["top_high_confidence_false_positives"][:3]:
            lines.append("  high-conf FP %s %s=%.3f expected=%s" % (
                sample["id"], sample["class"], sample["confidence"],
                ",".join(sample["expected"])))
        lines.append("")
    with open(os.path.join(args.out, "instrument_external_error_analysis.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    return 0


def benchmark_classes():
    return list(benchmark.instrument_inference.instrument_model.load(
        os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                     "instrument_model.json"))["classes"])


if __name__ == "__main__":
    sys.exit(main())
