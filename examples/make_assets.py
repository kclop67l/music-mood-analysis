#!/usr/bin/env python3
"""生成 examples/ 用的音频素材（可重复执行，字节级确定）。

只用项目自带的 `lib/tools/dev/synth.py` 加一个定长 LCG 噪声，不引入任何外部素材：

    python examples/make_assets.py

产物：
    examples/audio/bright.wav     72 秒 · C 大调 · 144 BPM · 亮（比默认的 60 秒窗口长，用来演示 --full）
    examples/audio/dark.wav       24 秒 · A 小调 · 58 BPM · 暗
    examples/audio/noise.wav      16 秒 · 无调性噪声铺底
    examples/audio/demo.wav       48 秒 · 安静 → 明亮 → 安静（给分段/动态示例用）
    examples/audio/raw.pcm        bright 的前 6 秒，s16le 单声道 8 kHz（裸 PCM 示例）
    examples/corpus/audio/*.wav   3 首 12 秒的"语料"，文件名按"歌手 - 歌名"起（语料审计示例）
"""

import array
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from tools.dev.synth import chord_track, write_wav  # noqa: E402

RATE = 8000
EXAMPLES = os.path.join(ROOT, "examples")
AUDIO = os.path.join(EXAMPLES, "audio")
CORPUS_AUDIO = os.path.join(EXAMPLES, "corpus", "audio")


def noise_track(duration, seed=2026, peak=0.5):
    """定长 LCG 噪声 + 慢速起伏：无调性、可复现，用来当"噪声铺底"素材。"""
    total = int(RATE * duration)
    out = []
    state = seed
    low = 0.0
    for index in range(total):
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        white = state / float(0x7FFFFFFF) * 2.0 - 1.0
        low = low * 0.9 + white * 0.1          # 低通一点，别太刺耳
        swell = 0.6 + 0.4 * math.sin(2.0 * math.pi * index / (RATE * 4.0))
        out.append((low * 0.55 + white * 0.45) * swell)
    top = max(abs(value) for value in out) or 1.0
    return [value * peak / top for value in out]


def bright_track(duration=72.0):
    return chord_track(
        rate=RATE, duration=duration,
        notes=(523.25, 659.25, 783.99), bass=130.81,      # C5 E5 G5 + C3
        bpm=144.0, amplitude=0.42, decay=5.0,
        partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
    )


def dark_track(duration=24.0):
    return chord_track(
        rate=RATE, duration=duration,
        notes=(220.00, 261.63, 329.63), bass=110.00,      # A3 C4 E4 + A2
        bpm=58.0, amplitude=0.2, decay=2.2,
        partials=(1.0, 0.3), peak=0.22,
    )


def demo_track():
    """安静前奏 → 明亮主体 → 安静尾声：给 --struct / --segments / 动态示例用。"""
    calm = chord_track(
        rate=RATE, duration=12.0,
        notes=(220.00, 261.63, 329.63), bass=110.00,
        bpm=62.0, amplitude=0.2, decay=2.4, partials=(1.0, 0.25), peak=0.24,
    )
    body = chord_track(
        rate=RATE, duration=24.0,
        notes=(261.63, 329.63, 392.00), bass=130.81,
        bpm=138.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.5, 0.25), peak=0.9,
    )
    return calm + body + calm


def write_raw_pcm(path, samples):
    data = array.array("h")
    for value in samples:
        clipped = max(-1.0, min(1.0, value))
        data.append(int(round(clipped * 32767)))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data.tobytes())


def main():
    os.makedirs(AUDIO, exist_ok=True)
    os.makedirs(CORPUS_AUDIO, exist_ok=True)

    bright = bright_track()
    dark = dark_track()
    noise = noise_track(16.0)
    demo = demo_track()

    written = []
    for name, samples in (
        ("bright.wav", bright),
        ("dark.wav", dark),
        ("noise.wav", noise),
        ("demo.wav", demo),
    ):
        path = os.path.join(AUDIO, name)
        write_wav(path, samples, rate=RATE)
        written.append(path)

    raw_path = os.path.join(AUDIO, "raw.pcm")
    write_raw_pcm(raw_path, bright[: int(RATE * 6)])
    written.append(raw_path)

    # 语料审计示例：文件名按"歌手 - 歌名"起，跟 examples/corpus/seed_queries.csv 对上
    corpus_tracks = (
        ("Demo Artist - Bright Track.wav", bright_track(12.0)),
        ("Demo Artist - Dark Track.wav", dark_track(12.0)),
        ("Demo Artist - Noise Bed.wav", noise_track(12.0, peak=0.45)),
    )
    for name, samples in corpus_tracks:
        path = os.path.join(CORPUS_AUDIO, name)
        write_wav(path, samples, rate=RATE)
        written.append(path)

    for path in written:
        size = os.path.getsize(path)
        print("  %-58s %7.1f KB" % (os.path.relpath(path, ROOT), size / 1024.0))
    print("%d 个素材已生成（8 kHz / 单声道 / 16 bit）" % len(written))


if __name__ == "__main__":
    main()
