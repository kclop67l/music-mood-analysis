"""音频特征提取：时间域、频域、节拍与调性。"""

import math
from dataclasses import dataclass, field
from typing import List

from . import dsp
from .audio_errors import AudioError
from .audiofile import read_audio

TARGET_RATE = 5500.0     # 降采样目标，Nyquist 2.75 kHz，足够覆盖乐音基频与低次谐波
ENVELOPE_FPS = 64.0      # 能量包络帧率，决定 BPM 分辨率
FRAME_SIZE = 2048        # 频谱帧长（必须是 2 的幂）
WINDOW_FRAMES = 3        # 每个分析窗包含的帧数
DEFAULT_SECONDS = 60.0   # 默认分析时长；显式区间或 full=True 不受此限
MIN_WINDOWS = 4
MAX_WINDOWS = 16
WINDOW_SPACING = 4.0     # 每 4 秒取一个分析窗

SILENCE_DB = -55.0

# 手动 BPM 合法范围
MIN_BPM = 20.0
MAX_BPM = 400.0

# 手动 key 的调式明确度下限
MANUAL_KEY_STRENGTH = 0.75

_NOTE_LETTERS = ("A", "B", "C", "D", "E", "F", "G")
_MAJOR_WORDS = ("", "maj", "major", "大调", "大")
_MINOR_WORDS = ("m", "min", "minor", "小调", "小")
_KEY_HINT = "调性写法应为 根音 + 可选的大/小调后缀，例如 C、Am、F#m、Bb、Db 大调（收到 %r）"

# 公共频谱分析频段
BAND_ALL = (20.0, 2000.0)
BAND_LOW = (20.0, 250.0)
BAND_HIGH = (1000.0, 2000.0)
CHROMA_BAND = (65.0, 2000.0)


@dataclass
class AudioFeatures(object):
    """一首（或一段）音频的客观特征。"""

    duration: float
    analyzed_seconds: float
    sample_rate: int
    analysis_rate: float
    channels: int
    bits: int
    windows: int
    tempo_bpm: float
    tempo_strength: float
    onset_rate: float
    rms_db: float
    frame_dynamic_db: float
    dynamic_db: float
    centroid_hz: float
    low_ratio: float
    high_ratio: float
    zcr: float
    flux: float
    key_root: str
    mode: str
    key_corr: float
    mode_strength: float
    chroma: List[float] = field(default_factory=list)
    container: str = "WAV"
    codec: str = "PCM 16 bit"
    tempo_source: str = "detected"   # detected | manual
    tempo_detected: float = 0.0      # 自动检测值，手动覆盖时用于对照
    key_source: str = "detected"     # detected | manual
    key_detected: str = ""           # 自动判定的调式，手动覆盖时用于对照
    mode_strength_detected: float = 0.0   # 自动判定的明确度（mode_strength 是生效值）
    segment_start: float = 0.0       # 实际分析的起止位置（--start/--end）
    segment_end: float = 0.0
    # 音色属性（描述层用）：谱平坦度、起音/衰减
    flatness: float = 0.0
    harmonicity: float = 0.0      # 谱峰功率占比（20~2000 Hz）：越高能量越集中在谐波峰上
    peak_count: float = 0.0       # 每帧谱峰数（20~2000 Hz，高于帧中位幅度 3 倍的局部极大）
    floor_flatness: float = 0.0   # 最安静 20% 帧的谱平坦度（安静处干净程度）
    chroma_entropy: float = 0.0   # 音级分散度：0 单一音级，1 十二音级均匀
    clipping_ratio: float = 0.0   # 达到满幅（±99.9%）的样本占比
    peak_dbfs: float = -120.0     # 样本峰值 dBFS
    dc_offset: float = 0.0        # 样本均值（[-1,1] 尺度）
    silence_ratio: float = 0.0    # 低于 -60 dBFS 的包络帧占比
    attack_ms: float = 0.0
    decay_s: float = 0.0
    # 动态走向：整体斜率与最长的一段持续上升（只描述响度包络，不判段落角色）
    trend_slope: float = 0.0
    rise_seconds: float = 0.0
    rise_gain_db: float = 0.0
    rise_start: float = 0.0
    rise_strength: float = 0.0

    @property
    def key_label(self):
        return key_label(self.key_root, self.mode)

    @property
    def is_silent(self):
        return self.rms_db <= SILENCE_DB

    def to_dict(self):
        return {
            "duration": round(self.duration, 3),
            "analyzed_seconds": round(self.analyzed_seconds, 3),
            "sample_rate": self.sample_rate,
            "analysis_rate": round(self.analysis_rate, 1),
            "channels": self.channels,
            "bits": self.bits,
            "windows": self.windows,
            "tempo_bpm": round(self.tempo_bpm, 1),
            "tempo_strength": round(self.tempo_strength, 3),
            "tempo_source": self.tempo_source,
            "tempo_detected": round(self.tempo_detected, 1),
            "onset_rate": round(self.onset_rate, 2),
            "rms_db": round(self.rms_db, 2),
            "frame_dynamic_db": round(self.frame_dynamic_db, 2),
            "dynamic_db": round(self.dynamic_db, 2),
            "centroid_hz": round(self.centroid_hz, 1),
            "low_ratio": round(self.low_ratio, 3),
            "high_ratio": round(self.high_ratio, 3),
            "zcr": round(self.zcr, 4),
            "flux": round(self.flux, 4),
            "key": self.key_label,
            "key_corr": round(self.key_corr, 3),
            "mode_strength": round(self.mode_strength, 3),
            "key_source": self.key_source,
            "key_detected": self.key_detected,
            "mode_strength_detected": round(self.mode_strength_detected, 3),
            "chroma": [round(value, 4) for value in self.chroma],
            "container": self.container,
            "codec": self.codec,
            "segment_start": round(self.segment_start, 3),
            "segment_end": round(self.segment_end, 3),
            "flatness": round(self.flatness, 4),
            "harmonicity": round(self.harmonicity, 4),
            "peak_count": round(self.peak_count, 1),
            "floor_flatness": round(self.floor_flatness, 4),
            "chroma_entropy": round(self.chroma_entropy, 3),
            "clipping_ratio": round(self.clipping_ratio, 5),
            "peak_dbfs": round(self.peak_dbfs, 2),
            "dc_offset": round(self.dc_offset, 5),
            "silence_ratio": round(self.silence_ratio, 4),
            "attack_ms": round(self.attack_ms, 1),
            "decay_s": round(self.decay_s, 3),
            "trend_slope": round(self.trend_slope, 3),
            "rise_seconds": round(self.rise_seconds, 2),
            "rise_gain_db": round(self.rise_gain_db, 2),
            "rise_start": round(self.rise_start, 2),
            "rise_strength": round(self.rise_strength, 3),
        }


def _block_sum(samples, factor, first=0, last=None):
    """按 factor 做块求和（未除以 factor），等价于一次粗略低通 + 降采样。"""
    stop = len(samples) if last is None else min(len(samples), last)
    count = max(0, stop - first)
    if factor <= 1:
        return list(samples[first:first + count])
    blocks = count // factor
    out = []
    append = out.append
    for index in range(blocks):
        start = first + index * factor
        append(sum(samples[start:start + factor]))
    return out


def _mixdown(src, factor, start=0.0, end=None):
    """降采样并混成单声道，返回 [-1, 1] 的浮点样本与有效采样率。"""
    first = int(max(0.0, start) * src.rate)
    last = None if end is None else int(end * src.rate)
    per_channel = [_block_sum(channel, factor, first, last) for channel in src.channels]
    count = min(len(block) for block in per_channel)
    gain = src.scale / (factor * float(len(per_channel)))
    offset = src.offset

    if len(per_channel) == 1:
        channel = per_channel[0]
        mix = [channel[i] * gain + offset for i in range(count)]
    else:
        first_channel, second_channel = per_channel[0], per_channel[1]
        mix = [(first_channel[i] + second_channel[i]) * gain + offset for i in range(count)]
    return mix, src.rate / float(factor)


def _percentile(sorted_values, ratio):
    if not sorted_values:
        return 0.0
    index = int(round((len(sorted_values) - 1) * ratio))
    return sorted_values[index]


# 低于这个电平的帧视为静音/淡入淡出边缘，不参与动态分位计算：
# 否则一段长静音 + 一段正常演奏会被算成"动态很宽"。
SILENCE_FLOOR_DB = -60.0
CLIPPING_LEVEL = 0.999       # 归一化幅度达到这里就记作满幅（削波）


def _range_db(values):
    kept = [value for value in values if value >= SILENCE_FLOOR_DB]
    if len(kept) < 2:
        kept = list(values)
    if len(kept) < 2:
        return 0.0
    kept.sort()
    return _percentile(kept, 0.95) - _percentile(kept, 0.10)


def _macro_range_db(energies, fps):
    """1 秒窗 RMS 的 95−10（0.5 秒步进）：整曲动态用，抗瞬态、跨切分长度稳定。"""
    step = max(1, int(round(fps)))
    hop = max(1, int(round(fps * 0.5)))
    if len(energies) < step * 2:
        return None
    values = []
    for start in range(0, len(energies) - step + 1, hop):
        power = sum(energies[start:start + step]) / float(step)
        db = 10.0 * math.log10(power) if power > 1e-12 else -120.0
        if db >= SILENCE_FLOOR_DB:
            values.append(db)
    if len(values) < 2:
        return None
    values.sort()
    return _percentile(values, 0.95) - _percentile(values, 0.10)


def _envelope(mix, hop):
    energies = []
    append = energies.append
    for index in range(len(mix) // hop):
        start = index * hop
        segment = mix[start:start + hop]
        total = 0.0
        for value in segment:
            total += value * value
        append(total / hop)
    return energies


def _zero_crossing_rate(mix, rate):
    """过零率（次/秒）。"""
    if len(mix) < 2:
        return 0.0
    changes = 0
    previous = mix[0]
    for value in mix[1:]:
        if (value >= 0.0) != (previous >= 0.0):
            changes += 1
        previous = value
    seconds = len(mix) / float(rate)
    return changes / seconds if seconds > 0 else 0.0


def _onset_rate(energies, fps):
    """每秒钟有多少次起音（击点）。带 0.2 秒不应期，避免同一次起音被重复计数。"""
    if len(energies) < 6:
        return 0.0
    smoothed = [
        (energies[i] + energies[i + 1] + energies[i + 2]) / 3.0
        for i in range(len(energies) - 2)
    ]
    increases = [max(0.0, smoothed[i] - smoothed[i - 1]) for i in range(1, len(smoothed))]
    if not increases:
        return 0.0
    mean = sum(increases) / len(increases)
    variance = sum((value - mean) ** 2 for value in increases) / len(increases)
    threshold = mean + 0.6 * math.sqrt(variance)
    refractory = max(1, int(0.2 * fps))
    peaks = 0
    last_peak = -refractory
    for index in range(1, len(increases) - 1):
        value = increases[index]
        if value <= threshold or value < increases[index - 1] or value < increases[index + 1]:
            continue
        if index - last_peak < refractory:
            continue
        peaks += 1
        last_peak = index
    return peaks / (len(energies) / fps)


def _attack_decay(energies, fps):
    """估计起音时间（ms）与衰减长度（秒）。"""
    if len(energies) < 8:
        return 0.0, 0.0
    smooth = [
        (energies[i] + energies[i + 1] + energies[i + 2]) / 3.0
        for i in range(len(energies) - 2)
    ]
    increments = [smooth[i] - smooth[i - 1] for i in range(1, len(smooth))]
    if not increments:
        return 0.0, 0.0
    mean = sum(increments) / len(increments)
    variance = sum((value - mean) ** 2 for value in increments) / len(increments)
    threshold = mean + 0.8 * math.sqrt(variance)

    onsets = []
    refractory = max(1, int(0.12 * fps))
    last = -refractory
    for index, rise in enumerate(increments):
        if rise <= threshold or index - last < refractory:
            continue
        onsets.append(index + 1)
        last = index

    attacks = []
    decays = []
    peak_span = max(2, int(0.25 * fps))
    decay_span = max(4, int(1.2 * fps))
    for onset in onsets[:200]:
        window = smooth[onset:onset + peak_span]
        if not window:
            continue
        peak_value = max(window)
        peak_index = onset + window.index(peak_value)
        if peak_value <= smooth[onset] * 1.15:
            continue
        attack_ms = (peak_index - onset) * 1000.0 / fps
        # 超过 150 ms 的上升段按持续音处理
        if attack_ms > 150.0:
            continue
        attacks.append(attack_ms)
        floor = peak_value * 0.1
        tail = smooth[peak_index:peak_index + decay_span]
        decayed = next((i for i, value in enumerate(tail) if value <= floor), None)
        if decayed is not None:
            decays.append(decayed / fps)

    if len(attacks) < 2:
        return 0.0, 0.0
    attacks.sort()
    decays.sort()
    attack_ms = attacks[len(attacks) // 2]
    decay_s = decays[len(decays) // 2] if decays else 0.0
    return attack_ms, decay_s


TREND_WINDOW_SECONDS = 8.0
TREND_HOP_SECONDS = 2.0
TREND_MIN_GAIN_DB = 6.0
TREND_MIN_SLOPE = 0.4
TREND_MONOTONIC = 0.55
# 走向判定门槛：窗口 ≥6 dB、跨度 ≥8 秒
RISE_MIN_SECONDS = 8.0
RISE_MIN_GAIN_DB = 6.0


def _slope_db_per_s(values, fps):
    """最小二乘斜率，单位 dB/秒。"""
    count = len(values)
    if count < 2:
        return 0.0
    mean_x = (count - 1) / 2.0
    mean_y = sum(values) / count
    denominator = sum((i - mean_x) ** 2 for i in range(count))
    if denominator <= 0:
        return 0.0
    numerator = sum((values[i] - mean_y) * (i - mean_x) for i in range(count))
    return numerator / denominator * fps


def _trend(energies, fps):
    """返回响度包络的整体斜率与最长持续上升段。"""
    empty = {
        "slope": 0.0, "rise_seconds": 0.0, "rise_gain_db": 0.0,
        "rise_start": 0.0, "rise_strength": 0.0,
    }
    count = len(energies)
    if count < int(fps * 2):
        return empty

    db = [10.0 * math.log10(power) if power > 1e-12 else -120.0 for power in energies]
    smooth_n = max(1, int(fps * 0.4))
    prefix = [0.0]
    for value in db:
        prefix.append(prefix[-1] + value)
    smooth = []
    half = smooth_n // 2
    for index in range(count):
        low = max(0, index - half)
        high = min(count, index + half + 1)
        smooth.append((prefix[high] - prefix[low]) / float(high - low))

    seconds = count / float(fps)
    window = int(max(2.0, min(TREND_WINDOW_SECONDS, seconds * 0.6)) * fps)
    hop = int(max(0.5, min(TREND_HOP_SECONDS, window / fps / 2.0)) * fps)
    if window < 4 or hop < 1:
        return dict(empty, slope=round(_slope_db_per_s(smooth, fps), 3))

    rising = []
    for start in range(0, count - window + 1, hop):
        segment = smooth[start:start + window]
        slope = _slope_db_per_s(segment, fps)
        gain = segment[-1] - segment[0]
        if slope < TREND_MIN_SLOPE or gain < TREND_MIN_GAIN_DB:
            continue
        blocks = max(3, window // max(1, int(fps * 0.5)))
        step = len(segment) / float(blocks)
        means = []
        for k in range(blocks):
            part = segment[int(k * step):int((k + 1) * step)]
            means.append(sum(part) / len(part) if part else 0.0)
        rises = sum(1 for k in range(1, blocks) if means[k] > means[k - 1])
        if rises / float(blocks - 1) < TREND_MONOTONIC:
            continue
        rising.append((start, start + window))

    if not rising:
        return dict(empty, slope=round(_slope_db_per_s(smooth, fps), 3))

    spans = []
    current_start, current_end = rising[0]
    for start, end in rising[1:]:
        if start <= current_end + hop:
            current_end = max(current_end, end)
        else:
            spans.append((current_start, current_end))
            current_start, current_end = start, end
    spans.append((current_start, current_end))

    best = max(spans, key=lambda span: smooth[span[1] - 1] - smooth[span[0]])
    gain = smooth[best[1] - 1] - smooth[best[0]]
    return {
        "slope": round(_slope_db_per_s(smooth, fps), 3),
        "rise_seconds": round((best[1] - best[0]) / float(fps), 2),
        "rise_gain_db": round(gain, 2),
        "rise_start": round(best[0] / float(fps), 2),
        "rise_strength": round(min(1.0, max(0.0, gain) / 12.0), 3),
    }


def _flatness(magnitudes, low_bin, high_bin):
    """返回公共频段的谱平坦度（0~1）。"""
    values = magnitudes[low_bin:high_bin + 1]
    if not values:
        return 0.0
    log_sum = 0.0
    linear_sum = 0.0
    for value in values:
        log_sum += math.log(value + 1e-12)
        linear_sum += value
    if linear_sum <= 0:
        return 0.0
    count = float(len(values))
    geometric = math.exp(log_sum / count)
    arithmetic = linear_sum / count
    return min(1.0, geometric / arithmetic)


def _peak_power_share(magnitudes, low_bin, high_bin, median_multiple=3.0):
    """返回单帧谱峰功率占公共频段总功率的比例（0~1）。"""
    band = magnitudes[low_bin:high_bin + 1]
    if len(band) < 3:
        return 0.0
    ordered = sorted(band)
    median = ordered[len(ordered) // 2]
    total = 0.0
    for value in band:
        total += value * value
    if total <= 0:
        return 0.0
    cut = median * median_multiple
    peak_power = 0.0
    for index in range(1, len(band) - 1):
        value = band[index]
        if value > band[index - 1] and value >= band[index + 1] and value > cut:
            peak_power += value * value
    return min(1.0, peak_power / total)


def _peak_count(magnitudes, low_bin, high_bin, floor_ratio=0.03):
    """一帧里的谱峰个数：高于帧峰值 3% 的局部极大值（只数 20~2000 Hz）。"""
    band = magnitudes[low_bin:high_bin + 1]
    if len(band) < 3:
        return 0.0
    top = max(band)
    if top <= 0:
        return 0.0
    cut = top * floor_ratio
    count = 0
    for index in range(1, len(band) - 1):
        if band[index] > band[index - 1] and band[index] >= band[index + 1] and band[index] > cut:
            count += 1
    return float(count)


def _spectral_stats(mix, rate, windows):
    """在若干分析窗上统计频谱特征。"""
    size = FRAME_SIZE
    window = dsp.hann_window(size)
    span = size * WINDOW_FRAMES
    freqs = [i * rate / float(size) for i in range(size // 2)]

    usable = len(mix)
    if usable < size:
        return {
            "centroid": 0.0, "low": 0.0, "high": 0.0,
            "flux": 0.0, "chroma": [0.0] * 12, "windows": 0, "flatness": 0.0,
            "peak_count": 0.0, "floor_flatness": 0.0, "chroma_entropy": 0.0,
            "harmonicity": 0.0,
        }

    if usable <= span:
        positions = [0]
    else:
        count = max(1, min(windows, usable // span))
        step = (usable - span) / float(count - 1) if count > 1 else 0.0
        positions = [int(round(index * step)) for index in range(count)]

    centroid_sum = 0.0
    low_sum = 0.0
    high_sum = 0.0
    energy_sum = 0.0
    flux_sum = 0.0
    flux_count = 0
    chroma_total = [0.0] * 12
    frames = 0
    flatness_sum = 0.0
    harmonicity_sum = 0.0
    peak_sum = 0.0
    frame_pairs = []  # (帧能量, 帧平坦度)，用来找最安静的那批帧
    band_low_bin = max(1, int(BAND_ALL[0] * size / rate))
    band_high_bin = min(size // 2 - 1, int(BAND_ALL[1] * size / rate))
    previous = None  # 跨分析窗保留上一帧，flux 因此反映整段音乐的音色变化

    for position in positions:
        for index in range(WINDOW_FRAMES):
            start = position + index * size
            frame = mix[start:start + size]
            if len(frame) < size:
                break
            magnitudes = dsp.magnitude_spectrum(frame, window, size)
            total = sum(magnitudes[1:])
            if total <= 0:
                continue
            centroid_sum += dsp.spectral_centroid(magnitudes, freqs, low=BAND_ALL[0], high=BAND_ALL[1])
            energy_sum += total
            low_sum += dsp.band_energy(magnitudes, freqs, BAND_LOW[0], BAND_LOW[1])
            high_sum += dsp.band_energy(magnitudes, freqs, BAND_HIGH[0], BAND_HIGH[1])
            chroma = dsp.chroma_vector(magnitudes, freqs, low=CHROMA_BAND[0], high=CHROMA_BAND[1])
            for k in range(12):
                chroma_total[k] += chroma[k]
            frame_flat = _flatness(magnitudes, band_low_bin, band_high_bin)
            flatness_sum += frame_flat
            harmonicity_sum += _peak_power_share(magnitudes, band_low_bin, band_high_bin)
            peak_sum += _peak_count(magnitudes, band_low_bin, band_high_bin)
            frame_pairs.append((sum(value * value for value in frame), frame_flat))
            if previous is not None:
                flux_sum += dsp.spectral_flux(previous, magnitudes)
                flux_count += 1
            previous = magnitudes
            frames += 1

    if frames == 0 or energy_sum <= 0:
        return {
            "centroid": 0.0, "low": 0.0, "high": 0.0,
            "flux": 0.0, "chroma": [0.0] * 12, "windows": 0, "flatness": 0.0,
            "peak_count": 0.0, "floor_flatness": 0.0, "chroma_entropy": 0.0,
            "harmonicity": 0.0,
        }

    chroma_norm = sum(chroma_total) or 1.0
    normalized = [value / chroma_norm for value in chroma_total]
    entropy = 0.0
    for value in normalized:
        if value > 0:
            entropy -= value * math.log(value)
    entropy = entropy / math.log(12.0) if entropy > 0 else 0.0

    quiet_count = max(1, frames // 5)
    quiet_pairs = sorted(frame_pairs, key=lambda pair: pair[0])[:quiet_count]
    floor_flatness = sum(pair[1] for pair in quiet_pairs) / len(quiet_pairs)

    return {
        "centroid": centroid_sum / frames,
        "low": low_sum / energy_sum,
        "high": high_sum / energy_sum,
        "flux": flux_sum / flux_count if flux_count else 0.0,
        "chroma": normalized,
        "windows": len(positions),
        "flatness": flatness_sum / frames,
        "harmonicity": harmonicity_sum / frames,
        "peak_count": peak_sum / frames,
        "floor_flatness": floor_flatness,
        "chroma_entropy": min(1.0, max(0.0, entropy)),
    }


def validate_bpm(bpm):
    """校验手动指定的 BPM。"""
    if bpm is None:
        return None
    try:
        value = float(bpm)
    except (TypeError, ValueError):
        raise AudioError("BPM 必须是数字（收到 %r）" % (bpm,))
    if value != value or value <= 0:  # NaN 或非正数
        raise AudioError("BPM 必须是正数（收到 %s）" % bpm)
    if not (MIN_BPM <= value <= MAX_BPM):
        raise AudioError(
            "BPM 需要在 %.0f~%.0f 之间（收到 %s）" % (MIN_BPM, MAX_BPM, bpm)
        )
    return value


def key_label(root, mode):
    """把 (根音, 调式) 拼成报告里的写法。"""
    if mode == "major":
        return "%s 大调" % root
    if mode == "minor":
        return "%s 小调" % root
    return "调式不明"


def validate_key(value):
    """校验调性写法，返回 (根音, 'major'/'minor')。"""
    if value is None:
        return None
    text = str(value).strip().replace("♯", "#").replace("♭", "b")
    if not text:
        raise AudioError("调性不能为空")
    letter = text[0].upper()
    if letter not in _NOTE_LETTERS:
        raise AudioError(_KEY_HINT % (value,))

    root = letter
    rest = text[1:]
    if rest[:1] in ("#", "b"):
        root += rest[0]
        rest = rest[1:]

    suffix = rest.strip().lower()
    if suffix in _MAJOR_WORDS:
        mode = "major"
    elif suffix in _MINOR_WORDS:
        mode = "minor"
    else:
        raise AudioError(_KEY_HINT % (value,))
    return root, mode


def _resolve_range(duration, start=None, end=None):
    """把 --start/--end 解析成合法的采样区间。"""
    low = 0.0 if start is None else float(start)
    high = duration if end is None else float(end)
    if low < 0:
        raise AudioError("--start 不能为负数（收到 %s）" % start)
    if high <= 0:
        raise AudioError("--end 必须为正数（收到 %s）" % end)
    if low >= duration:
        raise AudioError("--start（%.1fs）超出音频时长（%.1fs）" % (low, duration))
    if low >= high:
        raise AudioError("--start（%s）必须小于 --end（%s）" % (low, high))
    return low, min(high, duration)


def _resolve_window(duration, start=None, end=None, seconds=None, full=False):
    """返回实际分析的 (start, end) 区间。"""
    if start is not None or end is not None:
        return _resolve_range(duration, start, end)
    if full:
        return 0.0, duration
    if seconds is None:
        seconds = DEFAULT_SECONDS
    seconds = float(seconds)
    if seconds <= 0:  # --seconds 0 等同于整首（保留旧行为）
        return 0.0, duration
    return 0.0, min(duration, seconds)


def extract(path, max_seconds=None, raw=None, decoder=None, allow_transcode=True,
            bpm=None, start=None, end=None, full=False, key=None):
    """读取音频并提取特征；bpm/key 可覆盖自动检测。"""
    src = read_audio(path, raw=raw, decoder=decoder, allow_transcode=allow_transcode)
    return features_from_source(
        src, max_seconds=max_seconds, bpm=bpm, start=start, end=end, full=full, key=key
    )


def features_from_source(src, max_seconds=None, bpm=None, start=None, end=None, full=False,
                         key=None):
    """从已解码的音频里提取特征（解码只做一次，分段分析时复用）。"""
    manual_bpm = validate_bpm(bpm)
    manual_key = validate_key(key)
    start, end = _resolve_window(src.duration, start, end, max_seconds, full)

    factor = max(1, int(src.rate // TARGET_RATE))
    mix, rate = _mixdown(src, factor, start, end)
    if not mix:
        raise ValueError("音频没有可用样本：%.2fs~%.2fs" % (start, end))

    hop = max(1, int(rate // ENVELOPE_FPS))
    energies = _envelope(mix, hop)
    if not energies:
        raise ValueError("音频过短，无法提取包络：%.2fs~%.2fs" % (start, end))

    mean_power = sum(energies) / len(energies)
    rms = math.sqrt(max(mean_power, 0.0))
    rms_db = 20.0 * math.log10(rms) if rms > 1e-6 else -80.0

    fps = rate / float(hop)
    db_frames = sorted(
        10.0 * math.log10(power) if power > 1e-12 else -120.0 for power in energies
    )
    frame_dynamic_db = _range_db(db_frames)
    macro_dynamic_db = _macro_range_db(energies, fps)
    dynamic_db = macro_dynamic_db if macro_dynamic_db is not None else frame_dynamic_db

    onset_envelope = [
        max(0.0, energies[i] - energies[i - 1]) for i in range(1, len(energies))
    ]
    attack_ms, decay_s = _attack_decay(energies, fps)
    # 物理层测量：削波 / 峰值 / 直流偏移；静音占比用包络帧
    source_first = int(max(0.0, start) * src.rate)
    source_last = int(end * src.rate) if end is not None else None
    total_samples = 0
    sample_sum = 0.0
    sample_peak = 0.0
    clipped_samples = 0
    for channel in src.channels:
        segment = channel[source_first:source_last]
        if not segment:
            continue
        total_samples += len(segment)
        sample_sum += sum(segment)
        top = max(segment) * src.scale + src.offset
        bottom = min(segment) * src.scale + src.offset
        sample_peak = max(sample_peak, abs(top), abs(bottom))
        if sample_peak >= CLIPPING_LEVEL:
            clipped_samples += sum(1 for value in segment
                                   if abs(value * src.scale + src.offset) >= CLIPPING_LEVEL)
    if total_samples:
        dc_offset = (sample_sum / float(total_samples)) * src.scale + src.offset
        clipping_ratio = clipped_samples / float(total_samples)
    else:
        dc_offset = 0.0
        clipping_ratio = 0.0
    peak_dbfs = 20.0 * math.log10(sample_peak) if sample_peak > 1e-6 else -120.0
    silent_power = 10.0 ** (SILENCE_FLOOR_DB / 10.0)
    silent_frames = sum(1 for value in energies if value < silent_power)
    silence_ratio = silent_frames / float(len(energies))
    trend = _trend(energies, fps)
    detected_bpm, tempo_strength = dsp.estimate_tempo(onset_envelope, fps)
    tempo_source = "detected"
    tempo_bpm = detected_bpm
    if manual_bpm is not None:
        tempo_source = "manual"
        tempo_bpm = manual_bpm

    seconds = len(mix) / rate
    n_windows = int(max(MIN_WINDOWS, min(MAX_WINDOWS, seconds / WINDOW_SPACING)))
    spectral = _spectral_stats(mix, rate, n_windows)
    root, mode, corr, mode_strength = dsp.estimate_key(spectral["chroma"])
    key_source = "detected"
    key_detected = ""
    mode_strength_detected = mode_strength
    if manual_key is not None:
        key_source = "manual"
        key_detected = key_label(root, mode)
        root, mode = manual_key
        mode_strength = max(mode_strength, MANUAL_KEY_STRENGTH)

    return AudioFeatures(
        duration=src.duration,
        analyzed_seconds=len(mix) / rate,
        sample_rate=src.rate,
        analysis_rate=rate,
        channels=len(src.channels),
        bits=src.bits,
        windows=spectral["windows"],
        tempo_bpm=tempo_bpm,
        tempo_strength=tempo_strength,
        onset_rate=_onset_rate(energies, fps),
        rms_db=rms_db,
        frame_dynamic_db=frame_dynamic_db,
        dynamic_db=dynamic_db,
        centroid_hz=spectral["centroid"],
        low_ratio=spectral["low"],
        high_ratio=spectral["high"],
        zcr=_zero_crossing_rate(mix, rate),
        flux=spectral["flux"],
        key_root=root,
        mode=mode,
        key_corr=corr,
        mode_strength=mode_strength,
        chroma=spectral["chroma"],
        container=src.container,
        codec=src.codec,
        tempo_source=tempo_source,
        tempo_detected=detected_bpm,
        key_source=key_source,
        key_detected=key_detected,
        mode_strength_detected=mode_strength_detected,
        segment_start=start,
        segment_end=start + seconds,
        flatness=spectral["flatness"],
        harmonicity=spectral["harmonicity"],
        peak_count=spectral["peak_count"],
        floor_flatness=spectral["floor_flatness"],
        chroma_entropy=spectral["chroma_entropy"],
        clipping_ratio=clipping_ratio,
        peak_dbfs=peak_dbfs,
        dc_offset=dc_offset,
        silence_ratio=silence_ratio,
        attack_ms=attack_ms,
        decay_s=decay_s,
        trend_slope=trend["slope"],
        rise_seconds=trend["rise_seconds"],
        rise_gain_db=trend["rise_gain_db"],
        rise_start=trend["rise_start"],
        rise_strength=trend["rise_strength"],
    )
