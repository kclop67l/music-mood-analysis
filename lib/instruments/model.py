"""器乐多标签模型：加载、归一化、前向和组合解码。"""

import json
import math
import os


def normalize(vector, mean, std):
    return [max(-8.0, min(8.0, (float(value) - mean[index]) / std[index]))
            for index, value in enumerate(vector)]


def _sigmoid(value):
    if value >= 0:
        z = math.exp(-min(value, 40.0))
        return 1.0 / (1.0 + z)
    z = math.exp(max(value, -40.0))
    return z / (1.0 + z)


def _dot(weights, values):
    total = 0.0
    for index in range(len(values)):
        total += weights[index] * values[index]
    return total


def forward(model, vector):
    """返回 20 类的 sigmoid 概率；vector 已是原始特征向量。"""
    x = normalize(vector, model["feature_mean"], model["feature_std"])
    hidden = [max(0.0, _dot(row, x) + model["b1"][index])
              for index, row in enumerate(model["W1"])]
    probs = []
    for index, row in enumerate(model["W2"]):
        value = _dot(row, hidden) + model["b2"][index]
        probs.append(_sigmoid(value))
    return probs


def decode(model, probabilities, min_confidence=0.0):
    """按每类阈值返回器乐组合，按置信度降序。"""
    thresholds = model.get("thresholds") or [0.5] * len(probabilities)
    items = []
    for index, prob in enumerate(probabilities):
        threshold = thresholds[index] if index < len(thresholds) else 0.5
        if prob >= threshold and prob >= min_confidence:
            items.append({
                "instrument": model["classes"][index],
                "confidence": round(prob, 4),
            })
    items.sort(key=lambda item: (-item["confidence"], item["instrument"]))
    return items


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


__all__ = ["normalize", "forward", "decode", "load"]
