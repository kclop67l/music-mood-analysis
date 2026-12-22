"""器乐识别特征与 10 秒滑窗。

特征只依赖项目现有的纯 Python 声学提取器，保证 OpenMIC 训练与普通歌曲推理同源。
"""

import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood.audio_features import features_from_source, read_audio  # noqa: E402

FEATURE_VERSION = "instrument-features-v1"
DESCRIPTOR_AXES = ("明亮度", "谐波性", "颗粒", "起音", "低频", "能量")
BASE_FEATURES = (
    "duration", "analyzed_seconds", "tempo_bpm", "tempo_strength",
    "onset_rate", "rms_db", "frame_dynamic_db", "dynamic_db",
    "centroid_hz", "low_ratio", "high_ratio", "zcr", "flux",
    "key_corr", "mode_strength", "flatness", "harmonicity", "peak_count",
    "floor_flatness", "chroma_entropy", "clipping_ratio", "peak_dbfs",
    "dc_offset", "silence_ratio", "attack_ms", "decay_s", "trend_slope",
    "rise_seconds", "rise_gain_db", "rise_strength",
)
CHROMA_FEATURES = tuple("chroma_%02d" % index for index in range(12))
FEATURE_NAMES = BASE_FEATURES + CHROMA_FEATURES


def feature_vector(features):
    """把 AudioFeatures 转成固定长度的器乐特征向量（不含 label）。"""
    values = []
    for name in BASE_FEATURES:
        try:
            value = float(getattr(features, name, 0.0) or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        if value != value or value in (float("inf"), float("-inf")):
            value = 0.0
        values.append(value)
    chroma = list(getattr(features, "chroma", []) or [])
    chroma = [float(value) for value in chroma[:12]]
    chroma.extend([0.0] * (12 - len(chroma)))
    values.extend(chroma)
    return values


def descriptor_axes_from_vector(values):
    """从缓存的特征向量计算描述层六条音色轴（0~1）。"""
    from types import SimpleNamespace

    from mood import descriptors

    lookup = {name: float(value) for name, value in zip(FEATURE_NAMES, values)}
    fields = (
        "tempo_bpm", "onset_rate", "rms_db", "centroid_hz", "zcr", "flux",
        "low_ratio", "attack_ms", "harmonicity",
    )
    features = SimpleNamespace(
        windows=1, is_silent=False,
        **{name: lookup.get(name, 0.0) for name in fields}
    )
    axes = descriptors.timbre_axes(features)
    return [float(axes.get(name, 0.0)) for name in DESCRIPTOR_AXES]


def window_specs(duration, window_seconds=10.0, hop_seconds=5.0, max_windows=0,
                 start=None, end=None):
    """返回覆盖指定区间的 (start, end) 窗口；尾部补一个不足窗长的窗口。"""
    if window_seconds <= 0:
        raise ValueError("window_seconds 必须大于 0")
    if hop_seconds <= 0:
        raise ValueError("hop_seconds 必须大于 0")
    duration = max(0.0, float(duration))
    range_start = max(0.0, float(start or 0.0))
    range_end = duration if end is None else min(duration, max(range_start, float(end)))
    span = range_end - range_start
    if span <= 0:
        return []
    if span <= window_seconds:
        specs = [(range_start, range_end)]
    else:
        specs = []
        offset = 0.0
        while offset + window_seconds < span:
            specs.append((range_start + offset, range_start + offset + window_seconds))
            offset += hop_seconds
        tail_start = max(0.0, span - window_seconds)
        if not specs or abs(specs[-1][0] - (range_start + tail_start)) > 1e-6:
            specs.append((range_start + tail_start, range_end))
    if max_windows and len(specs) > max_windows:
        specs = specs[:max_windows]
    return specs


def extract_windows(path, window_seconds=10.0, hop_seconds=5.0, max_windows=0,
                    start=None, end=None, source=None):
    """解码一次并提取每个窗口的特征，返回窗口字典列表。"""
    src = source if source is not None else read_audio(path)
    windows = []
    for start_time, end_time in window_specs(
            src.duration, window_seconds, hop_seconds, max_windows, start, end):
        features = features_from_source(src, start=start_time, end=end_time, full=True)
        windows.append({
            "start": round(start_time, 3),
            "end": round(end_time, 3),
            "features": feature_vector(features),
        })
    return windows


def extract_file(path, window_seconds=10.0, hop_seconds=5.0, max_windows=0,
                 start=None, end=None, source=None):
    """返回一个音频文件（或指定区间）的器乐特征文档（不包含模型预测）。"""
    windows = extract_windows(path, window_seconds, hop_seconds, max_windows,
                              start=start, end=end, source=source)
    duration = float(windows[-1]["end"] - windows[0]["start"]) if windows else 0.0
    return {
        "feature_version": FEATURE_VERSION,
        "feature_names": list(FEATURE_NAMES),
        "window_seconds": float(window_seconds),
        "hop_seconds": float(hop_seconds),
        "duration": round(duration, 3),
        "range": {
            "start": round(float(windows[0]["start"]), 3) if windows else 0.0,
            "end": round(float(windows[-1]["end"]), 3) if windows else 0.0,
        },
        "windows": windows,
    }


def aggregate_windows(windows, method="mean"):
    """把多个窗口特征聚合成一个向量；method 支持 mean / max。"""
    if not windows:
        return []
    if method not in ("mean", "max"):
        raise ValueError("method 只支持 mean 或 max")
    vectors = [window["features"] for window in windows]
    dim = len(vectors[0])
    if method == "mean":
        return [sum(vector[index] for vector in vectors) / len(vectors)
                for index in range(dim)]
    return [max(vector[index] for vector in vectors) for index in range(dim)]


__all__ = [
    "FEATURE_VERSION", "FEATURE_NAMES", "DESCRIPTOR_AXES", "feature_vector",
    "descriptor_axes_from_vector", "window_specs", "extract_windows",
    "extract_file", "aggregate_windows",
]
