"""OOV 审计集按类别报告：模型原始预测与证据门禁后的剩余预测。"""

import argparse
import collections
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import instrument_gate_eval as gate_eval  # noqa: E402

ROOT = os.path.dirname(LIB)
AUDIT_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external", "oov_audit")


def main(argv=None):
    parser = argparse.ArgumentParser(description="OOV 审计集按类别报告")
    parser.add_argument("--model", default=gate_eval.DEFAULT_MODEL)
    parser.add_argument("--items", default=os.path.join(AUDIT_DIR, "oov_audit_features_v3.json"))
    parser.add_argument("--out", default=AUDIT_DIR)
    args = parser.parse_args(argv)
    model = gate_eval.instrument_model.load(args.model)
    items = gate_eval._load(args.items)
    report = collections.defaultdict(lambda: {
        "samples": 0, "raw_labels": 0, "resolved_items": 0,
        "resolved_labels": 0, "demoted_labels": 0, "resolved_examples": [],
    })
    for item in items:
        group = item.get("oov_classes") or "unknown"
        raw, resolved, demoted = gate_eval._predict(item, model)
        bucket = report[group]
        bucket["samples"] += 1
        bucket["raw_labels"] += len(raw)
        bucket["resolved_items"] += 1 if resolved else 0
        bucket["resolved_labels"] += len(resolved)
        bucket["demoted_labels"] += len(demoted)
        if resolved:
            bucket["resolved_examples"].append(sorted(resolved))
    total = sum(value["samples"] for value in report.values())
    output = {
        "version": __version__,
        "samples": total,
        "groups": {key: dict(value) for key, value in sorted(report.items())},
        "note": "resolved_labels are false accepts for OOV audit samples",
    }
    with open(os.path.join(args.out, "oov_audit_report.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(output, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["OOV 审计集按类别报告", "samples=%d" % total]
    for key, value in sorted(report.items()):
        lines.append("%-18s samples=%d raw=%d resolved_items=%d resolved_labels=%d demoted=%d" % (
            key, value["samples"], value["raw_labels"], value["resolved_items"],
            value["resolved_labels"], value["demoted_labels"]))
    with open(os.path.join(args.out, "oov_audit_report.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
