"""实验性 instrument-features-v3：v2 54 维 + 泛音复杂度 + 噪声形态。"""

import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as v1_features  # noqa: E402
from instruments import features_v2 as v2_features  # noqa: E402
from mood import dsp  # noqa: E402
from mood.audio_features import _mixdown, read_audio  # noqa: E402

FEATURE_VERSION = "instrument-features-v3"
HIGH_RATE = 11025.0
HARMONIC_FEATURES = (
    "harmonic_ratio", "partial_count", "partial_entropy", "h1_ratio",
    "high_partial_ratio", "harmonic_decay_slope", "harmonic_flatness",
)
NOISE_FEATURES = (
    "noise_residual_ratio", "noise_centroid_hz", "noise_flatness",
    "noise_high_ratio", "noise_low_ratio", "noise_temporal_cv",
    "noise_start_ratio", "noise_frame_presence",
)
FEATURE_NAMES = tuple(v2_features.FEATURE_NAMES) + HARMONIC_FEATURES + NOISE_FEATURES


def _safe(value):
    if value != value or value in (float("inf"), float("-inf")):
        return 0.0
    return float(value)


def _slope(values):
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2.0
    mean_y = sum(values) / float(n)
    numerator = sum((index - mean_x) * (value - mean_y)
                    for index, value in enumerate(values))
    denominator = sum((index - mean_x) ** 2 for index in range(n))
    return numerator / denominator if denominator else 0.0


def _harmonic_and_noise(src, start=None, end=None):
    factor = max(1, int(src.rate // HIGH_RATE))
    mix, rate = _mixdown(src, factor, start or 0.0, end)
    if len(mix) < 512:
        return [0.0] * (len(HARMONIC_FEATURES) + len(NOISE_FEATURES))
    frame = 2048
    if len(mix) < frame:
        frame = 1024
    if len(mix) < frame:
        frame = 512
    window = dsp.hann_window(frame)
    nyquist = rate / 2.0
    upper = min(5000.0, nyquist)
    df = rate / float(frame)
    frames = min(5, max(1, len(mix) // frame))
    if frames == 1:
        positions = [0]
    else:
        positions = [int(index * (len(mix) - frame) / float(frames - 1))
                     for index in range(frames)]
    harmonic_rows = []
    noise_rows = []
    residual_energies = []
    for position in positions:
        block = mix[position:position + frame]
        if len(block) < frame:
            block = block + [0.0] * (frame - len(block))
        magnitudes = dsp.magnitude_spectrum(block, window, frame)
        powers = [value * value for value in magnitudes]
        freqs = [index * rate / float(frame) for index in range(len(magnitudes))]
        total = sum(power for index, power in enumerate(powers)
                    if 40.0 <= freqs[index] <= upper)
        if total <= 1e-12:
            continue
        max_bin = min(len(powers) - 1, int(upper / df))
        best = None
        f0_min_bin = max(1, int(50.0 / df))
        f0_max_bin = min(max_bin, int(1000.0 / df))
        for f0_bin in range(f0_min_bin, f0_max_bin + 1):
            f0 = f0_bin * df
            harmonic = []
            harmonic_bins = set()
            for order in range(1, 11):
                target = order * f0
                if target > upper:
                    break
                center = int(round(target / df))
                low = max(1, center - 1)
                high = min(len(powers) - 1, center + 1)
                harmonic.append(sum(powers[low:high + 1]))
                harmonic_bins.update(range(low, high + 1))
            if not harmonic:
                continue
            hsum = sum(harmonic)
            ratio = hsum / total
            if best is None or ratio > best[0]:
                best = (ratio, harmonic, hsum, harmonic_bins)
        if best is None:
            continue
        ratio, harmonic, hsum, harmonic_bins = best
        peak = max(harmonic) or 1.0
        count = sum(1 for value in harmonic if value >= 0.1 * peak)
        entropy = 0.0
        for value in harmonic:
            if value > 0:
                share = value / hsum
                entropy -= share * math.log(max(1e-12, share))
        entropy = entropy / math.log(10.0) if len(harmonic) > 1 else 0.0
        h1_ratio = harmonic[0] / hsum
        high_partial_ratio = (sum(harmonic[3:]) / hsum) if len(harmonic) > 3 else 0.0
        log_amps = [math.log(max(1e-12, value)) for value in harmonic]
        decay_slope = _slope(log_amps)
        harmonic_flatness = (math.exp(sum(math.log(value + 1e-12) for value in harmonic) /
                                      len(harmonic)) / (hsum / len(harmonic)))
        residual_powers = []
        noise_total = 0.0
        noise_weighted = 0.0
        noise_high = 0.0
        noise_low = 0.0
        for index, power in enumerate(powers):
            freq = freqs[index]
            if freq < 40.0 or freq > upper or index in harmonic_bins:
                continue
            residual_powers.append(power)
            noise_total += power
            noise_weighted += power * freq
            if freq >= 2000.0:
                noise_high += power
            if freq <= 250.0:
                noise_low += power
        residual_ratio = max(0.0, 1.0 - ratio)
        noise_centroid = noise_weighted / noise_total if noise_total > 0 else 0.0
        noise_flatness = (math.exp(sum(math.log(value + 1e-12) for value in residual_powers) /
                                   len(residual_powers)) /
                          (noise_total / len(residual_powers))) if residual_powers and noise_total > 0 else 0.0
        noise_high_ratio = noise_high / noise_total if noise_total > 0 else 0.0
        noise_low_ratio = noise_low / noise_total if noise_total > 0 else 0.0
        harmonic_rows.append([
            ratio, count, entropy, h1_ratio, high_partial_ratio, decay_slope,
            harmonic_flatness,
        ])
        residual_energies.append(noise_total)
        noise_rows.append([
            residual_ratio, noise_centroid, noise_flatness, noise_high_ratio,
            noise_low_ratio,
        ])
    if not harmonic_rows:
        return [0.0] * (len(HARMONIC_FEATURES) + len(NOISE_FEATURES))
    hmean = [sum(row[i] for row in harmonic_rows) / len(harmonic_rows)
             for i in range(len(HARMONIC_FEATURES))]
    nmean = [sum(row[i] for row in noise_rows) / len(noise_rows)
             for i in range(len(NOISE_FEATURES) - 3)]
    mean_energy = sum(residual_energies) / len(residual_energies) if residual_energies else 0.0
    if residual_energies and mean_energy > 1e-12:
        variance = sum((value - mean_energy) ** 2 for value in residual_energies) / len(residual_energies)
        cv = math.sqrt(variance) / mean_energy
        start_ratio = residual_energies[0] / mean_energy
    else:
        cv = 0.0
        start_ratio = 0.0
    presence = sum(1 for row in noise_rows if row[0] > 0.1) / float(len(noise_rows))
    return [_safe(value) for value in hmean + nmean + [cv, start_ratio, presence]]


def feature_vector_v3(values_v2, harmonic_noise_values):
    return list(values_v2) + list(harmonic_noise_values)


def extract_windows_v3(path, window_seconds=10.0, hop_seconds=5.0,
                       max_windows=0, start=None, end=None, source=None):
    src = source if source is not None else read_audio(path)
    windows = []
    for window in v2_features.extract_windows_v2(
            path, window_seconds=window_seconds, hop_seconds=hop_seconds,
            max_windows=max_windows, start=start, end=end, source=src):
        extra = _harmonic_and_noise(src, window["start"], window["end"])
        windows.append({"start": window["start"], "end": window["end"],
                        "features": feature_vector_v3(window["features"], extra)})
    return windows


def extract_file_v3(path, window_seconds=10.0, hop_seconds=5.0,
                    max_windows=0, start=None, end=None, source=None):
    windows = extract_windows_v3(path, window_seconds, hop_seconds, max_windows,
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


__all__ = [
    "FEATURE_VERSION", "FEATURE_NAMES", "HARMONIC_FEATURES", "NOISE_FEATURES",
    "feature_vector_v3", "extract_windows_v3", "extract_file_v3",
]
