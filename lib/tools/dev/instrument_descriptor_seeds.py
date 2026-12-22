"""器乐描述轴实验：多随机种子对比。"""

import argparse
import json
import math
import os
import statistics
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.version import __version__  # noqa: E402
from tools.dev import instrument_robustness, train_instruments  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def _summary(values):
    return {
        "values": values,
        "mean": round(sum(values) / len(values), 4),
        "std": round(statistics.pstdev(values), 4) if len(values) > 1 else 0.0,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="器乐描述轴多随机种子验证")
    parser.add_argument("--manifest", default=os.path.join(DEFAULT_DIR, "openmic_manifest.csv"))
    parser.add_argument("--features", default=os.path.join(DEFAULT_DIR, "openmic_features.jsonl"))
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--seeds", default="42,43,44")
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--hidden", type=int, default=32)
    args = parser.parse_args(argv)
    seeds = [int(item) for item in args.seeds.replace(" ", ",").split(",") if item]
    classes, rows = train_instruments.load_data(args.manifest, args.features)
    train_rows = [row for row in rows if row["split"] == "train"]
    train_instruments.normalize_rows(rows, train_rows)
    descriptor_rows = instrument_robustness.augment_descriptor_rows(rows)
    descriptor_train = [row for row in descriptor_rows if row["split"] == "train"]
    train_instruments.normalize_rows(descriptor_rows, descriptor_train)
    report = {"version": __version__, "seeds": seeds, "baseline": [], "descriptor": []}
    for variant, source_rows in (("baseline", rows), ("descriptor", descriptor_rows)):
        for seed in seeds:
            _log("训练 %s seed=%d" % (variant, seed))
            result = train_instruments.train(
                source_rows, classes, hidden=args.hidden, epochs=args.epochs,
                batch_size=64, lr=0.005, l2=1e-4, seed=seed,
                log=lambda message: _log(message))
            metrics = result[-1]
            report[variant].append({"seed": seed, "metrics": metrics})
    comparison = {}
    for split in ("val", "test"):
        for metric in ("micro_f1", "macro_f1", "mAP"):
            base = [item["metrics"][split][metric] for item in report["baseline"]]
            desc = [item["metrics"][split][metric] for item in report["descriptor"]]
            comparison["%s_%s" % (split, metric)] = {
                "baseline": _summary(base),
                "descriptor": _summary(desc),
                "delta_mean": round(sum(desc) / len(desc) - sum(base) / len(base), 4),
            }
    report["comparison"] = comparison
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "instrument_descriptor_seeds.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["器乐描述轴多随机种子验证", "seeds=%s" % seeds]
    for key, item in comparison.items():
        lines.append("%-24s baseline=%.4f±%.4f descriptor=%.4f±%.4f delta=%+.4f" % (
            key, item["baseline"]["mean"], item["baseline"]["std"],
            item["descriptor"]["mean"], item["descriptor"]["std"],
            item["delta_mean"]))
    with open(os.path.join(args.out, "instrument_descriptor_seeds.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % os.path.join(args.out, "instrument_descriptor_seeds.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
