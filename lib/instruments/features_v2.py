"""实验性 instrument-features-v2：v1 42 维 + 12 维高采样率频谱特征。"""

import math
import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from instruments import features as v1_features  # noqa: E402
from mood import dsp  # noqa: E402
from mood.audio_features import _mixdown, features_from_source, read_audio  # noqa: E402

FEATURE_VERSION = "instrument-features-v2"
HIGH_RATE = 11025.0
HIGH_FEATURES = (
    "hr_band_250_1000", "hr_band_1000_2500", "hr_band_2500_4000",
    "hr_band_4000_nyquist", "hr_centroid_hz", "hr_rolloff85_hz",
    "hr_rolloff95_hz", "hr_flatness", "hr_harmonicity", "hr_zcr",
    "hr_flux", "hr_high_energy_ratio",
)
FEATURE_NAMES = tuple(v1_features.FEATURE_NAMES) + HIGH_FEATURES


def _safe(value):
    if value != value or value in (float("inf"), float("-inf")):
        return 0.0
    return float(value)


def _high_rate_window(src, start=None, end=None):
    factor = max(1, int(src.rate // HIGH_RATE))
    mix, rate = _mixdown(src, factor, start or 0.0, end)
    if len(mix) < 256:
        return [0.0] * len(HIGH_FEATURES)
    frame = 1024
    if len(mix) < frame:
        frame = 512
    window = dsp.hann_window(frame)
    nyquist = rate / 2.0
    upper = min(5500.0, nyquist)
    frame_count = min(5, max(1, len(mix) // frame))
    if frame_count == 1:
        positions = [0]
    else:
        positions = [int(index * (len(mix) - frame) / float(frame_count - 1))
                     for index in range(frame_count)]
    bands = [(250.0, 1000.0), (1000.0, 2500.0),
             (2500.0, 4000.0), (4000.0, upper)]
    band_sums = [0.0] * len(bands)
    centroids = []
    rolloffs85 = []
    rolloffs95 = []
    flatnesses = []
    harmonicities = []
    fluxes = []
    previous = None
    for pos in positions:
        block = mix[pos:pos + frame]
        if len(block) < frame:
            block = block + [0.0] * (frame - len(block))
        magnitudes = dsp.magnitude_spectrum(block, window, frame)
        freqs = [index * rate / float(frame) for index in range(len(magnitudes))]
        powers = [magnitude * magnitude for magnitude in magnitudes]
        total = sum(power for index, power in enumerate(powers)
                    if 20.0 <= freqs[index] <= upper)
        if total <= 1e-12:
            continue
        weighted = sum(power * freqs[index] for index, power in enumerate(powers)
                       if 20.0 <= freqs[index] <= upper)
        centroids.append(weighted / total)
        for index, (low, high) in enumerate(bands):
            band_sums[index] += sum(power for j, power in enumerate(powers)
                                    if low <= freqs[j] < high and freqs[j] >= 20.0)
        cumulative = 0.0
        roll85 = upper
        roll95 = upper
        for index, power in enumerate(powers):
            freq = freqs[index]
            if freq < 20.0:
                continue
            if freq > upper:
                break
            cumulative += power
            if roll85 == upper and cumulative >= 0.85 * total:
                roll85 = freq
            if roll95 == upper and cumulative >= 0.95 * total:
                roll95 = freq
                break
        rolloffs85.append(roll85)
        rolloffs95.append(roll95)
        positives = [power for index, power in enumerate(powers)
                     if 20.0 <= freqs[index] <= upper and power > 0.0]
        if positives:
            log_mean = sum(math.log(power + 1e-12) for power in positives) / len(positives)
            flatnesses.append(math.exp(log_mean) / (total / len(positives)))
        peak_power = 0.0
        for index in range(1, len(powers) - 1):
            if 20.0 <= freqs[index] <= upper:
                if powers[index] > powers[index - 1] and powers[index] >= powers[index + 1]:
                    peak_power += powers[index]
        harmonicities.append(peak_power / total)
        normalized = [power / total for power in powers]
        if previous is not None:
            fluxes.append(sum(max(0.0, normalized[index] - previous[index])
                              for index in range(1, len(normalized))))
        previous = normalized
    if not centroids:
        return [0.0] * len(HIGH_FEATURES)
    frames = float(len(centroids))
    total_bands = sum(band_sums)
    if total_bands > 0:
        band_sums = [value / total_bands for value in band_sums]
    seconds = len(mix) / float(rate) if rate else 0.0
    changes = 0
    previous_sample = mix[0]
    for sample in mix[1:]:
        if (sample >= 0.0) != (previous_sample >= 0.0):
            changes += 1
        previous_sample = sample
    zcr = changes / seconds if seconds else 0.0
    high_ratio = (band_sums[2] + band_sums[3]) if total_bands > 0 else 0.0
    values = [
        band_sums[0], band_sums[1], band_sums[2], band_sums[3],
        sum(centroids) / frames, sum(rolloffs85) / frames,
        sum(rolloffs95) / frames,
        sum(flatnesses) / len(flatnesses) if flatnesses else 0.0,
        sum(harmonicities) / frames,
        zcr / 1000.0,
        sum(fluxes) / len(fluxes) if fluxes else 0.0,
        high_ratio,
    ]
    return [_safe(value) for value in values]


def feature_vector_v2(v1_values, high_values):
    return list(v1_values) + list(high_values)


def extract_windows_v2(path, window_seconds=10.0, hop_seconds=5.0,
                       max_windows=0, start=None, end=None, source=None):
    src = source if source is not None else read_audio(path)
    windows = []
    for start_time, end_time in v1_features.window_specs(
            src.duration, window_seconds, hop_seconds, max_windows, start, end):
        v1 = features_from_source(src, start=start_time, end=end_time, full=True)
        high = _high_rate_window(src, start_time, end_time)
        windows.append({
            "start": round(start_time, 3),
            "end": round(end_time, 3),
            "features": feature_vector_v2(v1_features.feature_vector(v1), high),
        })
    return windows


def extract_file_v2(path, window_seconds=10.0, hop_seconds=5.0,
                    max_windows=0, start=None, end=None, source=None):
    windows = extract_windows_v2(path, window_seconds, hop_seconds, max_windows,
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
    "FEATURE_VERSION", "FEATURE_NAMES", "HIGH_FEATURES", "feature_vector_v2",
    "extract_windows_v2", "extract_file_v2",
]
