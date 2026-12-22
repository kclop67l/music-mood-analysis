#!/usr/bin/env python3
"""Python API 巡览（二）：相似度——音色指纹、情绪向量与共用的度量（mood.vectors）。

    python examples/py/api_similarity.py
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(ROOT, "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from mood import analyze_audio, emotion_vector, extract, fingerprint, report as report_mod, vectors  # noqa: E402

AUDIO = os.path.join(ROOT, "examples", "audio")


def main():
    bright = analyze_audio(os.path.join(AUDIO, "bright.wav"), max_seconds=8)
    dark = analyze_audio(os.path.join(AUDIO, "dark.wav"), max_seconds=8)
    noise = analyze_audio(os.path.join(AUDIO, "noise.wav"), max_seconds=8)
    print("音色维度:", fingerprint.DIMENSIONS, "| 情绪维度:", emotion_vector.DIMENSIONS)

    # 1) 三种入口得到同一份指纹：特征、报告对象、JSON 字典
    f_bright = fingerprint.fingerprint(extract(os.path.join(AUDIO, "bright.wav"), max_seconds=8))
    assert f_bright == fingerprint.of(bright) == fingerprint.of(report_mod.to_dict(bright, "bright.wav"))
    f_dark = fingerprint.of(dark)
    f_noise = fingerprint.of(noise)
    print("bright 指纹:", f_bright)

    # 2) 音色侧：similarity / differences / rank
    print("音色相似度 bright~dark %.3f | bright~noise %.3f" % (
        fingerprint.similarity(f_bright, f_dark), fingerprint.similarity(f_bright, f_noise)))
    print("差异最大的 3 维:", fingerprint.differences(f_bright, f_dark, limit=3))
    ranked = fingerprint.rank(f_bright, [("bright", f_bright), ("dark", f_dark), ("noise", f_noise)])
    assert ranked[0] == ("bright", 1.0)
    print("音色 rank:", [(name, round(score, 3)) for name, score in ranked])

    # 3) 情绪侧：同一套三件套（of / similarity / differences / rank）
    e_bright = emotion_vector.of(bright)
    e_dark = emotion_vector.of(dark)
    print("情绪向量 bright:", e_bright, "| dark:", e_dark)
    print("情绪相似度 %.3f | 差异: %s" % (
        emotion_vector.similarity(e_bright, e_dark), emotion_vector.differences(e_bright, e_dark)))
    print("情绪 rank:", [(name, round(score, 3)) for name, score in
                        emotion_vector.rank(e_bright, [("dark", e_dark), ("bright", e_bright)])])

    # 4) 直接用 vectors：自定义维度子集
    print("vectors.similarity(明亮度,能量): %.3f" % vectors.similarity(
        ("明亮度", "能量"), f_bright, f_dark))
    print("vectors.differences:", vectors.differences(("明亮度", "能量"), f_bright, f_dark))
    print("vectors.rank:", vectors.rank(("效价", "唤醒"), e_bright,
                                        [("bright", e_bright), ("dark", e_dark)]))
    print("无公共维度 →", vectors.similarity(("不存在的维度",), f_bright, f_dark))


if __name__ == "__main__":
    main()
