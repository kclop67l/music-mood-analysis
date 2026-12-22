"""情绪向量（效价、唤醒）与相似度。"""

from . import vectors

DIMENSIONS = ("效价", "唤醒")


def of(report):
    """从报告里取情绪向量；MoodReport 对象与 JSON 字典都接受。"""
    if isinstance(report, dict):
        valence = report.get("valence")
        arousal = report.get("arousal")
    else:
        valence = getattr(report, "valence", None)
        arousal = getattr(report, "arousal", None)
    if valence is None or arousal is None:
        return {}
    return {
        "效价": round((float(valence) + 1.0) / 2.0, 4),
        "唤醒": round(float(arousal), 4),
    }


def similarity(left, right):
    return vectors.similarity(DIMENSIONS, left, right)


def differences(left, right, limit=None):
    return vectors.differences(DIMENSIONS, left, right, limit=limit)


def rank(target, candidates):
    return vectors.rank(DIMENSIONS, target, candidates)


__all__ = ["DIMENSIONS", "of", "similarity", "differences", "rank"]
