"""生成示例音频。"""

import os
import sys

LIB = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(LIB)
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from tools.dev.synth import chord_track, demo_tracks, write_wav


def main():
    root_audio = os.path.join(ROOT, "data", "sample_audio")
    for name, samples, note in demo_tracks():
        path = os.path.join(root_audio, name)
        write_wav(path, samples)
        print("%-16s %6.1f KB  %s" % (name, os.path.getsize(path) / 1024.0, note))

    # 分段示例：前 5 秒安静小调，后 5 秒明亮大调，用于演示 --struct
    calm = chord_track(
        rate=8000, duration=5.0,
        notes=(220.00, 261.63, 329.63), bass=110.00,
        bpm=58.0, amplitude=0.2, decay=2.2, partials=(1.0, 0.3), peak=0.25,
    )
    loud = chord_track(
        rate=8000, duration=5.0,
        notes=(523.25, 659.25, 783.99), bass=130.81,
        bpm=144.0, amplitude=0.42, decay=5.0, partials=(1.0, 0.55, 0.3, 0.15), peak=0.9,
    )
    path = os.path.join(ROOT, "data", "sample_sections", "段落对比.wav")
    write_wav(path, calm + loud)
    print("%-16s %6.1f KB  %s" % ("段落对比.wav", os.path.getsize(path) / 1024.0, "A 小调慢 → C 大调快"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
