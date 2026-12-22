"""标签系统训练入口：整理样本、按歌手分组、缓存声学特征并顺序训练两套标签任务。"""

import argparse
import collections
import concurrent.futures
import csv
import hashlib
import json
import math
import os
import random
import sys
import time
import traceback

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import audio_features, audio_mood, descriptors  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_OUT = os.path.join(ROOT, "data", "training", "label_system")
SPLITS = ("train", "val", "test")
SPLIT_RATIOS = {"train": 0.70, "val": 0.15, "test": 0.15}
ARTIST_FIELDS = (
    "track_id", "artist_id", "title", "artist", "audio_path",
    "split", "target_tag", "tags", "labels", "license", "license_url",
)

RAW_FEATURES = (
    "duration", "analyzed_seconds", "tempo_bpm", "tempo_strength",
    "onset_rate", "rms_db", "frame_dynamic_db", "dynamic_db",
    "centroid_hz", "low_ratio", "high_ratio", "zcr", "flux",
    "key_corr", "mode_strength", "flatness", "harmonicity", "peak_count",
    "floor_flatness", "chroma_entropy", "clipping_ratio", "peak_dbfs",
    "dc_offset", "silence_ratio", "attack_ms", "decay_s", "trend_slope",
    "rise_seconds", "rise_gain_db", "rise_strength",
)
DERIVED_FEATURES = (
    "valence", "arousal", "intensity", "confidence", "energy", "tension",
    "axis_brightness", "axis_harmonic", "axis_grain", "axis_attack",
    "axis_low", "axis_energy", "mode_signal", "tempo_log", "centroid_log",
)
FEATURE_NAMES = RAW_FEATURES + DERIVED_FEATURES
FEATURE_SET_VERSION = "label-features-v1"


def _stamp():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def write_log(handle, message):
    line = "[%s] %s" % (_stamp(), message)
    if handle:
        handle.write(line + "\n")
        handle.flush()
    sys.stderr.write(line + "\n")
    sys.stderr.flush()


def _emit_progress(message, tty):
    if tty:
        sys.stderr.write("\r" + message + "\033[K")
    else:
        sys.stderr.write(message + "\n")
    sys.stderr.flush()


def _atomic_json(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def _write_csv(path, rows):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ARTIST_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            out = dict(row)
            out["labels"] = "|".join(row.get("labels") or [])
            writer.writerow(out)


def _hash_key(value, seed):
    return hashlib.sha1(("%s|%s" % (seed, value)).encode("utf-8")).hexdigest()


def load_task_rows(path, task, data_dir):
    rows = []
    missing = 0
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if (row.get("status") or "").strip() not in ("downloaded", "exists"):
                continue
            track_id = (row.get("track_id") or "").strip()
            if not track_id:
                continue
            audio_path = (row.get("audio_path") or "").strip()
            if audio_path and not os.path.isabs(audio_path):
                audio_path = os.path.join(data_dir, audio_path)
            if not audio_path or not os.path.isfile(audio_path):
                missing += 1
                continue
            if task == "single":
                tags = [row.get("target_tag") or ""]
            else:
                tags = (row.get("tags") or "").split("|")
            tags = [tag.strip() for tag in tags if tag.strip()]
            if not tags:
                continue
            rows.append({
                "track_id": track_id,
                "artist_id": (row.get("artist_id") or "").strip(),
                "title": (row.get("title") or "").strip(),
                "artist": (row.get("artist") or "").strip(),
                "audio_path": audio_path,
                "split": "",
                "target_tag": (row.get("target_tag") or "").strip(),
                "tags": (row.get("tags") or "").strip(),
                "labels": tags,
                "license": (row.get("license") or "").strip(),
                "license_url": (row.get("license_url") or "").strip(),
            })
    return rows, missing


def assign_artist_splits(tracks, artist_of, labels, seed=42):
    """按歌手分组做标签近似分层划分；同一歌手只进入一个 split。"""
    artist_data = {}
    for track_id, label_set in tracks.items():
        artist = artist_of.get(track_id) or "unknown"
        item = artist_data.setdefault(artist, {"tracks": set(), "labels": collections.Counter()})
        item["tracks"].add(track_id)
        item["labels"].update(label_set)
    label_total = collections.Counter()
    for item in artist_data.values():
        label_total.update(item["labels"])
    total = len(tracks)
    target_tracks = {split: total * ratio for split, ratio in SPLIT_RATIOS.items()}
    target_labels = {
        split: {label: label_total.get(label, 0) * ratio
                for label in labels}
        for split, ratio in SPLIT_RATIOS.items()
    }
    current_tracks = dict((split, 0) for split in SPLITS)
    current_labels = dict((split, collections.Counter()) for split in SPLITS)

    def delta(split, data):
        n_tracks = len(data["tracks"])
        before_t = current_tracks[split] - target_tracks[split]
        after_t = current_tracks[split] + n_tracks - target_tracks[split]
        value = (after_t * after_t - before_t * before_t) / float(total + 1)
        for label, count in data["labels"].items():
            before_l = current_labels[split].get(label, 0) - target_labels[split].get(label, 0.0)
            after_l = (current_labels[split].get(label, 0) + count
                       - target_labels[split].get(label, 0.0))
            value += 2.0 * (after_l * after_l - before_l * before_l) / float(
                label_total.get(label, 0) + 1)
        return value

    def move(artist, old, new):
        data = artist_data[artist]
        current_tracks[old] -= len(data["tracks"])
        current_tracks[new] += len(data["tracks"])
        current_labels[old].subtract(data["labels"])
        current_labels[new].update(data["labels"])

    order = sorted(
        artist_data,
        key=lambda artist: (
            min((label_total.get(label, 0) for label in artist_data[artist]["labels"]),
                default=0),
            _hash_key(artist, seed),
        ),
    )
    split_of = {}
    for artist in order:
        best = min(SPLITS, key=lambda split: delta(split, artist_data[artist]))
        split_of[artist] = best
        data = artist_data[artist]
        current_tracks[best] += len(data["tracks"])
        current_labels[best].update(data["labels"])

    # 尽量让验证/测试也覆盖稀有标签；移动前保证训练集不会失去某个标签。
    for target in ("val", "test"):
        for label in labels:
            if current_labels[target].get(label, 0) > 0:
                continue
            candidates = [
                artist for artist, split in split_of.items()
                if split == "train" and artist_data[artist]["labels"].get(label, 0) > 0
            ]
            candidates.sort(key=lambda artist: (
                len(artist_data[artist]["tracks"]),
                -artist_data[artist]["labels"].get(label, 0),
                _hash_key(artist, seed),
            ))
            for artist in candidates:
                data = artist_data[artist]
                if any(current_labels["train"].get(other, 0) - count <= 0
                       for other, count in data["labels"].items()):
                    continue
                move(artist, "train", target)
                split_of[artist] = target
                break

    report = {
        "artists": {
            split: sum(1 for value in split_of.values() if value == split)
            for split in SPLITS
        },
        "tracks": dict(current_tracks),
        "labels": {
            split: dict(current_labels[split])
            for split in SPLITS
        },
        "missing_labels": {
            split: sorted(label for label in labels
                          if current_labels[split].get(label, 0) <= 0)
            for split in SPLITS
        },
        "ratio_target": dict(SPLIT_RATIOS),
    }
    return split_of, report


def prepare_datasets(data_dir, single_path, multi_path, out_dir, seed=42):
    single_rows, single_missing = load_task_rows(single_path, "single", data_dir)
    multi_rows, multi_missing = load_task_rows(multi_path, "multi", data_dir)
    if not single_rows or not multi_rows:
        raise ValueError("单标签或多标签成功样本为空")
    labels = sorted({tag for row in single_rows + multi_rows for tag in row["labels"]})
    tracks = {}
    artist_of = {}
    for row in single_rows + multi_rows:
        track_id = row["track_id"]
        tracks.setdefault(track_id, set()).update(row["labels"])
        artist_of.setdefault(track_id, row["artist_id"] or row["artist"] or "unknown")
    split_of, split_report = assign_artist_splits(tracks, artist_of, labels, seed=seed)
    for row in single_rows + multi_rows:
        row["split"] = split_of.get(row["artist_id"] or row["artist"] or "unknown", "train")

    os.makedirs(out_dir, exist_ok=True)
    splits_dir = os.path.join(out_dir, "splits")
    os.makedirs(splits_dir, exist_ok=True)
    _write_csv(os.path.join(splits_dir, "single_samples.csv"), single_rows)
    _write_csv(os.path.join(splits_dir, "multi_samples.csv"), multi_rows)
    for task, rows in (("single", single_rows), ("multi", multi_rows)):
        for split in SPLITS:
            _write_csv(os.path.join(splits_dir, "%s_%s.csv" % (task, split)),
                       [row for row in rows if row["split"] == split])
    with open(os.path.join(splits_dir, "artist_splits.csv"), "w",
              encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["artist_id", "split", "tracks", "unique_labels"])
        for artist in sorted(split_of):
            data = split_of[artist]
            artist_tracks = [track_id for track_id, value in artist_of.items()
                             if value == artist and track_id in tracks]
            unique_labels = set()
            for track_id in artist_tracks:
                unique_labels.update(tracks[track_id])
            writer.writerow([artist, data, len(artist_tracks), len(unique_labels)])

    summary = {
        "version": __version__,
        "feature_set": FEATURE_SET_VERSION,
        "single_rows": len(single_rows),
        "multi_rows": len(multi_rows),
        "unique_tracks": len(tracks),
        "unique_artists": len(split_of),
        "missing_audio": {"single": single_missing, "multi": multi_missing},
        "labels": labels,
        "label_counts": {
            "single": dict(collections.Counter(tag for row in single_rows for tag in row["labels"])),
            "multi": dict(collections.Counter(tag for row in multi_rows for tag in row["labels"])),
        },
        "splits": split_report,
        "label_short_names": {tag: tag.split("---", 1)[-1] for tag in labels},
    }
    _atomic_json(os.path.join(out_dir, "labels.json"), summary)
    _atomic_json(os.path.join(out_dir, "split_summary.json"), summary)
    return {
        "rows": {"single": single_rows, "multi": multi_rows},
        "labels": labels,
        "summary": summary,
    }


def feature_vector(features):
    values = [float(getattr(features, name, 0.0) or 0.0) for name in RAW_FEATURES]
    valence, arousal, intensity, confidence = audio_mood.scores(features)
    axes = descriptors.timbre_axes(features) or {}
    derived = [
        valence, arousal, intensity, confidence,
        descriptors.energy(features),
        descriptors.tension(features),
        axes.get("明亮度", 0.0),
        axes.get("谐波性", 0.0),
        axes.get("颗粒", 0.0),
        axes.get("起音", 0.0),
        axes.get("低频", 0.0),
        axes.get("能量", 0.0),
    ]
    mode_signal = 0.0
    if features.mode == "major":
        mode_signal = features.mode_strength
    elif features.mode == "minor":
        mode_signal = -features.mode_strength
    derived.extend([
        mode_signal,
        math.log1p(max(0.0, float(features.tempo_bpm or 0.0))),
        math.log1p(max(0.0, float(features.centroid_hz or 0.0))),
    ])
    values.extend(derived)
    clean = []
    for value in values:
        if not math.isfinite(value):
            value = 0.0
        clean.append(float(value))
    return clean


def extract_one(task):
    track_id, audio_path, seconds, full = task
    try:
        use_full = bool(full or seconds is None or float(seconds) <= 0)
        features = audio_features.extract(
            audio_path,
            max_seconds=None if use_full else float(seconds),
            full=use_full,
        )
        return {"track_id": track_id, "ok": True, "features": feature_vector(features)}
    except Exception as exc:  # 单个坏文件不应终止整批训练
        return {"track_id": track_id, "ok": False, "error": str(exc)}


def load_feature_cache(path):
    cache = {}
    if not os.path.isfile(path):
        return cache
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if (item.get("ok") and item.get("track_id")
                    and len(item.get("features") or []) == len(FEATURE_NAMES)):
                cache[item["track_id"]] = item
    return cache


def feature_cache_path(out_dir, seconds, full):
    if full or seconds is None or float(seconds) <= 0:
        tag = "full"
    else:
        tag = "%gs" % float(seconds)
    return os.path.join(out_dir, "features_%s_%s.jsonl" % (FEATURE_SET_VERSION, tag))


def run_feature_extraction(tasks, out_dir, seconds, full, jobs, log_handle):
    cache_path = feature_cache_path(out_dir, seconds, full)
    cache = load_feature_cache(cache_path)
    pending = [(track_id, audio_path, seconds, full)
               for track_id, audio_path in tasks
               if track_id not in cache]
    total = len(tasks)
    done = total - len(pending)
    errors = 0
    started = time.time()
    tty = sys.stderr.isatty()
    write_log(log_handle, "特征任务：总数 %d，已缓存 %d，待提取 %d" % (
        total, done, len(pending)))
    if pending:
        os.makedirs(out_dir, exist_ok=True)
        handle = open(cache_path, "a", encoding="utf-8", newline="\n")
        try:
            def accept(result):
                nonlocal done, errors
                done += 1
                if result.get("ok") and len(result.get("features") or []) == len(FEATURE_NAMES):
                    cache[result["track_id"]] = result
                    handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                    handle.flush()
                else:
                    errors += 1
                    if errors <= 20:
                        write_log(log_handle, "特征失败 %s: %s" % (
                            result.get("track_id"), result.get("error", "未知错误")))
                elapsed = time.time() - started
                eta = elapsed / max(1, done) * max(0, total - done)
                current = os.path.basename(result.get("track_id") or "")
                _emit_progress(
                    "[特征 %d/%d] %5.1f%% | 错误 %d | 已用 %s | 预计剩余 %s | %s" % (
                        done, total, 100.0 * done / max(1, total), errors,
                        _duration(elapsed), _duration(eta), current),
                    tty)
                if done % 25 == 0 or done == total:
                    write_log(log_handle, "特征进度 %d/%d 错误=%d" % (done, total, errors))

            if jobs <= 1 or len(pending) == 1:
                for task in pending:
                    accept(extract_one(task))
            else:
                try:
                    with concurrent.futures.ProcessPoolExecutor(max_workers=jobs) as pool:
                        futures = {pool.submit(extract_one, task): task for task in pending}
                        for future in concurrent.futures.as_completed(futures):
                            try:
                                result = future.result()
                            except Exception as exc:
                                task = futures[future]
                                result = {"track_id": task[0], "ok": False, "error": str(exc)}
                            accept(result)
                except (PermissionError, OSError) as exc:
                    write_log(log_handle, "多进程特征提取不可用（%s），回退串行；"
                              "建议在普通终端使用 --jobs 加快。" % exc)
                    for task in pending:
                        accept(extract_one(task))
        finally:
            handle.close()
            if tty:
                sys.stderr.write("\n")
                sys.stderr.flush()
    return cache, cache_path, errors


def _duration(seconds):
    seconds = max(0, int(seconds))
    return "%02d:%02d:%02d" % (seconds // 3600, (seconds % 3600) // 60, seconds % 60)


def fit_normalizer(rows):
    if not rows:
        raise ValueError("训练特征为空")
    dim = len(rows[0])
    n = float(len(rows))
    mean = [sum(row[j] for row in rows) / n for j in range(dim)]
    std = []
    for j in range(dim):
        variance = sum((row[j] - mean[j]) ** 2 for row in rows) / n
        std.append(math.sqrt(variance) if variance > 1e-12 else 1.0)
    return mean, std


def normalize_row(row, mean, std):
    return [max(-8.0, min(8.0, (value - mean[j]) / std[j]))
            for j, value in enumerate(row)]


def build_dataset(rows, task, labels, cache):
    label_index = {label: index for index, label in enumerate(labels)}
    by_split = {split: {"x": [], "y": [], "rows": []} for split in SPLITS}
    skipped = 0
    for row in rows:
        item = cache.get(row["track_id"])
        if not item:
            skipped += 1
            continue
        target = by_split[row["split"]]
        target["x"].append(item["features"])
        target["rows"].append(row)
        if task == "single":
            target["y"].append(label_index.get(row["target_tag"], -1))
        else:
            target["y"].append([1 if label in row["labels"] else 0 for label in labels])
    for split in SPLITS:
        data = by_split[split]
        if task == "single":
            pairs = [(x, y) for x, y in zip(data["x"], data["y"]) if y >= 0]
            data["x"] = [x for x, _ in pairs]
            data["y"] = [y for _, y in pairs]
    return by_split, skipped


def _dot(weights, values):
    total = 0.0
    for index in range(len(values)):
        total += weights[index] * values[index]
    return total


def _softmax(logits):
    top = max(logits)
    exps = [math.exp(value - top) for value in logits]
    total = sum(exps) or 1.0
    return [value / total for value in exps]


def _sigmoid(value):
    if value >= 0:
        z = math.exp(-min(value, 40.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -40.0))
    return z / (1.0 + z)


def _evaluate_single(xs, ys, weights, bias, labels):
    n = len(xs)
    if not n:
        return {"n": 0, "accuracy": 0.0, "top3": 0.0, "macro_f1": 0.0, "per_label": {}}
    correct = 0
    top3 = 0
    loss = 0.0
    tp = [0] * len(labels)
    pred_count = [0] * len(labels)
    support = [0] * len(labels)
    for x, y in zip(xs, ys):
        probs = _softmax([bias[k] + _dot(weights[k], x) for k in range(len(labels))])
        order = sorted(range(len(labels)), key=lambda k: probs[k], reverse=True)
        pred = order[0]
        correct += 1 if pred == y else 0
        top3 += 1 if y in order[:3] else 0
        loss -= math.log(max(probs[y], 1e-12))
        pred_count[pred] += 1
        support[y] += 1
        if pred == y:
            tp[y] += 1
    per_label = {}
    f1s = []
    for k, label in enumerate(labels):
        prec = tp[k] / float(pred_count[k]) if pred_count[k] else 0.0
        rec = tp[k] / float(support[k]) if support[k] else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        if support[k]:
            f1s.append(f1)
        per_label[label] = {
            "support": support[k], "predicted": pred_count[k],
            "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
        }
    return {
        "n": n, "loss": round(loss / n, 4), "accuracy": round(correct / n, 4),
        "top3": round(top3 / n, 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "per_label": per_label,
    }


def _evaluate_multi(xs, ys, weights, bias, labels, thresholds):
    n = len(xs)
    if not n:
        return {"n": 0, "micro_f1": 0.0, "macro_f1": 0.0, "subset_accuracy": 0.0,
                "per_label": {}}
    tp = [0] * len(labels)
    fp = [0] * len(labels)
    fn = [0] * len(labels)
    support = [0] * len(labels)
    exact = 0
    for x, y in zip(xs, ys):
        pred = [1 if _sigmoid(bias[k] + _dot(weights[k], x)) >= thresholds[k] else 0
                for k in range(len(labels))]
        if pred == y:
            exact += 1
        for k in range(len(labels)):
            if y[k]:
                support[k] += 1
            if pred[k] and y[k]:
                tp[k] += 1
            elif pred[k]:
                fp[k] += 1
            elif y[k]:
                fn[k] += 1
    per_label = {}
    f1s = []
    for k, label in enumerate(labels):
        prec = tp[k] / float(tp[k] + fp[k]) if tp[k] + fp[k] else 0.0
        rec = tp[k] / float(tp[k] + fn[k]) if tp[k] + fn[k] else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        if support[k]:
            f1s.append(f1)
        per_label[label] = {
            "support": support[k], "tp": tp[k], "fp": fp[k], "fn": fn[k],
            "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4),
        }
    micro_tp = sum(tp)
    micro_fp = sum(fp)
    micro_fn = sum(fn)
    micro_prec = micro_tp / float(micro_tp + micro_fp) if micro_tp + micro_fp else 0.0
    micro_rec = micro_tp / float(micro_tp + micro_fn) if micro_tp + micro_fn else 0.0
    micro_f1 = (2 * micro_prec * micro_rec / (micro_prec + micro_rec)
                if micro_prec + micro_rec else 0.0)
    return {
        "n": n, "micro_f1": round(micro_f1, 4),
        "macro_f1": round(sum(f1s) / len(f1s), 4) if f1s else 0.0,
        "subset_accuracy": round(exact / float(n), 4),
        "per_label": per_label,
    }


def _adam_step(param, grad, m, v, step, lr, beta1=0.9, beta2=0.999, eps=1e-8):
    m = beta1 * m + (1.0 - beta1) * grad
    v = beta2 * v + (1.0 - beta2) * grad * grad
    mhat = m / (1.0 - beta1 ** step)
    vhat = v / (1.0 - beta2 ** step)
    param -= lr * mhat / (math.sqrt(vhat) + eps)
    return param, m, v


def train_softmax(xs, ys, n_labels, epochs=40, lr=0.01, batch_size=32, l2=1e-4,
                  seed=42, class_weights=None, xs_val=None, ys_val=None,
                  log_prefix="单标签", log_handle=None):
    n = len(xs)
    dim = len(xs[0])
    rng = random.Random(seed)
    weights = [[rng.gauss(0.0, 0.01) for _ in range(dim)] for _ in range(n_labels)]
    bias = [0.0] * n_labels
    mw = [[0.0] * dim for _ in range(n_labels)]
    vw = [[0.0] * dim for _ in range(n_labels)]
    mb = [0.0] * n_labels
    vb = [0.0] * n_labels
    step = 0
    best_weights = [row[:] for row in weights]
    best_bias = bias[:]
    best_loss = None
    patience = 0
    history = []
    for epoch in range(1, epochs + 1):
        order = list(range(n))
        rng.shuffle(order)
        total_loss = 0.0
        for start in range(0, n, batch_size):
            batch = order[start:start + batch_size]
            gw = [[0.0] * dim for _ in range(n_labels)]
            gb = [0.0] * n_labels
            for index in batch:
                x = xs[index]
                y = ys[index]
                probs = _softmax([bias[k] + _dot(weights[k], x)
                                  for k in range(n_labels)])
                weight = class_weights[y] if class_weights else 1.0
                total_loss -= weight * math.log(max(probs[y], 1e-12))
                for k in range(n_labels):
                    err = (probs[k] - (1.0 if k == y else 0.0)) * weight
                    gb[k] += err
                    gwk = gw[k]
                    wk = weights[k]
                    for j in range(dim):
                        gwk[j] += err * x[j]
            batch_n = float(len(batch))
            step += 1
            for k in range(n_labels):
                bias[k], mb[k], vb[k] = _adam_step(
                    bias[k], gb[k] / batch_n, mb[k], vb[k], step, lr)
                for j in range(dim):
                    grad = gw[k][j] / batch_n + l2 * weights[k][j]
                    weights[k][j], mw[k][j], vw[k][j] = _adam_step(
                        weights[k][j], grad, mw[k][j], vw[k][j], step, lr)
        val_metrics = (_evaluate_single(xs_val, ys_val, weights, bias, list(range(n_labels)))
                       if xs_val else None)
        if val_metrics and val_metrics["n"]:
            key = val_metrics["loss"]
            if best_loss is None or key < best_loss - 1e-6:
                best_loss = key
                best_weights = [row[:] for row in weights]
                best_bias = bias[:]
                patience = 0
            else:
                patience += 1
        else:
            best_weights = [row[:] for row in weights]
            best_bias = bias[:]
            patience = 0
        history.append({
            "epoch": epoch,
            "train_loss": round(total_loss / max(1, n), 4),
            "val_loss": val_metrics["loss"] if val_metrics else None,
            "val_accuracy": val_metrics["accuracy"] if val_metrics else None,
        })
        if epoch == 1 or epoch == epochs or epoch % 5 == 0:
            write_log(log_handle, "%s epoch %d/%d loss=%.4f val_acc=%s" % (
                log_prefix, epoch, epochs, total_loss / max(1, n),
                ("%.4f" % val_metrics["accuracy"]) if val_metrics else "-"))
        if val_metrics and patience >= 8:
            write_log(log_handle, "%s 提前停止：连续 8 轮验证损失未改善" % log_prefix)
            break
    return best_weights, best_bias, history


def calibrate_thresholds(probabilities, ys, n_labels):
    thresholds = [0.5] * n_labels
    for k in range(n_labels):
        positives = sum(1 for y in ys if y[k])
        if positives == 0:
            continue
        best_t = 0.5
        best_f1 = -1.0
        for step in range(1, 20):
            threshold = step / 20.0
            tp = fp = fn = 0
            for probs, y in zip(probabilities, ys):
                pred = probs[k] >= threshold
                if pred and y[k]:
                    tp += 1
                elif pred:
                    fp += 1
                elif y[k]:
                    fn += 1
            f1 = 2 * tp / float(2 * tp + fp + fn) if tp else 0.0
            if f1 > best_f1 or (abs(f1 - best_f1) < 1e-9 and abs(threshold - 0.5) < abs(best_t - 0.5)):
                best_f1 = f1
                best_t = threshold
        thresholds[k] = best_t
    return thresholds


def train_sigmoid(xs, ys, n_labels, epochs=45, lr=0.01, batch_size=32, l2=1e-4,
                  seed=42, pos_weights=None, xs_val=None, ys_val=None,
                  initial=None, log_prefix="多标签", log_handle=None):
    n = len(xs)
    dim = len(xs[0])
    rng = random.Random(seed)
    if initial is not None:
        weights = [row[:] for row in initial[0]]
        bias = initial[1][:]
    else:
        weights = [[rng.gauss(0.0, 0.01) for _ in range(dim)] for _ in range(n_labels)]
        bias = [0.0] * n_labels
    mw = [[0.0] * dim for _ in range(n_labels)]
    vw = [[0.0] * dim for _ in range(n_labels)]
    mb = [0.0] * n_labels
    vb = [0.0] * n_labels
    step = 0
    best_weights = [row[:] for row in weights]
    best_bias = bias[:]
    best_loss = None
    patience = 0
    history = []
    for epoch in range(1, epochs + 1):
        order = list(range(n))
        rng.shuffle(order)
        total_loss = 0.0
        for start in range(0, n, batch_size):
            batch = order[start:start + batch_size]
            gw = [[0.0] * dim for _ in range(n_labels)]
            gb = [0.0] * n_labels
            for index in batch:
                x = xs[index]
                y = ys[index]
                for k in range(n_labels):
                    prob = _sigmoid(bias[k] + _dot(weights[k], x))
                    positive_weight = pos_weights[k] if pos_weights else 1.0
                    weight = positive_weight if y[k] else 1.0
                    clipped = max(1e-9, min(1.0 - 1e-9, prob))
                    total_loss -= weight * (y[k] * math.log(clipped)
                                            + (1 - y[k]) * math.log(1.0 - clipped))
                    err = (prob - y[k]) * weight
                    gb[k] += err
                    gwk = gw[k]
                    wk = weights[k]
                    for j in range(dim):
                        gwk[j] += err * x[j]
            batch_n = float(len(batch))
            step += 1
            for k in range(n_labels):
                bias[k], mb[k], vb[k] = _adam_step(
                    bias[k], gb[k] / batch_n, mb[k], vb[k], step, lr)
                for j in range(dim):
                    grad = gw[k][j] / batch_n + l2 * weights[k][j]
                    weights[k][j], mw[k][j], vw[k][j] = _adam_step(
                        weights[k][j], grad, mw[k][j], vw[k][j], step, lr)
        val_metrics = _evaluate_multi(
            xs_val, ys_val, weights, bias, list(range(n_labels)), [0.5] * n_labels
        ) if xs_val else None
        if val_metrics and val_metrics["n"]:
            key = val_metrics["micro_f1"]
            if best_loss is None or key > best_loss + 1e-6:
                best_loss = key
                best_weights = [row[:] for row in weights]
                best_bias = bias[:]
                patience = 0
            else:
                patience += 1
        else:
            best_weights = [row[:] for row in weights]
            best_bias = bias[:]
            patience = 0
        history.append({
            "epoch": epoch,
            "train_loss": round(total_loss / max(1, n), 4),
            "val_micro_f1": val_metrics["micro_f1"] if val_metrics else None,
        })
        if epoch == 1 or epoch == epochs or epoch % 5 == 0:
            write_log(log_handle, "%s epoch %d/%d loss=%.4f val_micro_f1=%s" % (
                log_prefix, epoch, epochs, total_loss / max(1, n),
                ("%.4f" % val_metrics["micro_f1"]) if val_metrics else "-"))
        if val_metrics and patience >= 8:
            write_log(log_handle, "%s 提前停止：连续 8 轮验证 micro-F1 未改善" % log_prefix)
            break
    return best_weights, best_bias, history


def _multi_probs(xs, weights, bias, n_labels):
    return [[_sigmoid(bias[k] + _dot(weights[k], x)) for k in range(n_labels)]
            for x in xs]


def main(argv=None):
    parser = argparse.ArgumentParser(description="MTG-Jamendo 标签系统顺序训练（纯 Python CPU）")
    parser.add_argument("--data-dir", default=os.path.join(
        ROOT, "data", "open_datasets", "mtg_jamendo_audio"),
        help="包含音频与两个 manifest 的目录")
    parser.add_argument("--single-manifest", default=None,
                        help="默认 <data-dir>/manifest.csv")
    parser.add_argument("--multi-manifest", default=None,
                        help="默认 <data-dir>/manifest_multilabel.csv")
    parser.add_argument("--out", default=DEFAULT_OUT, help="训练产物输出目录")
    parser.add_argument("--jobs", type=int, default=4, help="特征提取并行进程数")
    parser.add_argument("--seconds", type=float, default=60.0,
                        help="每首取前 N 秒特征；0 或 --full 表示整首")
    parser.add_argument("--full", action="store_true", help="整首音频提取特征")
    parser.add_argument("--epochs-single", type=int, default=40)
    parser.add_argument("--epochs-multi", type=int, default=45)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=0.01)
    parser.add_argument("--l2", type=float, default=0.0001)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--prepare-only", action="store_true",
                        help="只生成分类样本清单，不提取特征或训练")
    args = parser.parse_args(argv)

    single_path = args.single_manifest or os.path.join(args.data_dir, "manifest.csv")
    multi_path = args.multi_manifest or os.path.join(args.data_dir, "manifest_multilabel.csv")
    os.makedirs(args.out, exist_ok=True)
    log_handle = open(os.path.join(args.out, "train.log"), "a", encoding="utf-8", newline="\n")
    try:
        write_log(log_handle, "训练启动 version=%s data_dir=%s out=%s" % (
            __version__, args.data_dir, args.out))
        prepared = prepare_datasets(args.data_dir, single_path, multi_path, args.out, args.seed)
        summary = prepared["summary"]
        write_log(log_handle, "样本清单：单标签=%d 多标签=%d 唯一曲目=%d 歌手=%d 标签=%d" % (
            summary["single_rows"], summary["multi_rows"], summary["unique_tracks"],
            summary["unique_artists"], len(summary["labels"])))
        write_log(log_handle, "split 曲目：%s" % summary["splits"]["tracks"])
        if args.prepare_only:
            write_log(log_handle, "仅生成样本清单，退出。")
            return 0

        tasks = {}
        for task_name in ("single", "multi"):
            for row in prepared["rows"][task_name]:
                tasks.setdefault(row["track_id"], row["audio_path"])
        feature_cache, cache_path, errors = run_feature_extraction(
            sorted(tasks.items()), args.out, args.seconds, args.full,
            max(1, int(args.jobs)), log_handle)
        write_log(log_handle, "特征缓存：%s 可用=%d 错误=%d" % (
            cache_path, len(feature_cache), errors))

        labels = prepared["labels"]
        label_index = {label: index for index, label in enumerate(labels)}
        single_data, single_skipped = build_dataset(
            prepared["rows"]["single"], "single", labels, feature_cache)
        multi_data, multi_skipped = build_dataset(
            prepared["rows"]["multi"], "multi", labels, feature_cache)
        write_log(log_handle, "训练矩阵：单标签 train=%d val=%d test=%d skipped=%d；"
                  "多标签 train=%d val=%d test=%d skipped=%d" % (
                      len(single_data["train"]["x"]), len(single_data["val"]["x"]),
                      len(single_data["test"]["x"]), single_skipped,
                      len(multi_data["train"]["x"]), len(multi_data["val"]["x"]),
                      len(multi_data["test"]["x"]), multi_skipped))
        if not single_data["train"]["x"] or not multi_data["train"]["x"]:
            raise ValueError("训练集特征为空，无法训练")

        mean, std = fit_normalizer(single_data["train"]["x"])
        single_norm = {}
        for split in SPLITS:
            single_norm[split] = ([normalize_row(x, mean, std) for x in single_data[split]["x"]],
                                  single_data[split]["y"])
        class_counts = [0] * len(labels)
        for y in single_norm["train"][1]:
            class_counts[y] += 1
        average = len(single_norm["train"][1]) / float(len(labels) or 1)
        class_weights = [max(0.5, min(3.0, average / count)) if count else 1.0
                         for count in class_counts]

        write_log(log_handle, "开始训练单标签模型：样本=%d 标签=%d 特征=%d" % (
            len(single_norm["train"][0]), len(labels), len(FEATURE_NAMES)))
        single_weights, single_bias, single_history = train_softmax(
            single_norm["train"][0], single_norm["train"][1], len(labels),
            epochs=args.epochs_single, lr=args.lr, batch_size=args.batch_size,
            l2=args.l2, seed=args.seed, class_weights=class_weights,
            xs_val=single_norm["val"][0] or None,
            ys_val=single_norm["val"][1] or None, log_prefix="单标签",
            log_handle=log_handle)
        single_metrics = {
            "train": _evaluate_single(single_norm["train"][0], single_norm["train"][1],
                                      single_weights, single_bias, labels),
            "val": _evaluate_single(single_norm["val"][0], single_norm["val"][1],
                                    single_weights, single_bias, labels),
            "test": _evaluate_single(single_norm["test"][0], single_norm["test"][1],
                                     single_weights, single_bias, labels),
        }
        single_model = {
            "task": "single",
            "version": __version__,
            "feature_names": list(FEATURE_NAMES),
            "feature_mean": mean,
            "feature_std": std,
            "labels": labels,
            "weights": single_weights,
            "bias": single_bias,
            "class_weights": class_weights,
            "hyperparameters": {
                "epochs": args.epochs_single, "batch_size": args.batch_size,
                "lr": args.lr, "l2": args.l2, "seed": args.seed,
                "seconds": args.seconds, "full": bool(args.full),
            },
            "history": single_history,
            "metrics": single_metrics,
        }
        _atomic_json(os.path.join(args.out, "model_single.json"), single_model)
        write_log(log_handle, "单标签完成：val_acc=%.4f val_macro_f1=%.4f test_acc=%.4f" % (
            single_metrics["val"]["accuracy"], single_metrics["val"]["macro_f1"],
            single_metrics["test"]["accuracy"]))

        multi_norm = {}
        for split in SPLITS:
            multi_norm[split] = ([normalize_row(x, mean, std) for x in multi_data[split]["x"]],
                                 multi_data[split]["y"])
        positives = [0] * len(labels)
        total_multi = len(multi_norm["train"][1])
        for y in multi_norm["train"][1]:
            for k, value in enumerate(y):
                if value:
                    positives[k] += 1
        pos_weights = []
        for count in positives:
            if count == 0:
                pos_weights.append(1.0)
            else:
                pos_weights.append(min(6.0, max(1.0, (total_multi - count) / float(count))))
        write_log(log_handle, "开始训练多标签模型：样本=%d 标签=%d 特征=%d" % (
            len(multi_norm["train"][0]), len(labels), len(FEATURE_NAMES)))
        multi_weights, multi_bias, multi_history = train_sigmoid(
            multi_norm["train"][0], multi_norm["train"][1], len(labels),
            epochs=args.epochs_multi, lr=args.lr, batch_size=args.batch_size,
            l2=args.l2, seed=args.seed + 1, pos_weights=pos_weights,
            xs_val=multi_norm["val"][0] or None,
            ys_val=multi_norm["val"][1] or None,
            initial=(single_weights, single_bias), log_prefix="多标签",
            log_handle=log_handle)
        val_probs = _multi_probs(multi_norm["val"][0], multi_weights, multi_bias, len(labels))
        thresholds = calibrate_thresholds(val_probs, multi_norm["val"][1], len(labels))
        multi_metrics = {
            "val": _evaluate_multi(multi_norm["val"][0], multi_norm["val"][1],
                                   multi_weights, multi_bias, labels, thresholds),
            "test": _evaluate_multi(multi_norm["test"][0], multi_norm["test"][1],
                                    multi_weights, multi_bias, labels, thresholds),
        }
        multi_model = {
            "task": "multi",
            "version": __version__,
            "feature_names": list(FEATURE_NAMES),
            "feature_mean": mean,
            "feature_std": std,
            "labels": labels,
            "weights": multi_weights,
            "bias": multi_bias,
            "thresholds": thresholds,
            "pos_weights": pos_weights,
            "initialized_from": "model_single.json",
            "hyperparameters": {
                "epochs": args.epochs_multi, "batch_size": args.batch_size,
                "lr": args.lr, "l2": args.l2, "seed": args.seed + 1,
                "seconds": args.seconds, "full": bool(args.full),
            },
            "history": multi_history,
            "metrics": multi_metrics,
        }
        _atomic_json(os.path.join(args.out, "model_multi.json"), multi_model)
        write_log(log_handle, "多标签完成：val_micro_f1=%.4f val_macro_f1=%.4f "
                  "test_micro_f1=%.4f test_macro_f1=%.4f" % (
                      multi_metrics["val"]["micro_f1"], multi_metrics["val"]["macro_f1"],
                      multi_metrics["test"]["micro_f1"], multi_metrics["test"]["macro_f1"]))

        metrics_payload = {
            "version": __version__,
            "feature_set": FEATURE_SET_VERSION,
            "feature_names": list(FEATURE_NAMES),
            "labels": labels,
            "single": single_metrics,
            "multi": multi_metrics,
            "splits": summary["splits"],
            "skipped_features": {"single": single_skipped, "multi": multi_skipped},
        }
        _atomic_json(os.path.join(args.out, "metrics.json"), metrics_payload)
        summary_path = os.path.join(args.out, "training_summary.txt")
        with open(summary_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("标签系统训练摘要\n")
            handle.write("单标签：train=%d val=%d test=%d\n" % (
                len(single_data["train"]["x"]), len(single_data["val"]["x"]),
                len(single_data["test"]["x"])))
            handle.write("多标签：train=%d val=%d test=%d\n" % (
                len(multi_data["train"]["x"]), len(multi_data["val"]["x"]),
                len(multi_data["test"]["x"])))
            handle.write("单标签 val acc=%.4f macro_f1=%.4f; test acc=%.4f macro_f1=%.4f\n" % (
                single_metrics["val"]["accuracy"], single_metrics["val"]["macro_f1"],
                single_metrics["test"]["accuracy"], single_metrics["test"]["macro_f1"]))
            handle.write("多标签 val micro_f1=%.4f macro_f1=%.4f; test micro_f1=%.4f macro_f1=%.4f\n" % (
                multi_metrics["val"]["micro_f1"], multi_metrics["val"]["macro_f1"],
                multi_metrics["test"]["micro_f1"], multi_metrics["test"]["macro_f1"]))
            handle.write("模型：model_single.json, model_multi.json\n")
        write_log(log_handle, "训练完成；模型与指标在 %s" % args.out)
        return 0
    except KeyboardInterrupt:
        write_log(log_handle, "训练被中断；已完成特征保留在缓存中，可重新运行续跑。")
        return 130
    except Exception as exc:
        write_log(log_handle, "训练失败：%s\n%s" % (exc, traceback.format_exc()))
        return 1
    finally:
        log_handle.close()


if __name__ == "__main__":
    sys.exit(main())
