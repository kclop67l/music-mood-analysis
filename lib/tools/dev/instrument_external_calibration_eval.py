"""在冻结的 FSD50K / Slakh benchmark v1 上验收 dev 校准参数。"""

import argparse
import json
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools.dev import instrument_external_benchmark as benchmark  # noqa: E402
from tools.dev import instrument_external_calibration as calibration  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "instrument_external")
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "instrument_model.json")


def _log(message):
    sys.stderr.write("[%s]\n" % message)
    sys.stderr.flush()


def predict_file(path, model, temperature, thresholds, end=None):
    classes = model["classes"]
    document = instrument_features.extract_file(path, end=end)
    windows = document.get("windows") or []
    if not windows:
        return set(), {}
    window_probs = []
    for window in windows:
        raw = instrument_model.forward(model, window["features"])
        window_probs.append([calibration.calibrate_probability(value, temperature) for value in raw])
    mean_probs = [sum(values[i] for values in window_probs) / len(window_probs)
                  for i in range(len(classes))]
    base_thresholds = model.get("thresholds") or [0.5] * len(classes)
    selected = set()
    for index, name in enumerate(classes):
        if name in thresholds:
            threshold = float(thresholds[name])
        else:
            # Preserve the original decision boundary for classes without dev labels.
            base_threshold = max(float(base_thresholds[index]), 0.5)
            threshold = calibration.calibrate_probability(base_threshold, temperature)
        threshold = max(float(threshold), 0.5)
        if mean_probs[index] < threshold:
            continue
        support = sum(1 for values in window_probs if values[index] >= threshold) / float(len(window_probs))
        if support < 0.5:
            continue
        selected.add(name)
    return selected, {"predicted_items": [
        {"name": name, "confidence": round(mean_probs[classes.index(name)], 4)}
        for name in sorted(selected)]}


def evaluate_with_calibration(args, model, calibration_data):
    classes = model["classes"]
    temperature = float(calibration_data["temperature"])
    thresholds = calibration_data.get("thresholds") or {}
    report = {"version": __version__, "calibration": args.calibration,
              "temperature": temperature, "thresholds": thresholds}
    fsd_labels = benchmark.load_fsd_labels(args.fsd_labels)
    fsd_rows = []
    fsd_audio_dir = os.path.join(args.fsd_dir, "eval")
    fsd_excluded_oov = []
    for index, name in enumerate(sorted(os.listdir(fsd_audio_dir)), start=1):
        if not name.endswith(".wav"):
            continue
        clip_id = os.path.splitext(name)[0]
        if clip_id not in fsd_labels:
            continue
        if not args.include_oov and not (fsd_labels[clip_id] & set(classes)):
            fsd_excluded_oov.append(clip_id)
            continue
        predicted, detail = predict_file(os.path.join(fsd_audio_dir, name), model,
                                         temperature, thresholds)
        fsd_rows.append({"id": clip_id, "expected": sorted(fsd_labels[clip_id]),
                         "predicted": sorted(predicted), "status": "ok",
                         "predicted_items": detail["predicted_items"]})
        if index % 100 == 0:
            _log("FSD calibration eval %d" % index)
    fsd_classes = {name for labels in fsd_labels.values() for name in labels} & set(classes)
    report["fsd50k"] = {"mask_classes": sorted(fsd_classes),
                        "metrics": benchmark.evaluate(fsd_rows, classes, fsd_classes),
                        "details": fsd_rows,
                        "excluded_oov": fsd_excluded_oov}
    slakh_dir = os.path.join(args.slakh_dir, "test")
    expected_by_track = benchmark.load_slakh_expected(args.slakh_dir)
    slakh_rows = []
    tracks = sorted(track for track in expected_by_track
                    if os.path.isfile(os.path.join(slakh_dir, track, "mix.flac"))
                    and expected_by_track[track])
    slakh_excluded_oov = []
    if not args.include_oov:
        slakh_excluded_oov = [track for track in tracks
                              if not (expected_by_track[track] & set(classes))]
        tracks = [track for track in tracks if track not in set(slakh_excluded_oov)]
    for index, track in enumerate(tracks, start=1):
        predicted, detail = predict_file(os.path.join(slakh_dir, track, "mix.flac"), model,
                                         temperature, thresholds, end=args.slakh_seconds)
        slakh_rows.append({"id": track, "expected": sorted(expected_by_track[track]),
                           "predicted": sorted(predicted), "status": "ok",
                           "predicted_items": detail["predicted_items"]})
        if index % 10 == 0:
            _log("Slakh calibration eval %d/%d" % (index, len(tracks)))
    slakh_classes = {name for name in benchmark.SLAAKH_CLASSES if name in classes}
    report["slakh2100"] = {"mask_classes": sorted(slakh_classes),
                           "metrics": benchmark.evaluate(slakh_rows, classes, slakh_classes),
                           "details": slakh_rows,
                           "excluded_oov": slakh_excluded_oov}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="冻结 benchmark v1 校准验收")
    parser.add_argument("--calibration", default=os.path.join(
        DEFAULT_DIR, "calibration", "calibration_v1.json"))
    parser.add_argument("--baseline", default=os.path.join(
        DEFAULT_DIR, "instrument_external_benchmark.json"))
    parser.add_argument("--fsd-dir", default=os.path.join(DEFAULT_DIR, "fsd50k"))
    parser.add_argument("--fsd-labels", default=os.path.join(DEFAULT_DIR, "fsd50k_eval.csv"))
    parser.add_argument("--slakh-dir", default=os.path.join(DEFAULT_DIR, "slakh2100"))
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--slakh-seconds", type=float, default=60.0)
    parser.add_argument("--include-oov", action="store_true",
                        help="保留覆盖外样本作为全负样本（旧口径）")
    args = parser.parse_args(argv)
    with open(args.calibration, encoding="utf-8") as handle:
        calibration_data = json.load(handle)
    with open(args.baseline, encoding="utf-8") as handle:
        baseline = json.load(handle)
    model = instrument_model.load(args.model)
    report = evaluate_with_calibration(args, model, calibration_data)
    for name in ("fsd50k", "slakh2100"):
        baseline_metrics = baseline.get(name, {}).get("metrics", {})
        report[name]["baseline_metrics"] = baseline_metrics
        report[name]["delta_micro_f1"] = round(
            report[name]["metrics"]["micro_f1"] - baseline_metrics.get("micro_f1", 0.0), 4)
        report[name]["delta_precision"] = round(
            report[name]["metrics"]["micro_precision"] - baseline_metrics.get("micro_precision", 0.0), 4)
        report[name]["delta_recall"] = round(
            report[name]["metrics"]["micro_recall"] - baseline_metrics.get("micro_recall", 0.0), 4)
    with open(os.path.join(args.out, "instrument_external_calibration_eval.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    lines = ["FSD50K / Slakh2100 校准验收（冻结 benchmark v1）",
             "temperature=%.2f" % report["temperature"]]
    for name in ("fsd50k", "slakh2100"):
        base = report[name]["baseline_metrics"]
        cur = report[name]["metrics"]
        lines.append("%s baseline micro_f1=%.4f precision=%.4f recall=%.4f" % (
            name, base.get("micro_f1", 0), base.get("micro_precision", 0), base.get("micro_recall", 0)))
        lines.append("%s calibrated micro_f1=%.4f precision=%.4f recall=%.4f "
                     "delta_f1=%+.4f" % (name, cur["micro_f1"], cur["micro_precision"],
                                         cur["micro_recall"], report[name]["delta_micro_f1"]))
    with open(os.path.join(args.out, "instrument_external_calibration_eval.txt"), "w",
              encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")
    _log("写入 %s" % os.path.join(args.out, "instrument_external_calibration_eval.json"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
