"""测试音频合成。"""

import array
import math
import os
import wave


def write_wav(path, samples, rate=8000, channels=1):
    """把 [-1, 1] 的浮点样本写成 16 bit PCM WAV。"""
    data = array.array("h")
    for value in samples:
        if value > 1.0:
            value = 1.0
        elif value < -1.0:
            value = -1.0
        data.append(int(round(value * 32767)))
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(data.tobytes())


def _normalize(samples, peak=0.85):
    top = max(abs(value) for value in samples) or 1.0
    scale = peak / top
    return [value * scale for value in samples]


def chord_track(
    rate=8000,
    duration=10.0,
    notes=(523.25, 659.25, 783.99),  # C5 E5 G5 = C 大三和弦
    bass=130.81,                     # C3
    bpm=120.0,
    amplitude=0.32,
    decay=6.0,
    partials=(1.0, 0.45, 0.22),
    peak=0.85,
):
    """合成一段和弦节拍音轨。"""
    total = int(rate * duration)
    out = [0.0] * total
    beat = 60.0 / bpm
    voices = [(freq, amplitude, decay) for freq in notes]
    voices.append((bass, amplitude * 1.15, decay * 0.6))

    start_time = 0.0
    while start_time < duration:
        start = int(start_time * rate)
        length = min(int(beat * 1.9 * rate), total - start)
        if length <= 0:
            break
        for freq, amp, decay_rate in voices:
            for harmonic, weight in enumerate(partials, start=1):
                partial = freq * harmonic
                if partial >= rate * 0.45:
                    continue
                omega = 2.0 * math.pi * partial / rate
                for offset in range(length):
                    t = offset / float(rate)
                    out[start + offset] += (
                        amp * weight * math.exp(-decay_rate * t) * math.sin(omega * offset)
                    )
        start_time += beat
    return _normalize(out, peak=peak)


def silence(rate=8000, duration=1.0):
    return [0.0] * int(rate * duration)


def demo_tracks(rate=8000):
    """返回 (文件名, 样本, 说明) 列表，覆盖高/低唤醒与正/负向四种情况。"""
    return [
        (
            "happy_fast.wav",
            chord_track(
                rate=rate,
                duration=10.0,
                notes=(523.25, 659.25, 783.99),  # C 大三和弦
                bass=130.81,
                bpm=144.0,
                amplitude=0.42,
                decay=5.0,
                partials=(1.0, 0.55, 0.3, 0.15),
                peak=0.9,
            ),
            "C 大调 · 144 BPM · 明亮响亮",
        ),
        (
            "sad_slow.wav",
            chord_track(
                rate=rate,
                duration=10.0,
                notes=(220.00, 261.63, 329.63),  # A 小三和弦
                bass=110.00,
                bpm=58.0,
                amplitude=0.2,
                decay=2.2,
                partials=(1.0, 0.3),
                peak=0.22,
            ),
            "A 小调 · 58 BPM · 暗淡安静",
        ),
    ]
