"""音色指纹（七维向量）与相似度。"""

from . import descriptors, vectors

# 固定顺序就是契约：对外文档、JSON 与测试都按它排
DIMENSIONS = ("明亮度", "谐波性", "颗粒", "起音", "低频", "能量", "走向")


def fingerprint(features):
    """从特征算指纹；静音或过短返回空字典（没有可信的音色可言）。"""
    axes = descriptors.timbre_axes(features)
    if not axes:
        return {}
    axes = dict(axes)
    axes["走向"] = descriptors.trend_strength(features)
    return {name: round(axes[name], 3) for name in DIMENSIONS if name in axes}


def of(report):
    """从 MoodReport 或 JSON 字典提取指纹。"""
    if isinstance(report, dict):
        vector = report.get("fingerprint")
        if not vector:
            vector = (report.get("texture") or {}).get("axes")
    else:
        vector = getattr(report, "fingerprint", None)
        if not vector:
            vector = (getattr(report, "texture", None) or {}).get("axes")
    return _clean(vector)


def _clean(vector):
    if not vector:
        return {}
    return {name: round(float(vector[name]), 3) for name in DIMENSIONS
            if isinstance(vector.get(name), (int, float))}


def similarity(a, b):
    """返回 0~1 相似度；无公共维度返回 None。"""
    return vectors.similarity(DIMENSIONS, a, b)


def differences(a, b, limit=None):
    """逐维绝对差，从大到小；用来解释"哪里不像"。"""
    return vectors.differences(DIMENSIONS, a, b, limit=limit)


def rank(target, candidates):
    """按相似度降序返回候选。"""
    return vectors.rank(DIMENSIONS, target, candidates)


__all__ = ["DIMENSIONS", "fingerprint", "of", "similarity", "differences", "rank"]
