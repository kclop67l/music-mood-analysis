"""器乐识别推理：10 秒滑窗、全曲聚合与多器乐组合解码。"""

import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as instrument_features  # noqa: E402
from instruments import model as instrument_model  # noqa: E402
from instruments import policy as instrument_policy  # noqa: E402
from mood.version import __version__  # noqa: E402

ROOT = os.path.dirname(LIB)
DEFAULT_MODEL = os.path.join(ROOT, "data", "open_datasets", "openmic_2018",
                             "instrument_model.json")


def _aggregate_probabilities(window_probs, method="mean"):
    if not window_probs:
        return []
    dim = len(window_probs[0])
    if method == "mean":
        return [sum(probs[index] for probs in window_probs) / len(window_probs)
                for index in range(dim)]
    if method == "max":
        return [max(probs[index] for probs in window_probs) for index in range(dim)]
    raise ValueError("aggregate 只支持 mean 或 max")


def _filter_policy(items, policy, top_k):
    selected = []
    suppressed = []
    for item in sorted(items, key=lambda value: (-value["confidence"], value["name"])):
        allowed, reason = instrument_policy.is_allowed(item["name"], policy)
        if allowed:
            selected.append(item)
        else:
            suppressed.append({"name": item["name"],
                               "confidence": item["confidence"],
                               "reason": reason})
    return selected[:int(top_k)], suppressed


def _select_stable(candidates, policy, min_support, top_k):
    selected = []
    uncertain = []
    suppressed = []
    for item in sorted(candidates, key=lambda value: (-value["confidence"], value["name"])):
        allowed, reason = instrument_policy.is_allowed(item["name"], policy)
        if not allowed:
            suppressed.append({"name": item["name"],
                               "confidence": item["confidence"],
                               "reason": reason})
            continue
        if float(item.get("window_support", 1.0)) < float(min_support):
            uncertain.append({
                "name": item["name"],
                "confidence": item["confidence"],
                "window_support": item.get("window_support", 0.0),
                "reason": "window_support",
            })
        else:
            selected.append(item)
    return selected[:int(top_k)], uncertain[:int(top_k)], suppressed


def _status(selected, uncertain, suppressed):
    if selected:
        return "ok"
    if uncertain:
        return "uncertain"
    if suppressed:
        return "filtered"
    return "no_strong_match"


def analyze_audio(path, model_path=None, window_seconds=10.0, hop_seconds=5.0,
                  max_windows=0, aggregate="mean", min_confidence=0.5, top_k=5,
                  include_windows=False, start=None, end=None, source=None,
                  whitelist=None, blacklist=None, policy_path=None,
                  min_window_support=0.5):
    """分析一个音频文件，返回器乐识别结果。"""
    if top_k <= 0:
        raise ValueError("top_k 必须大于 0")
    if not 0.0 <= float(min_confidence) <= 1.0:
        raise ValueError("min_confidence 必须在 0~1 之间")
    if not 0.0 <= float(min_window_support) <= 1.0:
        raise ValueError("min_window_support 必须在 0~1 之间")
    model_path = model_path or DEFAULT_MODEL
    if not os.path.isfile(model_path):
        raise OSError("器乐模型不存在：%s" % model_path)
    model = instrument_model.load(model_path)
    policy = instrument_policy.resolve_policy(
        model["classes"], whitelist=whitelist, blacklist=blacklist,
        policy_path=policy_path)
    feature_document = instrument_features.extract_file(
        path, window_seconds=window_seconds, hop_seconds=hop_seconds,
        max_windows=max_windows, start=start, end=end, source=source)
    windows = feature_document.get("windows") or []
    if not windows:
        return {
            "model_version": model.get("version"),
            "feature_version": feature_document.get("feature_version"),
            "status": "no_strong_match",
            "min_window_support": float(min_window_support),
            "instruments": [],
            "window_count": 0,
            "notes": ["没有可用窗口"],
        }
    window_probs = [instrument_model.forward(model, window["features"])
                    for window in windows]
    mean_probs = _aggregate_probabilities(window_probs, "mean")
    max_probs = _aggregate_probabilities(window_probs, "max")
    aggregate_probs = max_probs if aggregate == "max" else mean_probs
    thresholds = model.get("thresholds") or [0.5] * len(mean_probs)
    candidates = []
    for index, label in enumerate(model["classes"]):
        threshold = max(thresholds[index], float(min_confidence))
        if aggregate_probs[index] < threshold:
            continue
        support = sum(1 for probs in window_probs
                      if probs[index] >= threshold) / float(len(window_probs))
        candidates.append({
            "name": label,
            "confidence": round(aggregate_probs[index], 4),
            "mean_probability": round(mean_probs[index], 4),
            "max_probability": round(max_probs[index], 4),
            "window_support": round(support, 4),
            "threshold": round(threshold, 4),
        })
    items, uncertain, suppressed = _select_stable(
        candidates, policy, min_window_support, top_k)
    result = {
        "model_version": model.get("version"),
        "feature_version": feature_document.get("feature_version"),
        "aggregation": aggregate,
        "window_seconds": float(window_seconds),
        "hop_seconds": float(hop_seconds),
        "window_count": len(windows),
        "duration": round(float(feature_document.get("duration", 0.0)), 3),
        "range": feature_document.get("range") or {},
        "min_confidence": float(min_confidence),
        "min_window_support": float(min_window_support),
        "top_k": int(top_k),
        "status": _status(items, uncertain, suppressed),
        "instruments": items,
        "uncertain": uncertain,
        "notes": [
            "器乐识别，仅使用 OpenMIC 20 类标签",
            "未列出的类别不代表音频中不存在该乐器",
            "长音频按窗口平均/最大值聚合；组合可能受窗口边界影响；低支持率类别列入 uncertain",
        ],
        "model_path": os.path.abspath(model_path),
    }
    if policy["whitelist"] or policy["blacklist"]:
        result["policy"] = policy
        result["suppressed"] = suppressed
    if include_windows:
        result["windows"] = []
        for window, probs in zip(windows, window_probs):
            decoded = instrument_model.decode(
                model, probs, min_confidence=min_confidence)
            window_items = [{"name": item["instrument"],
                             "confidence": item["confidence"]}
                            for item in decoded]
            selected, window_suppressed = _filter_policy(window_items, policy, top_k)
            window_result = {
                "start": window.get("start"),
                "end": window.get("end"),
                "instruments": selected,
            }
            if policy["whitelist"] or policy["blacklist"]:
                window_result["suppressed"] = window_suppressed
            result["windows"].append(window_result)
    return result


__all__ = ["DEFAULT_MODEL", "analyze_audio"]
