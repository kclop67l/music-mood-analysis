"""OpenMIC 器乐多标签训练（10 秒窗口，masked BCE，20 类独立 sigmoid）。"""

import argparse
import collections
import json
import math
import os
import random
import sys
import time

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import model as instrument_model  # noqa: E402
from instruments.features import FEATURE_NAMES, FEATURE_VERSION  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_DIR = os.path.join(ROOT, "data", "open_datasets", "openmic_2018")


def _log(message):
    sys.stderr.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    sys.stderr.flush()


def load_data(manifest_path, features_path, limit=0, feature_names=None):
    feature_names = feature_names or FEATURE_NAMES
    with open(os.path.join(os.path.dirname(manifest_path), "openmic_classes.json"),
              encoding="utf-8") as handle:
        classes = json.load(handle)["classes"]
    features = {}
    with open(features_path, encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            document = item.get("features") or {}
            windows = document.get("windows") or []
            if not item.get("ok") or not windows:
                continue
            vectors = [window.get("features") or [] for window in windows]
            if not vectors or any(len(vector) != len(feature_names) for vector in vectors):
                continue
            if len(vectors) == 1:
                vector = vectors[0]
            else:
                vector = [sum(values) / len(vectors) for values in zip(*vectors)]
            features[item["sample_key"]] = vector
    rows = []
    import csv
    with open(manifest_path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            sample_key = row.get("sample_key", "")
            if sample_key not in features:
                continue
            observed = set(tag for tag in (row.get("labels_observed") or "").split("|") if tag)
            positive = set(tag for tag in (row.get("labels_positive") or "").split("|") if tag)
            y = [1 if name in positive else 0 for name in classes]
            mask = [1 if name in observed else 0 for name in classes]
            rows.append({
                "sample_key": sample_key,
                "split": row.get("split") or "unknown",
                "x": features[sample_key],
                "y": y,
                "mask": mask,
            })
            if limit and len(rows) >= limit:
                break
    return classes, rows


def normalize_rows(rows, train_rows=None):
    source = train_rows or rows
    if not source:
        raise ValueError("训练特征为空")
    dim = len(source[0]["x"])
    n = float(len(source))
    mean = [sum(row["x"][j] for row in source) / n for j in range(dim)]
    std = []
    for j in range(dim):
        variance = sum((row["x"][j] - mean[j]) ** 2 for row in source) / n
        std.append(math.sqrt(variance) if variance > 1e-12 else 1.0)
    for row in rows:
        row["xn"] = [max(-8.0, min(8.0, (value - mean[j]) / std[j]))
                     for j, value in enumerate(row["x"])]
    return mean, std


def _sig(value):
    if value >= 0:
        z = math.exp(-min(value, 40.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -40.0))
    return z / (1.0 + z)


def _dot(row, values):
    total = 0.0
    for index in range(len(values)):
        total += row[index] * values[index]
    return total


def _forward_one(x, W1, b1, W2, b2):
    hidden = [max(0.0, _dot(W1[i], x) + b1[i]) for i in range(len(W1))]
    probs = [_sig(_dot(W2[k], hidden) + b2[k]) for k in range(len(W2))]
    return hidden, probs


def _masked_loss(probs, y, mask, pos_weights):
    total = 0.0
    for k in range(len(probs)):
        if not mask[k]:
            continue
        p = max(1e-9, min(1.0 - 1e-9, probs[k]))
        weight = pos_weights[k] if y[k] else 1.0
        total -= weight * (y[k] * math.log(p) + (1 - y[k]) * math.log(1.0 - p))
    return total


def _adam_step(param, grad, m, v, step, lr, beta1=0.9, beta2=0.999, eps=1e-8):
    m = beta1 * m + (1.0 - beta1) * grad
    v = beta2 * v + (1.0 - beta2) * grad * grad
    mhat = m / (1.0 - beta1 ** step)
    vhat = v / (1.0 - beta2 ** step)
    param -= lr * mhat / (math.sqrt(vhat) + eps)
    return param, m, v


def compute_pos_weights(rows, n_classes):
    pos = [0] * n_classes
    neg = [0] * n_classes
    for row in rows:
        for k in range(n_classes):
            if not row["mask"][k]:
                continue
            if row["y"][k]:
                pos[k] += 1
            else:
                neg[k] += 1
    weights = []
    for k in range(n_classes):
        weights.append(min(10.0, max(1.0, neg[k] / float(pos[k]))) if pos[k] else 1.0)
    return weights, pos, neg


def average_precision(probs, labels):
    positives = sum(labels)
    if positives == 0:
        return None
    order = sorted(range(len(probs)), key=lambda index: probs[index], reverse=True)
    tp = 0
    precision_sum = 0.0
    for rank, index in enumerate(order, start=1):
        if labels[index]:
            tp += 1
            precision_sum += tp / float(rank)
    return precision_sum / positives


def evaluate(rows, W1, b1, W2, b2, classes, thresholds):
    n_classes = len(classes)
    probs = []
    for row in rows:
        _hidden, p = _forward_one(row["xn"], W1, b1, W2, b2)
        probs.append(p)
    per_class = {}
    micro_tp = micro_fp = micro_fn = 0
    aps = []
    f1s = []
    for k, name in enumerate(classes):
        observed = [index for index, row in enumerate(rows) if row["mask"][k]]
        labels = [rows[index]["y"][k] for index in observed]
        scores = [probs[index][k] for index in observed]
        threshold = thresholds[k] if k < len(thresholds) else 0.5
        tp = fp = fn = 0
        for score, label in zip(scores, labels):
            pred = 1 if score >= threshold else 0
            if pred and label:
                tp += 1
            elif pred:
                fp += 1
            elif label:
                fn += 1
        precision = tp / float(tp + fp) if tp + fp else 0.0
        recall = tp / float(tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        if labels:
            f1s.append(f1)
        ap = average_precision(scores, labels)
        if ap is not None:
            aps.append(ap)
        micro_tp += tp
        micro_fp += fp
        micro_fn += fn
        per_class[name] = {
            "observed": len(observed), "positive": sum(labels),
            "threshold": round(threshold, 3), "tp": tp, "fp": fp, "fn": fn,
            "precision": round(precision, 4), "recall": round(recall, 4),
            "f1": round(f1, 4), "ap": round(ap, 4) if ap is not None else None,
        }
    micro_precision = micro_tp / float(micro_tp + micro_fp) if micro_tp + micro_fp else 0.0
    micro_recall = micro_tp / float(micro_tp + micro_fn) if micro_tp + micro_fn else 0.0
    micro_f1 = (2 * micro_precision * micro_recall / (micro_precision + micro_recall)
                if micro_precision + micro_recall else 0.0)
    return {
        "n": len(rows),
        "micro_f1": round(micro_f1, 4),
        "micro_precision": round(micro_precision, 4),
        "micro_recall": round(micro_recall, 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "mAP": round(sum(aps) / len(aps), 4) if aps else 0.0,
        "per_class": per_class,
    }, probs


def calibrate(rows, probs, classes):
    thresholds = [0.5] * len(classes)
    for k in range(len(classes)):
        observed = [index for index, row in enumerate(rows) if row["mask"][k]]
        labels = [rows[index]["y"][k] for index in observed]
        scores = [probs[index][k] for index in observed]
        if not labels or sum(labels) == 0:
            continue
        best_t = 0.5
        best_f1 = -1.0
        for step in range(1, 20):
            threshold = step / 20.0
            tp = fp = fn = 0
            for score, label in zip(scores, labels):
                pred = 1 if score >= threshold else 0
                if pred and label:
                    tp += 1
                elif pred:
                    fp += 1
                elif label:
                    fn += 1
            f1 = 2 * tp / float(2 * tp + fp + fn) if tp else 0.0
            if f1 > best_f1 or (abs(f1 - best_f1) < 1e-9
                                and abs(threshold - 0.5) < abs(best_t - 0.5)):
                best_f1 = f1
                best_t = threshold
        thresholds[k] = best_t
    return thresholds


def train(rows, classes, hidden=32, epochs=20, batch_size=64, lr=0.005,
          l2=1e-4, seed=42, log=print, input_noise=0.0, pos_weight_power=1.0):
    train_rows = [row for row in rows if row["split"] == "train"]
    val_rows = [row for row in rows if row["split"] == "val"]
    if not train_rows:
        raise ValueError("train split 为空")
    rng = random.Random(seed)
    d = len(train_rows[0]["xn"])
    c = len(classes)
    h = max(1, int(hidden))
    W1 = [[rng.gauss(0.0, math.sqrt(2.0 / d)) for _ in range(d)] for _ in range(h)]
    b1 = [0.0] * h
    W2 = [[rng.gauss(0.0, math.sqrt(2.0 / h)) for _ in range(h)] for _ in range(c)]
    b2 = [0.0] * c
    mW1 = [[0.0] * d for _ in range(h)]
    vW1 = [[0.0] * d for _ in range(h)]
    mb1 = [0.0] * h
    vb1 = [0.0] * h
    mW2 = [[0.0] * h for _ in range(c)]
    vW2 = [[0.0] * h for _ in range(c)]
    mb2 = [0.0] * c
    vb2 = [0.0] * c
    pos_weights, _pos, _neg = compute_pos_weights(train_rows, c)
    if pos_weight_power != 1.0:
        pos_weights = [max(1.0, weight ** float(pos_weight_power))
                       for weight in pos_weights]
    step = 0
    best = None
    patience = 0
    history = []
    for epoch in range(1, epochs + 1):
        order = list(range(len(train_rows)))
        rng.shuffle(order)
        total_loss = 0.0
        for start in range(0, len(order), batch_size):
            batch = order[start:start + batch_size]
            gW1 = [[0.0] * d for _ in range(h)]
            gb1 = [0.0] * h
            gW2 = [[0.0] * h for _ in range(c)]
            gb2 = [0.0] * c
            for index in batch:
                row = train_rows[index]
                x = row["xn"]
                if input_noise:
                    x = [value + rng.gauss(0.0, float(input_noise)) for value in x]
                y = row["y"]
                mask = row["mask"]
                hidden_values, probs = _forward_one(x, W1, b1, W2, b2)
                total_loss += _masked_loss(probs, y, mask, pos_weights)
                err2 = [0.0] * c
                for k in range(c):
                    if not mask[k]:
                        continue
                    weight = pos_weights[k] if y[k] else 1.0
                    err = (probs[k] - y[k]) * weight
                    err2[k] = err
                    gb2[k] += err
                    for j in range(h):
                        gW2[k][j] += err * hidden_values[j]
                hidden_err = [0.0] * h
                for k in range(c):
                    if not err2[k]:
                        continue
                    for j in range(h):
                        hidden_err[j] += err2[k] * W2[k][j]
                for j in range(h):
                    if hidden_values[j] <= 0.0:
                        hidden_err[j] = 0.0
                    gb1[j] += hidden_err[j]
                    for i in range(d):
                        gW1[j][i] += hidden_err[j] * x[i]
            batch_n = float(len(batch))
            step += 1
            for j in range(h):
                b1[j], mb1[j], vb1[j] = _adam_step(
                    b1[j], gb1[j] / batch_n, mb1[j], vb1[j], step, lr)
                for i in range(d):
                    grad = gW1[j][i] / batch_n + l2 * W1[j][i]
                    W1[j][i], mW1[j][i], vW1[j][i] = _adam_step(
                        W1[j][i], grad, mW1[j][i], vW1[j][i], step, lr)
            for k in range(c):
                b2[k], mb2[k], vb2[k] = _adam_step(
                    b2[k], gb2[k] / batch_n, mb2[k], vb2[k], step, lr)
                for j in range(h):
                    grad = gW2[k][j] / batch_n + l2 * W2[k][j]
                    W2[k][j], mW2[k][j], vW2[k][j] = _adam_step(
                        W2[k][j], grad, mW2[k][j], vW2[k][j], step, lr)
        val_metrics, val_probs = evaluate(val_rows, W1, b1, W2, b2, classes, [0.5] * c)
        key = val_metrics["mAP"]
        if best is None or key > best + 1e-6:
            best = key
            best_weights = ([row[:] for row in W1], b1[:], [row[:] for row in W2], b2[:])
            patience = 0
        else:
            patience += 1
        history.append({"epoch": epoch, "loss": round(total_loss / max(1, len(order)), 4),
                        "val_mAP": val_metrics["mAP"],
                        "val_micro_f1": val_metrics["micro_f1"],
                        "val_macro_f1": val_metrics["macro_f1"]})
        if epoch == 1 or epoch == epochs or epoch % 5 == 0:
            log("epoch %d/%d loss=%.4f val_mAP=%.4f micro_f1=%.4f macro_f1=%.4f" % (
                epoch, epochs, total_loss / max(1, len(order)), val_metrics["mAP"],
                val_metrics["micro_f1"], val_metrics["macro_f1"]))
        if patience >= 5:
            log("early stop at epoch %d" % epoch)
            break
    W1, b1, W2, b2 = best_weights
    val_metrics, val_probs = evaluate(val_rows, W1, b1, W2, b2, classes, [0.5] * c)
    thresholds = calibrate(val_rows, val_probs, classes)
    val_calibrated, _ = evaluate(val_rows, W1, b1, W2, b2, classes, thresholds)
    test_rows = [row for row in rows if row["split"] == "test"]
    test_metrics, _ = evaluate(test_rows, W1, b1, W2, b2, classes, thresholds)
    return W1, b1, W2, b2, thresholds, pos_weights, history, {
        "val": val_calibrated, "test": test_metrics,
    }


def write_report(path, classes, thresholds, metrics):
    lines = ["OpenMIC 器乐多标签模型报告", ""]
    for split in ("val", "test"):
        item = metrics.get(split, {})
        lines.append("[%s] n=%s micro_f1=%.4f micro_precision=%.4f micro_recall=%.4f "
                     "macro_f1=%.4f mAP=%.4f" % (
                         split, item.get("n"), item.get("micro_f1", 0.0),
                         item.get("micro_precision", 0.0), item.get("micro_recall", 0.0),
                         item.get("macro_f1", 0.0), item.get("mAP", 0.0)))
    lines.append("")
    lines.append("阈值与每类 test 指标：")
    for index, name in enumerate(classes):
        item = metrics.get("test", {}).get("per_class", {}).get(name, {})
        lines.append("%-16s threshold=%.2f support=%s precision=%.3f recall=%.3f "
                     "f1=%.3f ap=%.3f" % (
                         name, thresholds[index], item.get("positive"),
                         item.get("precision", 0.0), item.get("recall", 0.0),
                         item.get("f1", 0.0),
                         item.get("ap") if item.get("ap") is not None else 0.0))
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="OpenMIC 器乐多标签训练")
    parser.add_argument("--manifest", default=os.path.join(DEFAULT_DIR, "openmic_manifest.csv"))
    parser.add_argument("--features", default=os.path.join(DEFAULT_DIR, "openmic_features.jsonl"))
    parser.add_argument("--feature-set", choices=("v1", "v2", "v3"), default="v1",
                        help="特征版本：v1=42 维，v2=54 维，v3=69 维实验特征")
    parser.add_argument("--out", default=DEFAULT_DIR)
    parser.add_argument("--hidden", type=int, default=32)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--lr", type=float, default=0.005)
    parser.add_argument("--l2", type=float, default=1e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--input-noise", type=float, default=0.0)
    parser.add_argument("--pos-weight-power", type=float, default=1.0)
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)
    if args.feature_set == "v3":
        from instruments import features_v3 as instrument_features_v3
        feature_names = instrument_features_v3.FEATURE_NAMES
        feature_version = instrument_features_v3.FEATURE_VERSION
    elif args.feature_set == "v2":
        from instruments import features_v2 as instrument_features_v2
        feature_names = instrument_features_v2.FEATURE_NAMES
        feature_version = instrument_features_v2.FEATURE_VERSION
    else:
        feature_names = FEATURE_NAMES
        feature_version = FEATURE_VERSION
    classes, rows = load_data(args.manifest, args.features, args.limit,
                              feature_names=feature_names)
    if not rows:
        _log("没有可用样本")
        return 2
    train_rows = [row for row in rows if row["split"] == "train"]
    mean, std = normalize_rows(rows, train_rows)
    _log("数据：%d（train=%d val=%d test=%d），特征=%d，类别=%d" % (
        len(rows), sum(1 for row in rows if row["split"] == "train"),
        sum(1 for row in rows if row["split"] == "val"),
        sum(1 for row in rows if row["split"] == "test"),
        len(feature_names), len(classes)))
    os.makedirs(args.out, exist_ok=True)
    log_path = os.path.join(args.out, "instrument_training.log")
    def log(message):
        _log(message)
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write("[%s] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), message))
    W1, b1, W2, b2, thresholds, pos_weights, history, metrics = train(
        rows, classes, hidden=args.hidden, epochs=args.epochs,
        batch_size=args.batch_size, lr=args.lr, l2=args.l2, seed=args.seed,
        log=log, input_noise=args.input_noise, pos_weight_power=args.pos_weight_power)
    model = {
        "kind": "instrument-model",
        "version": __version__,
        "model_type": "mlp",
        "feature_version": feature_version,
        "feature_names": list(feature_names),
        "classes": classes,
        "hidden": args.hidden,
        "feature_mean": mean,
        "feature_std": std,
        "W1": W1, "b1": b1, "W2": W2, "b2": b2,
        "thresholds": thresholds,
        "pos_weights": pos_weights,
        "hyperparameters": {
            "epochs": args.epochs, "batch_size": args.batch_size,
            "lr": args.lr, "l2": args.l2, "seed": args.seed,
            "input_noise": args.input_noise, "pos_weight_power": args.pos_weight_power,
        },
        "history": history,
        "metrics": metrics,
    }
    with open(os.path.join(args.out, "instrument_model.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump(model, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with open(os.path.join(args.out, "instrument_metrics.json"), "w",
              encoding="utf-8", newline="\n") as handle:
        json.dump({"version": __version__, "classes": classes, "thresholds": thresholds,
                   "metrics": metrics, "history": history}, handle,
                  ensure_ascii=False, indent=2)
        handle.write("\n")
    write_report(os.path.join(args.out, "instrument_report.txt"), classes,
                 thresholds, metrics)
    log("完成：val micro_f1=%.4f macro_f1=%.4f mAP=%.4f；test micro_f1=%.4f macro_f1=%.4f mAP=%.4f" % (
        metrics["val"]["micro_f1"], metrics["val"]["macro_f1"], metrics["val"]["mAP"],
        metrics["test"]["micro_f1"], metrics["test"]["macro_f1"], metrics["test"]["mAP"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
