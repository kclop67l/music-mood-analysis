"""DSP 基础函数：FFT、窗函数、chroma 与节拍估计。"""

import math

# 音名与 Krumhansl-Kessler 调性轮廓（用于判定大调/小调）
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

MAJOR_PROFILE = (6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88)
MINOR_PROFILE = (6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17)

A4 = 440.0
MIDI_A4 = 69.0


def clamp(value, lo, hi):
    return lo if value < lo else hi if value > hi else value


def hann_window(size):
    return [0.5 - 0.5 * math.cos(2.0 * math.pi * i / (size - 1)) for i in range(size)]


def fft(values):
    """原地基 2 FFT，values 长度必须是 2 的幂。"""
    n = len(values)
    if n & (n - 1):
        raise ValueError("FFT 长度必须是 2 的幂，当前为 %d" % n)

    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j |= bit
        if i < j:
            values[i], values[j] = values[j], values[i]

    length = 2
    while length <= n:
        half = length >> 1
        angle = -2.0 * math.pi / length
        step = complex(math.cos(angle), math.sin(angle))
        for start in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(start, start + half):
                even = values[k]
                odd = values[k + half] * w
                values[k] = even + odd
                values[k + half] = even - odd
                w *= step
        length <<= 1
    return values


def magnitude_spectrum(frame, window, size):
    """加窗后做 FFT，返回 (幅度谱, 对应频率)。只保留前半（0 ~ Nyquist）。"""
    values = [complex(frame[i] * window[i], 0.0) for i in range(size)]
    fft(values)
    half = size // 2
    return [abs(values[i]) for i in range(half)]


def spectral_centroid(magnitudes, freqs, low=0.0, high=None):
    """幅度加权平均频率。限定频段可以让不同采样率的音频可比。"""
    total = 0.0
    weighted = 0.0
    for index in range(1, len(magnitudes)):
        freq = freqs[index]
        if freq < low:
            continue
        if high is not None and freq > high:
            break
        total += magnitudes[index]
        weighted += magnitudes[index] * freq
    if total <= 0:
        return 0.0
    return weighted / total


def band_energy(magnitudes, freqs, low, high):
    return sum(magnitudes[i] for i in range(1, len(magnitudes)) if low <= freqs[i] < high)


def spectral_flux(previous, current):
    """正向频谱变化量，反映音色变化与起音密度。"""
    total = sum(current[1:])
    if total <= 0:
        return 0.0
    diff = 0.0
    for i in range(1, len(current)):
        delta = current[i] - previous[i]
        if delta > 0:
            diff += delta
    return diff / total


def pitch_class(freq):
    """频率 → 音高类序号（0=C … 11=B），用最近半音取整。"""
    if freq <= 0:
        return 0
    midi = MIDI_A4 + 12.0 * math.log(freq / A4, 2.0)
    return int(round(midi)) % 12


def chroma_vector(magnitudes, freqs, low=65.0, high=2500.0):
    """按音高类累加频谱能量，得到 12 维 chroma（归一化到和为 1）。"""
    chroma = [0.0] * 12
    for index in range(1, len(magnitudes)):
        freq = freqs[index]
        if freq < low or freq > high:
            continue
        chroma[pitch_class(freq)] += magnitudes[index]
    total = sum(chroma)
    if total <= 0:
        return chroma
    return [value / total for value in chroma]


def _pearson(a, b):
    n = len(a)
    mean_a = sum(a) / n
    mean_b = sum(b) / n
    num = sum((a[i] - mean_a) * (b[i] - mean_b) for i in range(n))
    var_a = sum((v - mean_a) ** 2 for v in a)
    var_b = sum((v - mean_b) ** 2 for v in b)
    if var_a <= 0 or var_b <= 0:
        return 0.0
    return num / math.sqrt(var_a * var_b)


def estimate_key(chroma):
    """返回 (根音, 'major'/'minor', 相关系数, 明确度)。"""
    candidates = []
    for mode, profile in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
        for root in range(12):
            rotated = [profile[(i - root) % 12] for i in range(12)]
            candidates.append((_pearson(chroma, rotated), root, mode))
    candidates.sort(reverse=True)
    best = candidates[0]
    rival = next(item for item in candidates if item[2] != best[2])
    strength = clamp((best[0] - rival[0]) / 0.35, 0.0, 1.0)
    return NOTE_NAMES[best[1]], best[2], best[0], strength


def autocorrelation(signal, min_lag, max_lag):
    """返回 [(lag, 归一化自相关值)]。"""
    n = len(signal)
    energy = sum(value * value for value in signal) / n
    if energy <= 0:
        return []
    results = []
    for lag in range(min_lag, max_lag + 1):
        if lag >= n:
            break
        total = 0.0
        for i in range(n - lag):
            total += signal[i] * signal[i + lag]
        results.append((lag, total / (n - lag) / energy))
    return results


def estimate_tempo(onset_envelope, fps, min_bpm=50.0, max_bpm=180.0):
    """返回 (BPM, 节拍稳定度)。"""
    if len(onset_envelope) < 8:
        return 0.0, 0.0
    mean = sum(onset_envelope) / len(onset_envelope)
    centered = [value - mean for value in onset_envelope]

    min_lag = max(1, int(round(fps * 60.0 / max_bpm)))
    max_lag = int(round(fps * 60.0 / min_bpm))
    scores = autocorrelation(centered, min_lag, max_lag)
    if not scores:
        return 0.0, 0.0

    score_map = dict(scores)
    best_lag, best_score = max(scores, key=lambda item: item[1])
    if best_score <= 0:
        return 0.0, 0.0

    for _ in range(2):
        half = best_lag // 2
        candidates = [lag for lag in (half - 1, half, half + 1) if lag in score_map]
        if not candidates:
            break
        candidate = max(candidates, key=lambda lag: score_map[lag])
        if score_map[candidate] < 0.88 * best_score:
            break
        best_lag, best_score = candidate, score_map[candidate]

    strength = clamp(best_score, 0.0, 1.0)
    bpm = 60.0 * fps / best_lag
    while bpm < min_bpm:
        bpm *= 2.0
    while bpm > max_bpm:
        bpm *= 0.5
    return bpm, strength
