#!/usr/bin/env python3
"""自动分段草稿（高精度版）：边界精修、重复段落一致性与稳定元数据。"""

import argparse
import json
import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import dsp  # noqa: E402
from mood.audio_features import (  # noqa: E402
    TARGET_RATE, _mixdown, features_from_source, validate_bpm, validate_key,
)
from mood.audiofile import read_audio  # noqa: E402
from mood.sections import MIN_SECTION_SECONDS  # noqa: E402
from mood.version import __version__  # noqa: E402
from tools import auto_sections as _draft  # noqa: E402

PROGRAM = "lib/tools/auto_sections_high_precision.py"
TOOL = "auto_sections_high_precision"

FRAME_WINDOW = 1.5        # 帧长（秒）：装得下一个乐句的响度起伏
FRAME_HOP = 0.5           # 步进（秒）：决定边界的最高分辨率
DEFAULT_MIN_SECONDS = 8.0  # 两段之间至少隔这么久，避免把一次鼓点切成两段
DEFAULT_SIGMA = 1.0       # 新颖度门槛：均值 + k 个标准差
CONFIDENCE_SPAN = 2.0     # 高出门槛 2σ（约合绝对 z≈3）记满 1.0
DEFAULT_MIN_CONFIDENCE = 0.15  # 默认置信门槛（经验值）
NEIGHBOURS = 2            # 每侧参与比较的帧数
FFT_SIZE = 1024           # 频谱质心的分析窗（约 0.19 秒，够分辨明暗）
BAND = (20.0, 2000.0)     # 与主链路一致的公共频段

SILENCE_DB = -55.0

REPEAT_STEP = 1.0          # 重复检测的粗粒度（秒），把 0.5 秒特征压粗，避免 O(n^2) 太贵
REPEAT_DISTANCE = 0.4      # 粗粒度 z 特征的平均平方距离门槛（越小越"像"）
REPEAT_WINDOW = 4          # 相似度滑窗（粗粒度帧数）
REPEAT_MIN_SPAN = 8.0      # 至少连续相似多少秒才当作重复区间
REPEAT_MIN_LAG = 16.0      # 重复偏移至少多少秒（更小多是节拍/小节级的自身相似）
REPEAT_MIN_COVERAGE = 0.10  # 重复区间总覆盖达到全曲多少比例才值得统一模板
REPEAT_TOP_OFFSETS = 3     # 最多取几个互不接近的主导重复偏移
REPEAT_MATCH_TOLERANCE = 1.0  # 同一相对位置允许的时间抖动（秒）
REPEAT_SOURCE_CONFIDENCE = 0.4  # 重复模板只使用强边界
REPEAT_INSET = 0.5         # 重复区间两端保留，不参与替换，避免动到区间边缘的正常边界

BOUNDARY_REFINE_WINDOW = 0.2   # 边界时间精修用的短特征窗（秒），比主检测的 1.5 秒窗更贴变化瞬间
BOUNDARY_REFINE_HOP = 0.05     # 精修步进（秒）
BOUNDARY_REFINE_LOOK = 1.2     # 变化曲线前后各自的均值窗（秒）
BOUNDARY_REFINE_THRESHOLD = 0.25  # 取变化峰左侧到达峰值 25% 的位置作为"变化起点"
BOUNDARY_REFINE_SEARCH = 3.0   # 只在粗定位点 ±3 秒内精修

ONSET_LOOKBACK = 3.0       # 同一变化簇里，向前最多找 3 秒内的更早起始峰
ONSET_MIN_CONFIDENCE = 0.05  # 更早起始峰的最低置信度
ONSET_CONFIDENCE_RATIO = 0.2  # 更早起始峰至少要有主峰置信度的 20%


def _frame_features(mix, rate, window, hop, fft_size=FFT_SIZE):
    """逐帧取特征，返回 [(t_center, (rms_db, centroid, zcr)), ...]。"""
    win = max(1, int(round(window * rate)))
    step = max(1, int(round(hop * rate)))
    if len(mix) < win:
        return []
    hann = dsp.hann_window(fft_size)
    freqs = [index * rate / float(fft_size) for index in range(fft_size // 2)]
    features = []
    start = 0
    while start + win <= len(mix):
        frame = mix[start:start + win]
        power = sum(value * value for value in frame) / float(win)
        rms = math.sqrt(max(power, 0.0))
        rms_db = 20.0 * math.log10(rms) if rms > 1e-6 else -80.0

        # 频谱只取帧中心的一小段，成本可控；统计量不受影响
        slice_start = max(0, (win - fft_size) // 2)
        chunk = frame[slice_start:slice_start + fft_size]
        if len(chunk) < fft_size:
            chunk = chunk + [0.0] * (fft_size - len(chunk))
        magnitudes = dsp.magnitude_spectrum(chunk, hann, fft_size)
        centroid = dsp.spectral_centroid(magnitudes, freqs, BAND[0], BAND[1])

        changes = sum(1 for left, right in zip(chunk, chunk[1:])
                      if (left >= 0.0) != (right >= 0.0))
        zcr = changes / (fft_size / float(rate))

        center = (start + win / 2.0) / float(rate)
        features.append((center, (rms_db, centroid, zcr)))
        start += step
    return features


def _standardize(features):
    """各维 z 标准化，让"响度、质心、过零"三个量纲平等参与比较。"""
    count = len(features)
    if not count:
        return []
    dims = len(features[0])
    means = [sum(item[dim] for item in features) / count for dim in range(dims)]
    stds = []
    for dim in range(dims):
        variance = sum((item[dim] - means[dim]) ** 2 for item in features) / count
        stds.append(math.sqrt(variance) or 1.0)
    return [[(item[dim] - means[dim]) / stds[dim] for dim in range(dims)]
            for item in features]


def _novelty(normalized, neighbours=NEIGHBOURS):
    """相邻帧的新颖度：前 neighbours 帧均值与后 neighbours 帧均值之间的欧氏距离。"""
    count = len(normalized)
    novelty = [0.0] * count
    if count < 2:
        return novelty
    dims = len(normalized[0])
    for index in range(count):
        left = normalized[max(0, index - neighbours):index]
        right = normalized[index:index + neighbours]
        if not left or not right:
            continue
        left_mean = [sum(item[dim] for item in left) / len(left) for dim in range(dims)]
        right_mean = [sum(item[dim] for item in right) / len(right) for dim in range(dims)]
        novelty[index] = math.sqrt(
            sum((left_mean[dim] - right_mean[dim]) ** 2 for dim in range(dims))
        )
    return novelty


def _smooth(values, radius=2):
    if not values:
        return []
    out = []
    for index in range(len(values)):
        low = max(0, index - radius)
        high = min(len(values), index + radius + 1)
        out.append(sum(values[low:high]) / float(high - low))
    return out


def _peaks(novelty, sigma):
    """局部极大且超过 均值 + kσ 的位置，按强度降序；同时返回门槛与标准差。"""
    if len(novelty) < 3:
        return [], 0.0, 1.0
    mean = sum(novelty) / len(novelty)
    variance = sum((value - mean) ** 2 for value in novelty) / len(novelty)
    std = math.sqrt(variance) or 1e-6
    floor = mean + sigma * std
    peaks = []
    for index in range(1, len(novelty) - 1):
        value = novelty[index]
        if value <= floor:
            continue
        if value < novelty[index - 1] or value < novelty[index + 1]:
            continue
        peaks.append((index, value))
    peaks.sort(key=lambda item: (-item[1], item[0]))
    return peaks, floor, std


def _select_candidates(candidates, duration, min_seconds=DEFAULT_MIN_SECONDS):
    """按强度贪心选择边界，同簇优先更早的显著峰。"""
    lookback = min(ONSET_LOOKBACK, max(0.5, min_seconds * 0.4))
    chosen = []
    for item in candidates:
        if item.get("used"):
            continue
        time = item["time"]
        if time < min_seconds or duration - time < min_seconds:
            continue
        if any(abs(time - other["time"]) < min_seconds for other in chosen):
            continue
        onset = item
        for other in candidates:
            if other is item or other.get("used"):
                continue
            early = other["time"]
            diff = time - early
            if diff <= 0.2 or diff > lookback:
                continue
            if early < min_seconds or duration - early < min_seconds:
                continue
            floor = max(ONSET_MIN_CONFIDENCE, ONSET_CONFIDENCE_RATIO * item["confidence"])
            if other["confidence"] < floor:
                continue
            if any(abs(early - selected["time"]) < min_seconds for selected in chosen):
                continue
            if early < onset["time"]:
                onset = other
        if onset is not item:
            onset["confidence"] = max(onset["confidence"], item["confidence"])
            onset["novelty"] = max(onset["novelty"], item["novelty"])
        onset["used"] = True
        chosen.append(onset)
    chosen.sort(key=lambda item: item["time"])
    return chosen


def _select_candidates_legacy(candidates, duration, min_seconds=DEFAULT_MIN_SECONDS):
    """2.42.0 的原始贪心：按新颖度从强到弱取峰，不做同簇取早。"""
    chosen = []
    for item in candidates:
        time = item["time"]
        if time < min_seconds or duration - time < min_seconds:
            continue
        if any(abs(time - other["time"]) < min_seconds for other in chosen):
            continue
        chosen.append(item)
    chosen.sort(key=lambda item: item["time"])
    return chosen


def key_regions(features, duration, min_seconds=DEFAULT_MIN_SECONDS, sigma=DEFAULT_SIGMA):
    """返回旧式粗分段区域（用于稳定 bpm/key 元数据）。"""
    normalized = _standardize([item[1] for item in features])
    novelty = _smooth(_novelty(normalized))
    centers = [item[0] for item in features]
    peaks, floor, std = _peaks(novelty, sigma)
    candidates = []
    for index, strength in peaks:
        time = (centers[index - 1] + centers[index]) / 2.0
        confidence = min(1.0, max(0.0, (strength - floor) / (CONFIDENCE_SPAN * std)))
        candidates.append({
            "time": round(time, 2),
            "novelty": round(strength, 3),
            "confidence": round(confidence, 3),
            "used": False,
        })
    chosen = _select_candidates_legacy(candidates, duration, min_seconds)
    cuts = [0.0] + [item["time"] for item in chosen] + [round(duration, 2)]
    sections = []
    for position in range(len(cuts) - 1):
        start, end = cuts[position], cuts[position + 1]
        if end - start < MIN_SECTION_SECONDS:
            continue
        sections.append({
            "index": len(sections) + 1,
            "title": "段 %d" % (len(sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })
    regions, _kept, _merged = prune_boundaries(sections, chosen, DEFAULT_MIN_CONFIDENCE)
    return regions


def attach_region_metadata(sections, regions, include_bpm=True, include_key=True):
    """把旧式调性区域（key_regions 的输出）的 bpm/key 按最大重叠复制给最终段。"""
    fields = []
    if include_bpm:
        fields.append("bpm")
    if include_key:
        fields.append("key")
    if not fields:
        return sections
    for section in sections:
        best = None
        best_overlap = 0.0
        for region in regions:
            overlap = min(section["end"], region["end"]) - max(section["start"], region["start"])
            if overlap > best_overlap + 1e-9:
                best = region
                best_overlap = overlap
        if best is None:
            continue
        for field in fields:
            if field in best:
                section[field] = best[field]
    return sections


def detect(features, duration, min_seconds=DEFAULT_MIN_SECONDS, sigma=DEFAULT_SIGMA):
    """从逐帧特征里挑边界，返回 (sections, boundaries, candidates)。"""
    normalized = _standardize([item[1] for item in features])
    novelty = _smooth(_novelty(normalized))
    centers = [item[0] for item in features]
    peaks, floor, std = _peaks(novelty, sigma)

    # 帧 i 与 i-1 之间是边界，时间取两帧中心的中点
    def peak_time(index):
        return (centers[index - 1] + centers[index]) / 2.0

    candidates = []
    for index, strength in peaks:
        time = peak_time(index)
        # 置信度 = (strength - floor) / (2σ)，截断到 [0,1]
        confidence = min(1.0, max(0.0, (strength - floor) / (CONFIDENCE_SPAN * std)))
        candidates.append({
            "time": round(time, 2),
            "novelty": round(strength, 3),
            "confidence": round(confidence, 3),
            "used": False,
        })

    chosen = _select_candidates(candidates, duration, min_seconds)

    cuts = [0.0] + [item["time"] for item in chosen] + [round(duration, 2)]
    sections = []
    for position in range(len(cuts) - 1):
        start, end = cuts[position], cuts[position + 1]
        if end - start < MIN_SECTION_SECONDS:
            continue
        sections.append({
            "index": len(sections) + 1,
            "title": "段 %d" % (len(sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })
    return sections, chosen, candidates


def _local_change_onset(mix, rate, center, search, hann, freqs):
    """在粗定位点附近用短窗特征找变化的起点：返回精修后的时间或 None。"""
    window = BOUNDARY_REFINE_WINDOW
    hop = BOUNDARY_REFINE_HOP
    win = max(1, int(round(window * rate)))
    step = max(1, int(round(hop * rate)))
    start_sample = max(0, int(round((center - search) * rate)) - win // 2)
    end_sample = min(len(mix), int(round((center + search) * rate)) + win)
    frames = []
    position = start_sample
    while position + win <= end_sample:
        frame = mix[position:position + win]
        rms = math.sqrt(max(0.0, sum(value * value for value in frame) / win))
        rms_db = 20.0 * math.log10(rms) if rms > 1e-6 else -80.0
        slice_start = max(0, (win - FFT_SIZE) // 2)
        chunk = frame[slice_start:slice_start + FFT_SIZE]
        if len(chunk) < FFT_SIZE:
            chunk = chunk + [0.0] * (FFT_SIZE - len(chunk))
        magnitudes = dsp.magnitude_spectrum(chunk, hann, FFT_SIZE)
        centroid = dsp.spectral_centroid(magnitudes, freqs, BAND[0], BAND[1])
        changes = sum(1 for left, right in zip(chunk, chunk[1:])
                      if (left >= 0.0) != (right >= 0.0))
        zcr = changes / (FFT_SIZE / float(rate))
        frames.append(((position + win / 2.0) / float(rate), [rms_db, centroid, zcr]))
        position += step
    if len(frames) < 12:
        return None
    dims = 3
    values = [item[1] for item in frames]
    means = [sum(value[dim] for value in values) / len(values) for dim in range(dims)]
    stds = []
    for dim in range(dims):
        variance = sum((value[dim] - means[dim]) ** 2 for value in values) / len(values)
        stds.append(math.sqrt(variance) or 1.0)
    normalized = [[(value[dim] - means[dim]) / stds[dim] for dim in range(dims)]
                  for value in values]
    centers = [item[0] for item in frames]
    look = max(2, int(round(BOUNDARY_REFINE_LOOK / hop)))
    if len(normalized) <= 2 * look:
        return None
    curve = []
    for index in range(look, len(normalized) - look):
        left = [0.0] * dims
        right = [0.0] * dims
        for item_index in range(index - look, index):
            for dim in range(dims):
                left[dim] += normalized[item_index][dim]
        for item_index in range(index, index + look):
            for dim in range(dims):
                right[dim] += normalized[item_index][dim]
        score = sum(((left[dim] - right[dim]) / look) ** 2 for dim in range(dims))
        curve.append((centers[index], score))
    if not curve:
        return None
    peak_index = max(range(len(curve)), key=lambda i: curve[i][1])
    peak_score = curve[peak_index][1]
    if peak_score <= 1e-12:
        return None
    onset_index = peak_index
    while onset_index > 0 and curve[onset_index - 1][1] >= BOUNDARY_REFINE_THRESHOLD * peak_score:
        onset_index -= 1
    return curve[onset_index][0]


def refine_boundaries(boundaries, mix, rate, duration, min_seconds=DEFAULT_MIN_SECONDS):
    """用短窗变化起点精修边界时间。"""
    if not boundaries or not mix:
        return list(boundaries)
    ordered = sorted(boundaries, key=lambda item: item["time"])
    search = min(BOUNDARY_REFINE_SEARCH, max(0.5, min_seconds * 0.4))
    hann = dsp.hann_window(FFT_SIZE)
    freqs = [index * rate / float(FFT_SIZE) for index in range(FFT_SIZE // 2)]
    previous = -1.0
    for item in ordered:
        original = item["time"]
        refined = _local_change_onset(mix, rate, original, search, hann, freqs)
        if refined is None:
            refined = original
        refined = max(min_seconds, min(duration - min_seconds, refined))
        if refined <= previous + MIN_SECTION_SECONDS:
            refined = original
        item["time"] = round(refined, 2)
        previous = item["time"]
    return ordered


def prune_boundaries(sections, boundaries, min_confidence):
    """按置信门槛裁剪边界并返回 (sections, kept, merged)。"""
    kept = [item for item in boundaries if item["confidence"] >= min_confidence]
    dropped = [item for item in boundaries if item["confidence"] < min_confidence]
    for item in boundaries:
        item["kept"] = item["confidence"] >= min_confidence
    if not dropped:
        return sections, kept, []

    duration = sections[-1]["end"] if sections else 0.0
    cuts = [0.0] + [item["time"] for item in kept] + [duration]
    merged_sections = []
    for position in range(len(cuts) - 1):
        start, end = cuts[position], cuts[position + 1]
        if end - start < MIN_SECTION_SECONDS:
            continue
        merged_sections.append({
            "index": len(merged_sections) + 1,
            "title": "段 %d" % (len(merged_sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })

    merged = []
    for item in dropped:
        left = next((entry for entry in sections if abs(entry["end"] - item["time"]) < 0.02), None)
        right = next((entry for entry in sections if abs(entry["start"] - item["time"]) < 0.02), None)
        host = next((entry for entry in merged_sections
                     if entry["start"] <= item["time"] <= entry["end"]), None)
        merged.append({
            "time": item["time"],
            "confidence": item["confidence"],
            "threshold": round(min_confidence, 3),
            "between": [left["title"] if left else "", right["title"] if right else ""],
            "merged_start": host["start"] if host else 0.0,
            "merged_end": host["end"] if host else 0.0,
        })
    return merged_sections, kept, merged


def _nearest_feature_index(centers, time):
    low, high = 0, len(centers) - 1
    while low < high:
        middle = (low + high) // 2
        if centers[middle] < time:
            low = middle + 1
        else:
            high = middle
    if low > 0 and abs(centers[low - 1] - time) <= abs(centers[low] - time):
        low -= 1
    return low


def _coarse_repeat_sequence(features, normalized, step=REPEAT_STEP):
    """把逐帧特征压成 step 秒粒度并做三格平滑，供重复段落自相似检测。"""
    if not features or not normalized:
        return []
    count = int(features[-1][0] / step) + 1
    dims = len(normalized[0])
    totals = [[0.0] * dims for _ in range(count)]
    counts = [0] * count
    for (center, _values), vector in zip(features, normalized):
        index = min(count - 1, max(0, int(center / step)))
        for dim in range(dims):
            totals[index][dim] += vector[dim]
        counts[index] += 1
    sequence = []
    for index in range(count):
        total = [0.0] * dims
        used = 0
        for near in (index - 1, index, index + 1):
            if 0 <= near < count and counts[near]:
                for dim in range(dims):
                    total[dim] += totals[near][dim]
                used += 1
        sequence.append([value / used for value in total] if used else [0.0] * dims)
    return sequence


def _repeat_similarity_spans(coarse, step=REPEAT_STEP, threshold=REPEAT_DISTANCE,
                             window=REPEAT_WINDOW, min_span=REPEAT_MIN_SPAN,
                             min_lag=REPEAT_MIN_LAG):
    """沿时间差对角线找粗粒度特征相似的区间，返回 (lag, start, end, mean_distance)。"""
    count = len(coarse)
    min_lag_index = max(1, int(round(min_lag / step)))
    min_span_frames = max(window, int(round(min_span / step)))
    if count < min_lag_index + min_span_frames + window:
        return []
    dims = len(coarse[0])
    spans = []
    for lag_index in range(min_lag_index, count - min_span_frames):
        distances = []
        for index in range(count - lag_index):
            left = coarse[index]
            right = coarse[index + lag_index]
            distances.append(sum((left[dim] - right[dim]) ** 2 for dim in range(dims)) / dims)
        if len(distances) < window:
            continue
        running = sum(distances[:window])
        good = [running / window <= threshold]
        for index in range(window, len(distances)):
            running += distances[index] - distances[index - window]
            good.append(running / window <= threshold)
        start = None
        index = 0
        while index <= len(distances) - window:
            if good[index]:
                if start is None:
                    start = index
                index += 1
            else:
                if start is not None:
                    end = index - 1 + window
                    if end - start >= min_span_frames:
                        spans.append((lag_index * step, start * step, end * step,
                                      sum(distances[start:end]) / max(1, end - start)))
                    start = None
                index += 1
        if start is not None:
            end = len(distances)
            if end - start >= min_span_frames:
                spans.append((lag_index * step, start * step, end * step,
                              sum(distances[start:end]) / max(1, end - start)))
    return spans


def _dominant_repeat_offsets(spans, duration, step=REPEAT_STEP,
                             min_span=REPEAT_MIN_SPAN, top_offsets=REPEAT_TOP_OFFSETS):
    """合并相邻 lag 的检测结果，返回 [(coverage, lag, [(start, end), ...]), ...]。"""
    by_lag = {}
    for lag, start, end, mean_distance in spans:
        by_lag.setdefault(lag, []).append((start, end, mean_distance))
    clusters = []
    for lag in sorted(by_lag):
        if clusters and lag - clusters[-1][-1] <= 3.0 * step:
            clusters[-1].append(lag)
        else:
            clusters.append([lag])
    candidates = []
    for cluster in clusters:
        best_lag = max(cluster, key=lambda lag: sum(end - start for start, end, _ in by_lag[lag]))
        merged = []
        for start, end, _mean in sorted(by_lag[best_lag]):
            if merged and start <= merged[-1][1] + 1.0:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])
        intervals = [(start, end) for start, end in merged if end - start >= min_span]
        coverage = sum(end - start for start, end in intervals)
        if coverage >= max(2.0 * min_span, duration * REPEAT_MIN_COVERAGE):
            candidates.append((coverage, best_lag, intervals))
    candidates.sort(key=lambda item: (-item[0], item[1]))
    chosen = []
    for coverage, lag, intervals in candidates:
        if any(abs(lag - other_lag) <= 2.0 for _coverage, other_lag, _intervals in chosen):
            continue
        chosen.append((coverage, lag, intervals))
        if len(chosen) >= top_offsets:
            break
    return chosen


def _refine_repeat_offset(features, normalized, lag, intervals):
    """在粗 lag 附近用细帧特征（线性插值）把重复偏移精确到 0.05 秒。"""
    centers = [item[0] for item in features]
    dims = len(normalized[0])
    samples = []
    for start, end in intervals:
        for index, center in enumerate(centers):
            if start <= center <= end:
                samples.append((center, normalized[index]))
    if not samples:
        return round(lag, 2)

    def interpolate(time):
        if time <= centers[0]:
            return normalized[0]
        if time >= centers[-1]:
            return normalized[-1]
        nearest = _nearest_feature_index(centers, time)
        if centers[nearest] <= time:
            left = nearest
            right = min(nearest + 1, len(centers) - 1)
        else:
            right = nearest
            left = max(nearest - 1, 0)
        span = centers[right] - centers[left]
        if span <= 1e-9:
            return normalized[left]
        ratio = (time - centers[left]) / span
        return [normalized[left][dim] + (normalized[right][dim] - normalized[left][dim]) * ratio
                for dim in range(dims)]

    best_delta = lag
    best_score = None
    for step_index in range(-30, 31):
        delta = lag + step_index * 0.05
        if delta <= 0.0:
            continue
        total = 0.0
        count = 0
        for center, vector in samples:
            if center + delta > centers[-1]:
                continue
            other = interpolate(center + delta)
            total += sum((vector[dim] - other[dim]) ** 2 for dim in range(dims)) / dims
            count += 1
        if count:
            score = total / count
            if best_score is None or score < best_score - 1e-12:
                best_score = score
                best_delta = delta
    return round(best_delta, 2)


def _sections_from_boundaries(boundaries, duration):
    cuts = [0.0] + sorted(round(float(item["time"]), 2) for item in boundaries) + [round(duration, 2)]
    sections = []
    for start, end in zip(cuts, cuts[1:]):
        if end - start < MIN_SECTION_SECONDS:
            continue
        sections.append({
            "index": len(sections) + 1,
            "title": "段 %d" % (len(sections) + 1),
            "start": round(start, 2),
            "end": round(end, 2),
        })
    return sections


def harmonize_boundaries(boundaries, features, duration, min_seconds=DEFAULT_MIN_SECONDS):
    """统一重复音频区间的相对切分，返回 (new_boundaries, info)。"""
    result = [dict(item) for item in boundaries]
    info = {"offsets": [], "shared_cuts": 0, "projected": 0}
    if not result or len(features) < 8:
        return result, info
    normalized = _standardize([item[1] for item in features])
    coarse = _coarse_repeat_sequence(features, normalized)
    min_span = max(REPEAT_MIN_SPAN, min_seconds)
    min_lag = max(REPEAT_MIN_LAG, 2.0 * min_seconds)
    spans = _repeat_similarity_spans(coarse, step=REPEAT_STEP, min_span=min_span, min_lag=min_lag)
    offsets = _dominant_repeat_offsets(spans, duration, min_span=min_span)
    for coverage, lag, intervals in offsets:
        lag = _refine_repeat_offset(features, normalized, lag, intervals)
        info["offsets"].append({
            "lag": round(lag, 2),
            "coverage": round(coverage, 2),
            "intervals": [[round(start, 2), round(end, 2)] for start, end in intervals],
        })
        current = [dict(item) for item in result]
        for start, end in intervals:
            other_start = start + lag
            other_end = end + lag
            if other_end > duration + 1e-6:
                continue
            rel_entries = []
            for item in current:
                if item.get("confidence", 0.0) < REPEAT_SOURCE_CONFIDENCE:
                    continue
                time = item["time"]
                if start + REPEAT_INSET < time < end - REPEAT_INSET:
                    rel_entries.append((time - start, item["confidence"], item["novelty"]))
                elif other_start + REPEAT_INSET < time < other_end - REPEAT_INSET:
                    rel_entries.append((time - other_start, item["confidence"], item["novelty"]))
            if not rel_entries:
                continue
            rel_entries.sort()
            clusters = []
            for rel, confidence, novelty in rel_entries:
                if clusters and rel - clusters[-1][0] <= REPEAT_MATCH_TOLERANCE:
                    clusters[-1][1].append((rel, confidence, novelty))
                else:
                    clusters.append([rel, [(rel, confidence, novelty)]])
            candidates = []
            for _first, members in clusters:
                best = max(members, key=lambda value: value[1])
                candidates.append({"rel": best[0], "confidence": best[1], "novelty": best[2]})
            chosen = []
            for candidate in sorted(candidates, key=lambda value: (-value["confidence"], value["rel"])):
                rel = candidate["rel"]
                time_a = start + rel
                time_b = other_start + rel
                if (time_a < min_seconds or time_b < min_seconds
                        or time_a > duration - min_seconds or time_b > duration - min_seconds):
                    continue
                if any(abs(rel - other["rel"]) < min_seconds for other in chosen):
                    continue
                conflict = False
                for item in current:
                    time = item["time"]
                    if (start + REPEAT_INSET < time < end - REPEAT_INSET
                            or other_start + REPEAT_INSET < time < other_end - REPEAT_INSET):
                        continue
                    if abs(time - time_a) < min_seconds or abs(time - time_b) < min_seconds:
                        conflict = True
                        break
                if conflict:
                    continue
                chosen.append(candidate)
            if not chosen:
                continue
            current = [item for item in current
                       if not (start + REPEAT_INSET < item["time"] < end - REPEAT_INSET
                               or other_start + REPEAT_INSET < item["time"] < other_end - REPEAT_INSET)]
            for candidate in chosen:
                for base in (start, other_start):
                    current.append({
                        "time": round(base + candidate["rel"], 2),
                        "confidence": candidate["confidence"],
                        "novelty": candidate["novelty"],
                        "used": True,
                        "kept": True,
                        "projected": True,
                    })
                info["shared_cuts"] += 1
            result = current
    result.sort(key=lambda item: (item["time"], -item.get("confidence", 0.0)))
    deduped = []
    for item in result:
        if deduped and abs(item["time"] - deduped[-1]["time"]) < 0.05:
            continue
        deduped.append(item)
    info["projected"] = sum(1 for item in deduped if item.get("projected"))
    return deduped, info


def _section_metadata(src, section, include_bpm=True, include_key=True):
    """一段的自动 BPM / 调性（与 --struct 省略段内元数据时的自动判定同源）。"""
    if not include_bpm and not include_key:
        return {}
    start = section["start"]
    end = min(section["end"], src.duration)
    if end - start < MIN_SECTION_SECONDS:
        return {}
    try:
        features = features_from_source(src, start=start, end=end, full=True)
    except (ValueError, OSError):
        return {}
    if getattr(features, "is_silent", False):
        return {}
    meta = {}
    if include_bpm and features.tempo_bpm > 0:
        try:
            meta["bpm"] = round(validate_bpm(features.tempo_bpm), 1)
        except ValueError:
            pass
    if include_key:
        label = features.key_label
        if label and label != "调式不明":
            try:
                validate_key(label)
            except ValueError:
                pass
            else:
                meta["key"] = label
    return meta


def attach_metadata(sections, src, include_bpm=True, include_key=True):
    """给每段补上自动检测的 bpm / key（原地更新并返回 sections）。"""
    if not include_bpm and not include_key:
        return sections
    for section in sections:
        section.update(_section_metadata(src, section, include_bpm, include_key))
    return sections


# 半成品草稿加工与标准版共用同一套实现（auto_sections.py），只换输出头里的程序名
load_draft = _draft.load_draft
parse_draft = _draft.parse_draft
fill_draft_metadata = _draft.fill_draft_metadata


def render_refined_text(entries, source, duration, draft_path, skipped=None,
                        include_bpm=True, include_key=True):
    return _draft.render_refined_text(entries, source, duration, draft_path,
                                      skipped=skipped, program=PROGRAM,
                                      include_bpm=include_bpm, include_key=include_key)


def build_refined_document(source, duration, draft_path, entries, skipped=None,
                           include_bpm=True, include_key=True):
    return _draft.build_refined_document(source, duration, draft_path, entries,
                                         skipped=skipped, tool=TOOL,
                                         include_bpm=include_bpm, include_key=include_key)


def _meta_suffix(section):
    parts = []
    if section.get("bpm") is not None:
        parts.append("bpm=%.1f" % section["bpm"])
    if section.get("key"):
        parts.append("key=%s" % section["key"])
    return (", " + ", ".join(parts)) if parts else ""


def _clock(seconds):
    """秒 → `分:秒.百分秒`（超过一小时用 `时:分:秒`），能被 parse_timestamp 原样读回。"""
    hundredths = int(round(max(0.0, seconds) * 100))
    hours, rest = divmod(hundredths, 360000)
    minutes, rest = divmod(rest, 6000)
    whole, fraction = divmod(rest, 100)
    if hours:
        return "%d:%02d:%02d.%02d" % (hours, minutes, whole, fraction)
    return "%d:%02d.%02d" % (minutes, whole, fraction)


def render_text(sections, source, duration, params, merged=None, repeat_info=None):
    meta_fields = []
    if params.get("include_bpm", True):
        meta_fields.append("bpm")
    if params.get("include_key", True):
        meta_fields.append("key")
    lines = [
        "# 自动分段草稿 · %s（%s）" % (PROGRAM, __version__),
        "# 来源：%s · 时长 %.1f 秒 · %d 段" % (os.path.basename(source), duration, len(sections)),
        "# 参数：帧 %.1f 秒 / 步进 %.1f 秒 / 最短段 %.1f 秒 / 阈值 %.1fσ / 置信门槛 %.2f"
        % (params["window"], params["hop"], params["min_seconds"], params["sigma"],
           params.get("min_confidence", 0.0)),
    ]
    if meta_fields:
        lines.append("# 每段附自动检测的 %s（该段音频的自动判定，可手改；改边界后请重跑同步）"
                     % " / ".join(meta_fields))
    lines.append("# 这是草稿：边界可能多切或少切，改完再交给 lib/main.py --struct")
    if merged:
        lines.append(
            "# 置信门槛砍掉 %d 条弱边界，已并入相邻段（哪条并给谁见 --json 的 merged）"
            % len(merged)
        )
    if repeat_info and repeat_info.get("offsets") and repeat_info.get("shared_cuts"):
        lags = "、".join("%.2f 秒" % item["lag"] for item in repeat_info["offsets"])
        lines.append("# 重复段落一致性：按 %s 的重复偏移统一了 %d 处相对切分"
                     % (lags, repeat_info["shared_cuts"]))
    lines.append("")
    for section in sections:
        lines.append("%s=%s-%s%s" % (section["title"], _clock(section["start"]),
                                     _clock(section["end"]), _meta_suffix(section)))
    return "\n".join(lines) + "\n"


def build_document(source, duration, sections, boundaries, candidates, params, merged=None,
                   repeat_info=None):
    boundary_docs = []
    for item in boundaries:
        entry = {
            "time": item["time"], "confidence": item["confidence"],
            "novelty": item["novelty"], "kept": item.get("kept", True),
        }
        if item.get("projected"):
            entry["projected"] = True
        boundary_docs.append(entry)
    return {
        "kind": "sections-draft",
        "version": __version__,
        "source": os.path.abspath(source),
        "duration": round(duration, 2),
        "params": params,
        "boundaries": boundary_docs,
        "candidates": candidates,
        "merged": merged or [],
        "repeat": repeat_info or {"offsets": [], "shared_cuts": 0, "projected": 0},
        "sections": sections,
    }


def _write(path, payload):
    directory = os.path.dirname(os.path.abspath(path))
    if directory:
        os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(payload)


def _default_out(path):
    return "%s.sections.txt" % os.path.splitext(os.path.abspath(path))[0]


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python lib/tools/auto_sections_high_precision.py",
        description="高精度自动分段草稿（边界精修 + 重复段落一致性 + 稳定元数据）："
                    "输出与 `lib/main.py --struct` 兼容的文本（不产生情绪结论）。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例：\n"
               "  python lib/tools/auto_sections_high_precision.py 歌.mp3\n"
               "  python lib/tools/auto_sections_high_precision.py 歌.mp3 --json 草稿.json --min-seconds 12\n"
               "  python lib/tools/auto_sections_high_precision.py 歌.mp3 --draft 草稿.txt\n"
               "      # 加工半成品草稿：保留标题、区间和已有 bpm/key，只补缺失项\n"
               "  # 改完草稿后：python lib/main.py 歌.mp3 --struct 歌.sections.txt --out 报告.json\n",
    )
    parser.add_argument("path", help="一个音频文件")
    parser.add_argument("--draft", metavar="PATH", default=None,
                        help="已有半成品草稿：保留其标签、时间区间与已写的 bpm / key，"
                             "只对缺失的字段按音频逐段补全（- 表示从标准输入读）")
    parser.add_argument("--out", metavar="PATH", default=None,
                        help="分段文本输出路径（默认 <音频名>.sections.txt；带 --draft 时默认写回草稿本身；"
                             "- 表示打印到标准输出、不写文件）")
    parser.add_argument("--json", metavar="PATH", default=None,
                        help="另存一份带置信度与备选边界的 JSON")
    parser.add_argument("--min-seconds", type=float, default=DEFAULT_MIN_SECONDS,
                        help="最短段长（秒），默认 %.0f" % DEFAULT_MIN_SECONDS)
    parser.add_argument("--threshold", type=float, default=DEFAULT_SIGMA,
                        help="新颖度门槛（均值 + kσ），默认 %.1f；越大越少切" % DEFAULT_SIGMA)
    parser.add_argument("--min-confidence", type=float, default=DEFAULT_MIN_CONFIDENCE,
                        help="边界置信门槛 0~1，默认 %.2f（弱边界并掉，不全量导出；传 0 全量导出）；"
                             "低于它的边界不写入，两侧的段合并（合并到更强边界那一侧）"
                             % DEFAULT_MIN_CONFIDENCE)
    parser.add_argument("--window", type=float, default=FRAME_WINDOW,
                        help="帧长（秒），默认 %.1f" % FRAME_WINDOW)
    parser.add_argument("--hop", type=float, default=FRAME_HOP,
                        help="帧步进（秒），默认 %.1f；越小边界越细也越慢" % FRAME_HOP)
    parser.add_argument("--no-repeat-consistency", action="store_true",
                        help="关闭重复段落一致性收尾（默认开启：相同内容重复出现时共用一套相对切分）")
    parser.add_argument("--no-boundary-refine", action="store_true",
                        help="关闭边界时间精修（默认开启：用短窗变化起点修正粗定位的 1~2 秒偏移）")
    parser.add_argument("--no-key-consistency", action="store_true",
                        help="关闭稳定 key/bpm 元数据（默认开启：按 2.42.0 旧式粗分段的调性区域继承，避免边界改动导致调性翻转）")
    parser.add_argument("--no-bpm", action="store_true",
                        help="不自动补充 bpm（已有 bpm 原样保留）")
    parser.add_argument("--no-key", action="store_true",
                        help="不自动补充 key（已有 key 原样保留）")
    args = parser.parse_args(argv)

    if os.path.isdir(args.path):
        sys.stderr.write("自动分段只接受单个音频文件（目录请先挑一首）。\n")
        return 2
    if args.min_seconds < MIN_SECTION_SECONDS:
        sys.stderr.write("--min-seconds 不能小于 %.1f 秒。\n" % MIN_SECTION_SECONDS)
        return 2
    if args.threshold < 0.0:
        sys.stderr.write("--threshold 不能为负。\n")
        return 2
    if not 0.0 <= args.min_confidence <= 1.0:
        sys.stderr.write("--min-confidence 应在 0~1 之间（收到 %s）。\n" % args.min_confidence)
        return 2
    if args.hop <= 0.0 or args.window <= args.hop:
        sys.stderr.write("要求 0 < --hop < --window。\n")
        return 2

    if args.draft is not None:
        return _draft.run_draft_mode(args, program=PROGRAM, tool=TOOL)

    try:
        src = read_audio(args.path)
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2

    factor = max(1, int(src.rate // TARGET_RATE))
    try:
        mix, rate = _mixdown(src, factor)
    except (ValueError, OSError) as exc:
        sys.stderr.write("%s\n" % exc)
        return 2
    if not mix:
        sys.stderr.write("音频没有可用样本：%s\n" % args.path)
        return 2

    features = _frame_features(mix, rate, args.window, args.hop)
    if len(features) < 4:
        sys.stderr.write(
            "音频太短（%.1f 秒），至少需要 %.1f 秒才能猜边界。\n"
            % (src.duration, args.window * 4)
        )
        return 2

    duration = len(mix) / float(rate)
    peak_db = max(item[1][0] for item in features)
    if peak_db <= SILENCE_DB:
        sys.stderr.write("提示：整首接近静音，边界不可靠，只输出一整段。\n")

    sections, boundaries, candidates = detect(
        features, duration, min_seconds=args.min_seconds, sigma=args.threshold
    )
    if not args.no_boundary_refine:
        boundaries = refine_boundaries(boundaries, mix, rate, duration, args.min_seconds)
        sections = _sections_from_boundaries(boundaries, duration)
    draft, kept, merged = prune_boundaries(sections, boundaries, args.min_confidence)
    repeat_info = {"offsets": [], "shared_cuts": 0, "projected": 0}
    document_boundaries = boundaries
    if not args.no_repeat_consistency:
        kept, repeat_info = harmonize_boundaries(
            kept, features, duration, min_seconds=args.min_seconds
        )
        if repeat_info["shared_cuts"]:
            draft = _sections_from_boundaries(kept, duration)
            final_times = [item["time"] for item in kept]
            for item in boundaries:
                item["kept"] = any(abs(item["time"] - time) < 0.05 for time in final_times)
            document_boundaries = list(boundaries)
            for item in kept:
                if not item.get("projected"):
                    continue
                if any(abs(item["time"] - boundary["time"]) < 0.05
                       for boundary in document_boundaries):
                    continue
                document_boundaries.append(item)
            document_boundaries.sort(key=lambda item: item["time"])
    include_bpm = not args.no_bpm
    include_key = not args.no_key
    if args.no_key_consistency:
        attach_metadata(draft, src, include_bpm=include_bpm, include_key=include_key)
    elif include_bpm or include_key:
        regions = key_regions(features, duration, min_seconds=args.min_seconds,
                               sigma=args.threshold)
        attach_metadata(regions, src, include_bpm=include_bpm, include_key=include_key)
        attach_region_metadata(draft, regions, include_bpm=include_bpm, include_key=include_key)
    params = {
        "window": args.window,
        "hop": args.hop,
        "min_seconds": args.min_seconds,
        "sigma": args.threshold,
        "min_confidence": args.min_confidence,
        "boundary_refine": not args.no_boundary_refine,
        "repeat_consistency": not args.no_repeat_consistency,
        "key_consistency": not args.no_key_consistency,
        "include_bpm": include_bpm,
        "include_key": include_key,
    }

    text = render_text(draft, args.path, duration, params, merged=merged, repeat_info=repeat_info)
    stream = sys.stderr if args.out == "-" else sys.stdout
    out_path = None if args.out == "-" else (args.out or _default_out(args.path))
    try:
        if out_path is None:
            sys.stdout.write(text)
            sys.stdout.flush()
        else:
            _write(out_path, text)
        if args.json:
            document = build_document(args.path, duration, draft, document_boundaries,
                                      candidates, params, merged=merged, repeat_info=repeat_info)
            _write(args.json, json.dumps(document, ensure_ascii=False, indent=2))
    except OSError as exc:
        sys.stderr.write("写入失败：%s\n" % exc)
        return 2

    def note(line):
        print(line, file=stream)

    note("自动分段草稿 · %s" % os.path.basename(args.path))
    note(" 时长 %.1f 秒 · %d 段 · %d 个边界（最短段 %.0f 秒，阈值 %.1fσ，置信门槛 %.2f）"
         % (duration, len(draft), len(kept), args.min_seconds, args.threshold,
            args.min_confidence))
    for section in draft:
        mark = ""
        for boundary in kept:
            if abs(boundary["time"] - section["start"]) < 0.01:
                mark = "（边界置信 %.2f）" % boundary["confidence"]
        meta = ""
        if section.get("bpm") is not None:
            meta += "  bpm=%.1f" % section["bpm"]
        if section.get("key"):
            meta += "  key=%s" % section["key"]
        note(" %s  %s–%s%s %s" % (section["title"], _clock(section["start"]),
                                  _clock(section["end"]), meta, mark))
    for item in merged:
        note(" 合并  %s（置信 %.2f < %.2f）→ %s + %s = %s–%s"
             % (_clock(item["time"]), item["confidence"], item["threshold"],
                item["between"][0], item["between"][1],
                _clock(item["merged_start"]), _clock(item["merged_end"])))
    if repeat_info.get("offsets") and repeat_info.get("shared_cuts"):
        lags = "、".join("%.2f 秒" % item["lag"] for item in repeat_info["offsets"])
        note(" 重复段落一致性：重复偏移 %s · 统一 %d 处相对切分（%d 条投影边界）"
             % (lags, repeat_info["shared_cuts"], repeat_info["projected"]))
    if kept:
        strongest = sorted(kept, key=lambda item: -item["confidence"])[:3]
        note(" 最可信的边界：%s" % "、".join(
            "%s（%.2f）" % (_clock(item["time"]), item["confidence"]) for item in strongest
        ))
    if out_path:
        note(" 已写入 %s" % os.path.abspath(out_path))
    else:
        note(" （草稿文本已打印到标准输出，未写文件）")
    if args.json:
        note(" JSON   %s" % os.path.abspath(args.json))
    if out_path:
        note(" 下一步 python lib/main.py \"%s\" --struct \"%s\"" % (args.path, out_path))
    else:
        note(" 下一步 python lib/main.py \"%s\" --struct - <草稿文本" % args.path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
